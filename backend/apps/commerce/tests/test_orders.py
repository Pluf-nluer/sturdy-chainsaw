# SPDX-License-Identifier: AGPL-3.0-only
"""COD intents, durable boundaries, exact pinned SDL contracts and private order projections."""
import base64
import copy
import io
import json
import os
import uuid
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import URLError, HTTPError
from http.client import IncompleteRead
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, IntegrityError, transaction
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.commerce import orders as o, order_client, checkout, services
from apps.commerce.guards import ensure_cart_mutable
from apps.commerce.models import CartLink, OrderPlacement
from .test_cart import snapshot
from .test_checkout import native_address


@lru_cache(maxsize=1)
def schema():
    return build_schema((Path(__file__).parents[2]/'catalog/tests/fixtures/saleor-3.23.44.graphql').read_text())


def native_id(kind='Checkout'):
    return base64.b64encode(f'{kind}:{uuid.uuid4()}'.encode()).decode()


class OrderFixture:
    def setUp(self):
        super().setUp()
        p=copy.deepcopy(settings.POLICY);p['orders'].update(cod_enabled=True,cod_instructions='Pay the agreed order total on delivery; await order confirmation.')
        self.enterContext(self.settings(POLICY=p,SALEOR_ORDERS_APP_TOKEN='server-order-test-token'))
        self.user=User.objects.create_user('order_buyer','buyer@example.test',None,display_name='Buyer')
        self.other=User.objects.create_user('order_other','other@example.test',None,display_name='Other Buyer')
        self.checkout_id=native_id();self.link=CartLink.objects.create(user=self.user,checkout_id=self.checkout_id,channel_slug=settings.SALEOR_CHANNEL)
        self.row={**snapshot(),'id':self.checkout_id,'email':'buyer@example.test','isShippingRequired':True,
            'shippingAddress':native_address(),'billingAddress':native_address(),'problems':[],
            'delivery':{'id':'private-delivery','shippingMethod':{'name':'Tracked shipping','active':True,'price':{'amount':'100','currency':'VND'}}}}
        self.native_orders={};self.calls=[];self.create_count=0;self.fail_before=False;self.fail_after=False;self.business_error=None
        self.app=dict(id='app',isActive=True,permissions=[{'code':x} for x in ('HANDLE_CHECKOUTS','MANAGE_ORDERS','MANAGE_CHANNELS')])
        self.channel=dict(slug=settings.SALEOR_CHANNEL,isActive=True,currencyCode='VND',
            orderSettings=dict(automaticallyConfirmAllNewOrders=False,automaticallyFulfillNonShippableGiftCard=False))
        self.payment=dict(id=self.checkout_id,authorizeStatus='NONE',chargeStatus='NONE',totalBalance={'amount':'-100','currency':'VND'},giftCards=[])
        self.enterContext(patch('apps.commerce.checkout.saleor_query',side_effect=lambda q,v:{'checkout':copy.deepcopy(self.row)}))
        self.provider=self.enterContext(patch('apps.commerce.order_client.query',side_effect=self.native))

    def req(self,user=None):return SimpleNamespace(user=user or self.user)

    def values(self,reference=None,**changes):
        v=dict(client_reference=reference or uuid.uuid4(),expected_updated_at=parse_datetime(self.row['updatedAt']),expected_total=Decimal('100'),
            currency='VND',terms_version='cod-v1',accepted_terms=True)
        v.update(changes);return v

    def native_order(self,checkout_id):
        row=self.row
        return dict(id=native_id('Order'),checkoutId=checkout_id,number=str(len(self.native_orders)+1),status='UNCONFIRMED',
            created=timezone.now().isoformat(),updatedAt=timezone.now().isoformat(),channel={'slug':settings.SALEOR_CHANNEL},isPaid=False,
            chargeStatus='NONE',totalCharged={'amount':'0','currency':'VND'},userEmail=row['email'],isShippingRequired=True,
            shippingMethodName='Tracked shipping',shippingAddress=native_address(),billingAddress=native_address(),
            subtotal=copy.deepcopy(row['subtotalPrice']),shippingPrice=copy.deepcopy(row['shippingPrice']),total=copy.deepcopy(row['totalPrice']),
            lines=[dict(productName='Card',variantName='Edition',productSku='TEST-1',quantity=2,
                unitPrice=copy.deepcopy(row['totalPrice']),totalPrice=copy.deepcopy(row['totalPrice']))])

    def native(self,document,variables):
        tree=parse(document);self.assertEqual(validate(schema(),tree),[])
        self.assertNotIsInstance(get_variable_values(schema(),tree.definitions[0].variable_definitions,variables),list)
        self.calls.append((document,copy.deepcopy(variables)))
        if document==o.CHANNEL:return {'app':copy.deepcopy(self.app),'channel':copy.deepcopy(self.channel)}
        if document==o.PAYMENT:return {'checkout':copy.deepcopy(self.payment)}
        if document==o.FIND:
            id=base64.b64encode(f'Checkout:{variables["token"]}'.encode()).decode()
            value=self.native_orders.get(id)
            projection=copy.deepcopy(value)
            if projection:
                for line in projection['lines']:line.pop('variant',None)
            return {'orders':{'edges':[{'node':projection}] if value else []}}
        if document in (o.READ,o.PROOF_READ):
            value=next((v for v in self.native_orders.values() if v['id']==variables['id']),None)
            projection=copy.deepcopy(value)
            if projection and document==o.READ:
                for line in projection['lines']:line.pop('variant',None)
            return {'order':projection}
        self.assertEqual(document,o.CREATE)
        self.assertEqual(variables,{'id':self.checkout_id})
        self.assertTrue(OrderPlacement.objects.filter(checkout_id=self.checkout_id,state='SUBMITTING').exists())
        self.create_count+=1
        if self.fail_before:raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        if self.business_error:return {'orderCreateFromCheckout':{'order':None,'errors':[{'code':self.business_error}]}}
        value=self.native_order(self.checkout_id);self.native_orders[self.checkout_id]=value
        if self.fail_after:raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        projection=copy.deepcopy(value)
        for line in projection['lines']:line.pop('variant',None)
        return {'orderCreateFromCheckout':{'order':projection,'errors':[]}}

    def place(self,**changes):return o.place(self.req(),**self.values(**changes))

    def error(self,code,fn,*args,**values):
        with self.assertRaises(DomainError) as caught:fn(*args,**values)
        self.assertEqual(caught.exception.code,code)

    def policy(self,**changes):
        p=copy.deepcopy(settings.POLICY);p['orders'].update(changes)
        return self.settings(POLICY=p)


class OrderFlowTests(OrderFixture,TestCase):
    def test_creation_maps_native_order_and_releases_only_current_cart(self):
        result=self.place()
        self.assertEqual(result['status'],'CREATED');self.assertFalse(result['order']['is_paid'])
        self.assertEqual(result['order']['total_charged']['amount'],'0')
        self.assertEqual(result['payment_method'],'COD')
        self.assertEqual(result['order']['status'],'UNCONFIRMED')
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,'')
        self.assertNotIn(self.checkout_id,str(result))
        self.assertNotIn(self.native_orders[self.checkout_id]['id'],str(result))
        self.assertEqual(self.create_count,1)



    def test_signed_native_balance_allows_unpaid_order_and_rejects_paid_or_wrong_balance(self):
        # Pinned Saleor resolve_total_balance returns charged minus total, not amount due.
        for amount in ('100', '0', '-90', '-110'):
            self.payment['totalBalance']['amount']=amount
            self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.place)
            self.assertEqual(OrderPlacement.objects.count(),0)
        self.payment['totalBalance']['amount']='-100'
        self.assertEqual(self.place()['status'],'CREATED')

    def test_missing_browser_reference_is_recoverable_only_without_a_pending_intent(self):
        missing=uuid.uuid4()
        self.error(ErrorCode.ORDER_REQUEST_NOT_SUBMITTED,o.reconcile,self.req(),missing)
        self.assertEqual(self.create_count,0)
        self.fail_before=True;values=self.values();o.place(self.req(),**values)
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,o.reconcile,self.req(),missing)
        self.assertEqual(o.reconcile(self.req(),values['client_reference'])['status'],'UNKNOWN')
        self.assertEqual(self.create_count,1)

    def test_tax_rejection_is_known_and_does_not_leave_a_phantom_pending_order(self):
        self.business_error='TAX_ERROR'
        result=self.place()
        self.assertEqual(result['status'],'REJECTED')
        self.assertEqual(result['failure_code'],ErrorCode.CHECKOUT_REJECTED.value)
        self.assertIsNone(o.pending(self.req()))
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,self.checkout_id)

    def test_optional_product_proof_failure_cannot_hide_a_successful_native_order(self):
        original=self.provider.side_effect
        def provider(document,variables):
            if document==o.PROOF_READ:
                raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
            result=original(document,variables)
            if document==o.CREATE:
                for line in result['orderCreateFromCheckout']['order']['lines']:
                    line.pop('variant',None)
            return result
        self.provider.side_effect=provider
        with patch('apps.commerce.seller_entitlements.capture',return_value=[dict(store_id=1,seller_id=1,product_id='p1',variant_id='v1',quantity=2)]):
            result=self.place()
        self.assertEqual(result['status'],'CREATED')
        self.assertEqual(self.create_count,1)
        self.assertIsNone(o.pending(self.req()))
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,'')
        self.assertNotIn('variant{',o.CREATE)
        self.assertNotIn('variant{',o.FIND)
        self.assertTrue(any(call.args[0]==o.PROOF_READ for call in self.provider.call_args_list))

    def test_optional_proof_persistence_failure_does_not_rollback_the_order(self):
        with patch('apps.commerce.seller_entitlements.prove',side_effect=RuntimeError('optional proof failure')):
            result=self.place()
        self.assertEqual(result['status'],'CREATED')
        self.assertIsNotNone(OrderPlacement.objects.get().native_order_id)
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,'')

    def test_reference_retry_does_not_repeat_the_native_mutation(self):
        v=self.values();first=o.place(self.req(),**v);second=o.place(self.req(),**v)
        self.assertEqual(first,second);self.assertEqual(self.create_count,1)
        self.assertEqual(OrderPlacement.objects.count(),1)
        self.error(ErrorCode.CONFLICT,o.place,self.req(),**{**v,'expected_total':Decimal('101')})

    def test_lost_response_reconciliation_is_read_only_and_freezes_cart(self):
        self.fail_after=True;v=self.values();result=o.place(self.req(),**v)
        self.assertEqual(result['status'],'UNKNOWN');self.assertIsNone(result['order'])
        self.assertEqual(o.place(self.req(),**v)['status'],'UNKNOWN');self.assertEqual(self.create_count,1)
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,services.set_cart_line,self.req(),'v1',0)
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,checkout.set_email,self.req(),'new@example.test',parse_datetime(self.row['updatedAt']))
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,checkout.calculate,self.req())
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,self.place)
        result=o.reconcile(self.req(),v['client_reference'])
        self.assertEqual(result['status'],'CREATED');self.assertEqual(self.create_count,1)
        ensure_cart_mutable(self.user)

    def test_unknown_without_native_match_stays_locked_and_cannot_auto_retry(self):
        self.fail_before=True;v=self.values();o.place(self.req(),**v)
        self.assertEqual(o.reconcile(self.req(),v['client_reference'])['status'],'UNKNOWN')
        self.assertEqual(self.create_count,1)
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,ensure_cart_mutable,self.user)
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,self.checkout_id)

    def test_reload_can_recover_pending_reference_without_browser_storage(self):
        self.fail_before=True;v=self.values();o.place(self.req(),**v)
        self.client.force_login(self.user)
        response=self.api('{myPendingOrderPlacement{clientReference status order{id}}}')
        self.assertEqual(response['data']['myPendingOrderPlacement']['clientReference'],str(v['client_reference']))
        self.assertEqual(response['data']['myPendingOrderPlacement']['status'],'UNKNOWN')
        self.client.force_login(self.other)
        self.assertIsNone(self.api('{myPendingOrderPlacement{clientReference}}')['data']['myPendingOrderPlacement'])
        self.assertEqual(self.create_count,1)

    def test_finalization_failure_preserves_intent_and_can_reconcile(self):
        v=self.values()
        with patch.object(o,'finish',side_effect=RuntimeError('Database write failed')):
            result=o.place(self.req(),**v)
        self.assertEqual(result['status'],'UNKNOWN');self.assertEqual(len(self.native_orders),1)
        result=o.reconcile(self.req(),v['client_reference'])
        self.assertEqual(result['status'],'CREATED');self.assertEqual(self.create_count,1)

    def test_process_failure_after_commit_keeps_submitting_intent(self):
        v=self.values()
        def crash(document,variables):
            if document==o.CREATE:raise KeyboardInterrupt()
            return self.native(document,variables)
        self.provider.side_effect=crash
        with self.assertRaises(KeyboardInterrupt):o.place(self.req(),**v)
        self.assertEqual(OrderPlacement.objects.get().state,'SUBMITTING')
        self.assertEqual(o.place(self.req(),**v)['status'],'SUBMITTING')

    def test_known_native_rejection_allows_fix_and_new_reference_only(self):
        self.business_error='INSUFFICIENT_STOCK';v=self.values();result=o.place(self.req(),**v)
        self.assertEqual(result['status'],'REJECTED');self.assertEqual(result['failure_code'],'STOCK_INSUFFICIENT')
        ensure_cart_mutable(self.user)
        self.assertEqual(o.place(self.req(),**v)['status'],'REJECTED');self.assertEqual(self.create_count,1)
        self.business_error=None;self.assertEqual(self.place()['status'],'CREATED');self.assertEqual(self.create_count,2)

    def test_unclassified_native_error_is_not_treated_as_safe_to_retry(self):
        self.business_error='GRAPHQL_ERROR';result=self.place()
        self.assertEqual(result['status'],'UNKNOWN')
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,ensure_cart_mutable,self.user)

    def test_response_with_wrong_checkout_or_channel_never_exposes_contact(self):
        original=self.provider.side_effect
        def wrong(document,variables):
            value=original(document,variables)
            if document==o.CREATE:
                value['orderCreateFromCheckout']['order']['checkoutId']='foreign-checkout'
                value['orderCreateFromCheckout']['order']['userEmail']='private-other@example.test'
            return value
        self.provider.side_effect=wrong;result=self.place()
        self.assertEqual(result['status'],'UNKNOWN');self.assertNotIn('private-other@example.test',str(result))
        self.assertIsNone(OrderPlacement.objects.get().native_order_id)

    def test_price_change_and_unexpected_native_confirmation_require_attention(self):
        original=self.provider.side_effect
        def changed(document,variables):
            value=original(document,variables)
            if document==o.CREATE:
                value['orderCreateFromCheckout']['order']['total']['gross']['amount']='105'
                value['orderCreateFromCheckout']['order']['status']='UNFULFILLED'
            return value
        self.provider.side_effect=changed;result=self.place()
        self.assertEqual(result['status'],'CREATED_REVIEW_REQUIRED')
        self.assertEqual(set(result['order']['attention_reasons']),{'TOTAL_CHANGED','ORDER_NOT_UNCONFIRMED'})
        self.assertIsNotNone(result['order']);self.assertEqual(self.create_count,1)

    def test_native_charge_is_reported_truthfully_and_flagged_not_invented(self):
        original=self.provider.side_effect
        def charged(document,variables):
            value=original(document,variables)
            if document==o.CREATE:
                value['orderCreateFromCheckout']['order'].update(isPaid=True,totalCharged={'amount':'100','currency':'VND'})
            return value
        self.provider.side_effect=charged;result=self.place()
        self.assertIn('UNEXPECTED_PAYMENT',result['order']['attention_reasons']);self.assertTrue(result['order']['is_paid'])

    def test_channel_and_app_permission_preflight_happens_before_durable_intent(self):
        self.channel['orderSettings']['automaticallyConfirmAllNewOrders']=True
        self.error(ErrorCode.ORDER_CHANNEL_UNSAFE,self.place)
        self.channel['orderSettings']['automaticallyConfirmAllNewOrders']=False
        self.app['permissions']=[{'code':'MANAGE_PRODUCTS'}]
        self.error(ErrorCode.ORDER_INTEGRATION_UNREADY,self.place)
        self.assertEqual(self.create_count,0);self.assertEqual(OrderPlacement.objects.count(),0)

    def test_existing_gift_card_or_payment_state_is_rejected_before_order_create(self):
        for key,value in (('authorizeStatus','FULL'),('chargeStatus','FULL'),('giftCards',[{'id':'gift'}]),('totalBalance',{'amount':'90','currency':'VND'})):
            old=self.payment[key];self.payment[key]=value
            self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.place);self.payment[key]=old
        self.assertEqual(OrderPlacement.objects.count(),0)

    def test_checkout_missing_details_nonshipping_stale_timestamp_and_total(self):
        self.row['email']=None;self.error(ErrorCode.ORDER_CHECKOUT_INCOMPLETE,self.place);self.row['email']='buyer@example.test'
        self.row['isShippingRequired']=False;self.error(ErrorCode.ORDER_CHECKOUT_INCOMPLETE,self.place);self.row['isShippingRequired']=True
        self.error(ErrorCode.CONFLICT,self.place,expected_updated_at=parse_datetime(self.row['updatedAt'])+timedelta(seconds=1))
        self.error(ErrorCode.CONFLICT,self.place,expected_total=Decimal('101'))
        self.assertEqual(OrderPlacement.objects.count(),0)

    def test_known_paused_store_or_unpublished_product_cannot_be_ordered(self):
        from apps.stores.models import Store
        from apps.catalog.models import ManagedProduct
        seller=User.objects.create_user('cod_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        store=Store.objects.create(owner=seller,name='Test Store',slug='cod-store',is_suspended=True)
        product=ManagedProduct.objects.create(store=store,saleor_id='p1',variant_id='v1',name='Card',slug='cod-card',sku='COD-1',price=100,
            product_type_id='type',desired_published=True,sync_status='READY',created_by=seller,updated_by=seller)
        self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE,self.place)
        Store.objects.filter(pk=store.pk).update(is_suspended=False)
        ManagedProduct.objects.filter(pk=product.pk).update(desired_published=False)
        self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE,self.place)
        self.assertEqual(OrderPlacement.objects.count(),0)
        self.assertEqual(self.create_count,0)

    def test_terms_flags_identity_and_input_validation(self):
        self.error(ErrorCode.ORDER_TERMS_REQUIRED,self.place,accepted_terms=False)
        self.error(ErrorCode.ORDER_TERMS_REQUIRED,self.place,terms_version='old')
        for amount in ('NaN','1e3','-1','1.0000001','9'*15,True):
            self.error(ErrorCode.VALIDATION_INVALID,self.place,expected_total=amount)
        self.error(ErrorCode.VALIDATION_INVALID,self.place,expected_updated_at=timezone.now().replace(tzinfo=None))
        self.error(ErrorCode.VALIDATION_INVALID,self.place,currency='vnd')
        self.error(ErrorCode.AUTH_REQUIRED,o.place,self.req(AnonymousUser()),**self.values())
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.place)

    def test_owner_scope_for_placements_orders_and_reconciliation(self):
        v=self.values();result=o.place(self.req(),**v)
        self.error(ErrorCode.NOT_FOUND,o.get_order,self.req(self.other),result['id'])
        self.error(ErrorCode.ORDER_REQUEST_NOT_SUBMITTED,o.reconcile,self.req(self.other),v['client_reference'])
        self.error(ErrorCode.NOT_FOUND,o.get_placement,self.req(self.other),v['client_reference'])
        self.assertEqual(o.listing(self.req(self.other))['items'],[])

    def test_history_snapshot_explicit_refresh_and_no_stale_overwrite(self):
        result=self.place();native=self.native_orders[self.checkout_id]
        self.assertEqual(o.get_order(self.req(),result['id'])['status'],'UNCONFIRMED')
        old=copy.deepcopy(native);native['status']='FULFILLED';native['isPaid']=True
        native['totalCharged']={'amount':'100','currency':'VND'}
        native['updatedAt']=(timezone.now()+timedelta(seconds=1)).isoformat()
        refreshed=o.refresh(self.req(),result['id'])
        self.assertEqual(refreshed['status'],'FULFILLED');self.assertTrue(refreshed['is_paid'])
        o.finish(result['id'],old)
        self.assertEqual(o.get_order(self.req(),result['id'])['status'],'FULFILLED')
        self.assertEqual(self.create_count,1)

    def test_order_search_tracks_only_accepted_native_snapshot(self):
        result=self.place();native=self.native_orders[self.checkout_id]
        native['lines'][0]['productName']='Orchard Dragon'
        native['updatedAt']=(timezone.now()+timedelta(seconds=2)).isoformat()
        o.refresh(self.req(),result['id'])
        self.assertEqual(o.listing(self.req(),filter={'search':'Orchard Dragon'})['total_count'],1)
        old=copy.deepcopy(native);old['lines'][0]['productName']='Stale Product'
        old['updatedAt']=(timezone.now()-timedelta(seconds=2)).isoformat()
        o.finish(result['id'],old)
        self.assertEqual(o.listing(self.req(),filter={'search':'Stale Product'})['total_count'],0)
        self.assertEqual(o.listing(self.req(),filter={'search':'Orchard Dragon'})['total_count'],1)

    def test_account_revoked_during_refresh_cannot_receive_or_update_snapshot(self):
        result=self.place();native=self.native_orders[self.checkout_id]
        native['status']='FULFILLED'
        native['updatedAt']=(timezone.now()+timedelta(seconds=2)).isoformat()
        provider=self.provider.side_effect
        def revoke(query,variables):
            value=provider(query,variables)
            if query==o.READ:User.objects.filter(pk=self.user.pk).update(is_active=False)
            return value
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_REQUIRED,o.refresh,self.req(),result['id'])
        self.assertEqual(OrderPlacement.objects.get(pk=result['id']).snapshot['status'],'UNCONFIRMED')

    def test_revocation_after_native_create_keeps_proven_order_without_projection(self):
        provider=self.provider.side_effect
        def revoke(query,variables):
            value=provider(query,variables)
            if query==o.CREATE:User.objects.filter(pk=self.user.pk).update(is_active=False)
            return value
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_REQUIRED,self.place)
        self.assertEqual(OrderPlacement.objects.get().state,'CREATED')
        self.assertEqual(self.create_count,1)

    def test_revocation_during_reconcile_keeps_proven_mapping_without_projection(self):
        self.fail_after=True;values=self.values();o.place(self.req(),**values)
        provider=self.provider.side_effect
        def revoke(query,variables):
            value=provider(query,variables)
            if query==o.FIND:User.objects.filter(pk=self.user.pk).update(is_active=False)
            return value
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_REQUIRED,o.reconcile,self.req(),values['client_reference'])
        self.assertEqual(OrderPlacement.objects.get().state,'CREATED')
        self.assertEqual(self.create_count,1)

    def test_disabled_placement_does_not_prevent_recovery_or_history(self):
        self.fail_after=True;v=self.values();o.place(self.req(),**v)
        with self.policy(cod_enabled=False):
            self.assertEqual(o.reconcile(self.req(),v['client_reference'])['status'],'CREATED')
            self.assertEqual(len(o.listing(self.req())['items']),1)
            self.error(ErrorCode.FEATURE_DISABLED,self.place)
        with self.policy(history_enabled=False):self.error(ErrorCode.FEATURE_DISABLED,o.listing,self.req())

    def test_pending_queries_do_not_write_or_create_fake_order_history(self):
        self.fail_before=True;v=self.values();o.place(self.req(),**v)
        self.assertEqual(o.listing(self.req())['items'],[])
        self.assertIsNone(o.get_placement(self.req(),v['client_reference'])['order'])
        self.error(ErrorCode.VALIDATION_INVALID,o.listing,self.req(),first=21)
        self.error(ErrorCode.VALIDATION_INVALID,o.get_order,self.req(),'9'*20)
        self.assertEqual(self.create_count,1)

    def test_ambiguous_reconciliation_leaves_cart_locked(self):
        self.fail_after=True;v=self.values();o.place(self.req(),**v)
        original=self.provider.side_effect
        def duplicated(document,variables):
            value=original(document,variables)
            if document==o.FIND:value['orders']['edges']*=2
            return value
        self.provider.side_effect=duplicated
        self.error(ErrorCode.PROVIDER_UNAVAILABLE,o.reconcile,self.req(),v['client_reference'])
        self.assertEqual(OrderPlacement.objects.get().state,'UNKNOWN');self.assertEqual(self.create_count,1)

    def test_model_constraints_and_policy_bounds(self):
        result=self.place();row=OrderPlacement.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():OrderPlacement.objects.filter(pk=result['id']).update(state='PAID')
        with self.assertRaises(IntegrityError),transaction.atomic():
            OrderPlacement.objects.create(user=self.other,client_reference=uuid.uuid4(),digest='x'*64,checkout_id=row.checkout_id,
                checkout_token=row.checkout_token,channel_slug=row.channel_slug,expected_total=100,currency='VND',terms_snapshot={})
        for key,value in (('COD_ENABLED','maybe'),('PAGE_SIZE','101'),('MAX_ORDER_LINES','101'),('TERMS_VERSION','bad version'),('COD_INSTRUCTIONS','x'*3001)):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_ORDERS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
        with patch.dict(os.environ,{'POLICY_ORDERS_COD_ENABLED':'true','POLICY_ORDERS_COD_INSTRUCTIONS':''}):
            with self.assertRaises(ImproperlyConfigured):load_policy()

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_full_cod_and_history_workflow_without_native_capabilities(self):
        self.client.force_login(self.user)
        query='mutation($ref:UUID!,$t:DateTime!){placeMyCodOrder(clientReference:$ref,expectedUpdatedAt:$t,expectedTotal:"100",currency:"VND",termsVersion:"cod-v1",acceptedTerms:true){ok placement{id status order{id number status created updatedAt observedAt isPaid total{gross{amount currency}} shippingAddress{streetAddress1}}} errors{code field}}}'
        result=self.api(query,{'ref':str(uuid.uuid4()),'t':self.row['updatedAt']})
        self.assertNotIn('errors',result);payload=result['data']['placeMyCodOrder'];self.assertTrue(payload['ok'],payload)
        self.assertNotIn(self.checkout_id,str(result))
        id=payload['placement']['id']
        result=self.api('query($id:ID!){myOrders{items{id number status isPaid}} myOrder(id:$id){id lines{productName quantity} totalCharged{amount currency}}}',{'id':id})
        self.assertNotIn('errors',result);self.assertEqual(len(result['data']['myOrders']['items']),1)
        self.client.force_login(self.other)
        result=self.api('query($id:ID!){myOrder(id:$id){email}}',{'id':id})
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post('/graphql/',{'query':query},content_type='application/json').status_code,403)

    def test_no_activity_collection_and_no_payment_mutations(self):
        self.place();self.assertEqual(self.create_count,1)
        self.assertEqual([doc for doc,_ in self.calls if doc.startswith('mutation')],[o.CREATE])
        # TestCase forbids the activity alias; hidden collection would fail.


class OrderDurabilityTests(OrderFixture,TransactionTestCase):
    def test_native_write_runs_after_local_transaction_commits(self):
        original=self.provider.side_effect;observations=[]
        def inspect(document,variables):
            if document==o.CREATE:
                observations.append((connection.in_atomic_block,OrderPlacement.objects.get().state))
            return original(document,variables)
        self.provider.side_effect=inspect;self.place()
        self.assertEqual(observations,[(False,'SUBMITTING')])

    def test_outer_transaction_is_rejected_before_any_native_write(self):
        with self.assertRaises(RuntimeError),transaction.atomic():self.place()
        self.assertEqual(self.create_count,0);self.assertEqual(OrderPlacement.objects.count(),0)


class OrderTransportTests(SimpleTestCase):
    def test_core_and_optional_order_queries_match_the_pinned_native_schema(self):
        for document in (o.CREATE,o.FIND,o.READ,o.PROOF_READ,o.CHANNEL,o.PAYMENT):
            self.assertEqual(validate(schema(),parse(document)),[])

    def test_exact_json_and_dedicated_token_with_redirect_rejection(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,size):return b'{"data":{"amount":0.1234567890123456789}}'
        with self.settings(SALEOR_ORDERS_APP_TOKEN='dedicated-order-token',SALEOR_APP_TOKEN='catalog-token'):
            with patch.object(order_client,'build_opener') as factory:
                factory.return_value.open.return_value=Response()
                result=order_client.query('query{app{id}}',{})
                request=factory.return_value.open.call_args.args[0]
                self.assertEqual(request.get_header('Authorization'),'Bearer dedicated-order-token')
                self.assertIsInstance(factory.call_args.args[0],order_client.NoRedirect)
                self.assertEqual(result['amount'],Decimal('0.1234567890123456789'))


    def test_provider_diagnostics_exclude_messages_tokens_and_response_payload(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,size):
                return json.dumps({'data':{'order':None},'errors':[{
                    'message':'private@example.test private-token checkout-secret',
                    'path':['order','private-value'],
                    'extensions':{'exception':{'code':'PermissionDenied','stacktrace':['private-token']}}}]}).encode()
        with self.settings(SALEOR_ORDERS_APP_TOKEN='private-token'),patch.object(order_client,'build_opener') as factory:
            factory.return_value.open.return_value=Response()
            with self.assertLogs('apps.commerce.order_client',level='WARNING') as records:
                with self.assertRaises(DomainError):order_client.query('query{order{id}}',{})
        output=' '.join(records.output)
        self.assertIn('operation=order',output)
        self.assertIn('PermissionDenied',output)
        self.assertIn('path=order',output)
        for private in ('private@example.test','private-token','checkout-secret','private-value'):
            self.assertNotIn(private,output)

    def test_missing_token_network_partial_read_and_bad_body_are_safe(self):
        with self.settings(SALEOR_ORDERS_APP_TOKEN=''):
            with self.assertRaises(DomainError) as caught:order_client.query('query{app{id}}',{})
            self.assertEqual(caught.exception.code,ErrorCode.INTEGRATION_NOT_CONFIGURED)
        for error in (URLError('secret native capability'),IncompleteRead(b'private'),HTTPError('https://provider',302,'redirect',{},None)):
            with self.settings(SALEOR_ORDERS_APP_TOKEN='private-token'),patch.object(order_client,'build_opener') as factory:
                factory.return_value.open.side_effect=error
                with self.assertRaises(DomainError) as caught:order_client.query('query{app{id}}',{})
                self.assertNotIn('private-token',str(caught.exception));self.assertNotIn('secret native capability',str(caught.exception))
