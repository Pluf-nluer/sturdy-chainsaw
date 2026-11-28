# SPDX-License-Identifier: AGPL-3.0-only
"""Order-bound credit conservation, uncertain native outcomes and settlement races."""
import copy
import importlib
import io
import json
import os
import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection, connections, close_old_connections, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from graphql import parse, validate
from graphql.execution.values import get_variable_values

from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.core.schema import schema
from apps.fuzcake.models import Persona, Wallet, WalletEntry
from apps.fuzcake.wallet import wallet_scope, snapshot as wallet_snapshot, CAPACITY
from apps.stores.models import Store
from apps.commerce import (orders, wallet_payments as w, seller_orders as seller, demo_shipping,
    order_governance as g, cancellations as c, cancellation_execution as execution)
from apps.commerce.models import (WalletOrderPayment as Payment, WalletPaymentEvent as Event,
    OrderPlacement, OrderReceiptConfirmation, OrderSellerEntitlement, SellerOrderWork,
    DemoShipment, DemoShipmentEvent, OrderCancellationRequest, OrderCancellationExecution,
    WalletSettlementCursor, WalletPaymentTermsVersion)
from .test_orders import OrderFixture, schema as pinned_schema

EXTRA_KEYS=('authorizeStatus','totalAuthorized','transactions','payments','giftCards','fulfillments','metadata')


class WalletFixture(OrderFixture):
    def setUp(self):
        super().setUp();policy=copy.deepcopy(settings.POLICY)
        for section in ('wallet_payments','seller_orders','manual_operations','demo_shipping','order_governance'):
            policy[section]['enabled']=True
        policy['wallet_payments']['auto_release_enabled']=True
        policy['order_cancellations'].update(enabled=True,execution_enabled=True,seller_execution_enabled=True)
        self.enterContext(self.settings(FUZCAKE_ENABLED=True,POLICY=policy))
        self.seller=User.objects.create_user('avery_morgan','avery.morgan@fuzcake.set',None,display_name='Avery Morgan',role='SELLER')
        self.admin=User.objects.create_user('jordan_hayes','jordan.hayes@fuzcake.set',None,display_name='Jordan Hayes',role='ADMIN',is_superuser=True)
        self.store=Store.objects.create(owner=self.seller,name='Orchard Editions',slug='orchard-wallet')
        ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Collection album',slug='wallet-album',sku='WALLET-ALBUM',
            price=100,product_type_id='album',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        for index,user,balance in [(1,self.user,1000),(161,self.seller,200),(200,self.admin,300)]:
            Persona.objects.create(index=index,user=user);wallet=Wallet.objects.create(user=user,balance=balance)
            WalletEntry.objects.create(wallet=wallet,reference='opening-credit',amount=balance)
        self.buyer_wallet=Wallet.objects.get(user=self.user);self.seller_wallet=Wallet.objects.get(user=self.seller)
        self.provider.side_effect=self.native_wallet;self.cancel_calls=0

    def wallet_values(self,**changes):
        return dict(self.values(**changes),payment_method=w.METHOD,wallet_scope=wallet_scope(self.buyer_wallet),wallet_terms_digest=w.terms_digest(),terms_version=w.config()['terms_version'])

    def buy(self,**changes):
        values=self.wallet_values();values.update(changes);return orders.place(self.req(),**values)

    def native_order(self,checkout_id):
        value=super().native_order(checkout_id);value['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}}
        value.update(authorizeStatus='NONE',totalAuthorized={'amount':'0','currency':'VND'},transactions=[],payments=[],giftCards=[],fulfillments=[],metadata=[{'key':'cxtra.payment_method','value':w.METHOD}])
        return value

    def native_wallet(self,document,variables):
        native_create=orders.CREATE.replace('value:"COD"','value:"FUZCAKE_WALLET"')
        if document==native_create:
            tree=parse(document);self.assertEqual(validate(pinned_schema(),tree),[])
            self.assertNotIsInstance(get_variable_values(pinned_schema(),tree.definitions[0].variable_definitions,variables),list)
            self.buyer_wallet.refresh_from_db();self.assertEqual(self.buyer_wallet.held_balance,100)
            result=self.native(orders.CREATE,variables)
        elif document==execution.PREFLIGHT:
            tree=parse(document);self.assertEqual(validate(pinned_schema(),tree),[])
            self.calls.append((document,copy.deepcopy(variables)))
            return {'order':copy.deepcopy(next(v for v in self.native_orders.values() if v['id']==variables['id']))}
        elif document==execution.CANCEL:
            self.assertEqual(validate(pinned_schema(),parse(document)),[]);self.cancel_calls+=1
            value=next(v for v in self.native_orders.values() if v['id']==variables['id'])
            value.update(status='CANCELED',updatedAt=timezone.now().isoformat())
            projection=copy.deepcopy(value)
            for key in EXTRA_KEYS:projection.pop(key,None)
            for line in projection['lines']:line.pop('variant',None)
            return {'orderCancel':{'order':projection,'errors':[]}}
        else:result=self.native(document,variables)
        # Do not return financial/metadata fields which the fixed document did
        # not select; the full preflight above remains a separate contract.
        payload=result.get('order') or (result.get('orderCreateFromCheckout') or {}).get('order')
        if payload:
            for key in EXTRA_KEYS:payload.pop(key,None)
        for edge in (result.get('orders') or {}).get('edges',[]):
            for key in EXTRA_KEYS:edge['node'].pop(key,None)
        return result

    def wallet_payment(self):return Payment.objects.select_related('placement').get()

    def delivered(self,payment=None):
        payment=payment or self.wallet_payment();ent=OrderSellerEntitlement.objects.get(placement=payment.placement)
        row=seller.refresh(self.req(self.seller),ent.pk,mode='MANUAL')
        for status in ('ACCEPTED','PACKING','READY_FOR_HANDOVER','HANDED_OVER'):
            changes=dict(carrier='SweetLemon Delivery',tracking_number='SWEET-DELIVERY',handover_reference='Orchard collection 21',shipping_fee=23000,shipping_currency='VND') if status=='HANDED_OVER' else {}
            row,_=seller.advance(self.req(self.seller),ent.pk,uuid.uuid4(),row['revision'],row['snapshot_revision'],status,True,mode='MANUAL',**changes)
        shipment=DemoShipment.objects.get(pk=row['shipment_id'])
        for status in ('IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):
            result,_=demo_shipping.update(self.req(self.admin),shipment.pk,uuid.uuid4(),shipment.revision,status,mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())
            shipment.refresh_from_db()
        return shipment

    def complete(self,payment=None,**changes):
        payment=payment or self.wallet_payment();values=dict(id=payment.pk,expected_revision=payment.revision,client_reference=uuid.uuid4(),action='COMPLETE',acknowledged=True)
        values.update(changes);return w.execute(self.req(),**values)

    def refund(self,payment=None,**changes):
        payment=payment or self.wallet_payment();values=dict(id=payment.pk,expected_revision=payment.revision,client_reference=uuid.uuid4(),action='REFUND',acknowledged=True)
        values.update(changes);return w.execute(self.req(),**values)

    def cancel(self,payment=None):
        payment=payment or self.wallet_payment();order=OrderPlacement.objects.get(pk=payment.placement_id)
        row,_=c.open_request(self.req(),order.pk,uuid.uuid4(),parse_datetime(order.snapshot['updated_at']),'CHANGED_MIND','Please cancel this purchase.')
        g.decide_cancellation(self.req(self.seller),row['id'],uuid.uuid4(),row['revision'],True)
        request=OrderCancellationRequest.objects.get(pk=row['id'])
        row,_=c.review(self.req(self.admin),row['id'],uuid.uuid4(),request.revision,'AWAITING_NATIVE_CANCELLATION','Both parties agreed to cancel.')
        return execution.execute(self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],row['native_updated_at'],'Cancel the mutually agreed whole order.')

    def balances(self):
        self.buyer_wallet.refresh_from_db();self.seller_wallet.refresh_from_db()
        return (self.buyer_wallet.balance,self.buyer_wallet.held_balance,self.seller_wallet.balance)


class WalletPaymentTests(WalletFixture,TestCase):
    def test_mixed_shop_checkout_is_rejected_without_partial_credit_or_native_order(self):
        seller=User.objects.create_user('other_seller','other.seller@example.test',None,display_name='Other seller',role='SELLER')
        store=Store.objects.create(owner=seller,name='Second collection',slug='second-wallet-store')
        ManagedProduct.objects.create(store=store,saleor_id='p2',variant_id='v2',name='Second album',slug='second-album',sku='SECOND-ALBUM',
            price=50,product_type_id='album',desired_published=True,sync_status='READY',created_by=seller,updated_by=seller)
        line=self.row['lines'][0]
        line['quantity']=1
        def taxed(amount):
            return {kind:{'amount':str(amount),'currency':'VND'} for kind in ('net','gross')}
        for field in ('unitPrice','totalPrice'):
            line[field]=taxed(50)
        second=copy.deepcopy(line)
        second['id']='second-checkout-line'
        second['variant'].update(id='v2',sku='SECOND-ALBUM',product={'id':'p2','name':'Second album','slug':'second-album','thumbnail':None})
        self.row['lines'].append(second)
        self.row.update(subtotalPrice=taxed(100),shippingPrice=taxed(100),totalPrice=taxed(200))
        from apps.commerce import checkout
        prepared=checkout.project(self.user,self.link,self.row)
        self.assertTrue(prepared['details_complete'],prepared)
        entries=WalletEntry.objects.count()
        self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.buy,expected_total=Decimal(200))
        self.assertEqual(self.balances(),(1000,0,200))
        self.assertEqual(WalletEntry.objects.count(),entries)
        self.assertFalse(OrderPlacement.objects.exists())
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Event.objects.exists())
        self.assertEqual(self.create_count,0)

    def test_reservation_commits_before_create_and_replay_does_not_hold_twice(self):
        values=self.wallet_values();row=orders.place(self.req(),**values)
        self.assertEqual(row['payment_method'],w.METHOD);self.assertEqual(self.wallet_payment().status,'HELD')
        self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.create_count,1)
        orders.place(self.req(),**values)
        self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.create_count,1)
        self.assertEqual(list(Event.objects.values_list('kind',flat=True)),['RESERVED','CREATED'])

    def test_insufficient_funds_stale_scope_and_missing_seller_wallet_fail_before_create(self):
        Wallet.objects.filter(pk=self.buyer_wallet.pk).update(held_balance=950)
        self.error(ErrorCode.WALLET_INSUFFICIENT_FUNDS,self.buy)
        self.assertFalse(OrderPlacement.objects.exists());self.assertEqual(self.create_count,0)
        Wallet.objects.filter(pk=self.buyer_wallet.pk).update(held_balance=0)
        self.error(ErrorCode.CONFLICT,self.buy,wallet_scope='x'*64)
        WalletEntry.objects.filter(wallet=self.seller_wallet).delete();self.seller_wallet.delete()
        self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.buy)
        self.assertEqual(self.create_count,0)

    def test_unknown_native_result_retains_hold_and_read_recovery_activates_same_payment(self):
        self.fail_after=True;values=self.wallet_values();row=orders.place(self.req(),**values)
        self.assertEqual(row['status'],'UNKNOWN');self.assertEqual(self.wallet_payment().status,'RESERVED')
        self.assertEqual(self.balances(),(1000,100,200));self.fail_after=False
        orders.reconcile(self.req(),values['client_reference'])
        self.assertEqual(self.wallet_payment().status,'HELD');self.assertEqual(self.create_count,1)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_no_match_or_timeout_never_releases_credit_and_blocks_new_intent(self):
        self.fail_before=True;values=self.wallet_values();orders.place(self.req(),**values)
        orders.reconcile(self.req(),values['client_reference'])
        self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.wallet_payment().status,'RESERVED')
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,self.buy)
        self.assertEqual(self.create_count,1)

    def test_classified_rejection_voids_reservation_atomically(self):
        self.business_error='INSUFFICIENT_STOCK';row=self.buy()
        self.assertEqual(row['status'],'REJECTED');self.assertEqual(self.wallet_payment().status,'VOIDED')
        self.assertEqual(self.balances(),(1000,0,200));self.assertFalse(WalletEntry.objects.filter(reference__startswith='wallet-order:').exists())

    def test_buyer_receipt_settles_conserved_credit_and_keeps_native_unpaid(self):
        self.buy();self.delivered();row,recorded=self.complete()
        self.assertTrue(recorded);self.assertEqual(row['status'],'RELEASED')
        self.assertEqual(self.balances(),(900,0,300));self.assertEqual(sum(Wallet.objects.filter(user__in=[self.user,self.seller]).values_list('balance',flat=True)),1200)
        self.assertEqual(list(WalletEntry.objects.filter(reference__startswith='wallet-order:').order_by('id').values_list('amount',flat=True)),[-100,100])
        receipt=OrderReceiptConfirmation.objects.get();self.assertEqual(receipt.confirmed_by,self.user)
        self.assertEqual(receipt.snapshot['source'],'FUZCAKE_WALLET_BUYER_RECEIPT')
        self.assertFalse(self.native_orders[self.checkout_id]['isPaid']);self.assertEqual(self.create_count,1)
        from apps.catalog.product_reviews import eligibility
        self.assertFalse(eligibility(self.req(),receipt.placement_id)['receipt_required'])
        self.assertEqual(receipt.review_window_days,14)

    def test_complete_requires_explicit_receipt_delivered_parcel_and_no_open_case(self):
        self.buy();self.error(ErrorCode.ORDER_RECEIPT_NOT_READY,self.complete)
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.complete,acknowledged=False)
        self.delivered();ent=OrderSellerEntitlement.objects.get()
        g.open_complaint(self.req(),ent.pk,uuid.uuid4(),'DAMAGED','The packaging needs a review.',True)
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.complete)
        self.assertEqual(self.balances(),(1000,100,200));self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_verified_cancellation_refunds_hold_even_after_private_inquiry_cleanup(self):
        self.buy();self.cancel();payment=self.wallet_payment()
        OrderCancellationRequest.objects.filter(placement_id=payment.placement_id).update(closed_at=timezone.now()-timedelta(days=1000))
        call_command('prune_order_cancellations',stdout=io.StringIO())
        self.assertFalse(OrderCancellationRequest.objects.filter(placement_id=payment.placement_id).exists())
        row,recorded=self.refund()
        self.assertTrue(recorded);self.assertEqual(row['status'],'REFUNDED')
        self.assertEqual(self.balances(),(1000,0,200));self.assertEqual(self.cancel_calls,1)
        self.assertFalse(WalletEntry.objects.filter(reference__startswith='wallet-order:').exists())

    def test_cancellation_inquiry_or_native_cancel_alone_is_not_a_refund(self):
        self.buy();self.error(ErrorCode.ORDER_CONSENT_REQUIRED,self.refund)
        self.native_orders[self.checkout_id]['status']='CANCELED'
        self.error(ErrorCode.ORDER_CONSENT_REQUIRED,self.refund)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_due_release_uses_recorded_delivery_and_does_not_fabricate_buyer_receipt(self):
        self.buy();shipment=self.delivered()
        self.assertEqual(w.settle_due()['released'],0)
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(occurred_at=timezone.now()-timedelta(days=20))
        self.assertEqual(w.settle_due()['released'],0)
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(recorded_at=timezone.now()-timedelta(days=8))
        self.assertEqual(w.settle_due()['released'],1);self.assertFalse(OrderReceiptConfirmation.objects.exists())
        self.assertEqual(self.balances(),(900,0,300));self.assertEqual(w.settle_due()['released'],0)
        self.assertIsNone(Event.objects.get(kind='AUTO_RELEASE').actor_id)

    def test_frozen_release_days_and_feature_off_keep_recovery_and_terminal_actions(self):
        values=self.wallet_values();orders.place(self.req(),**values);payment=self.wallet_payment();self.delivered()
        policy=copy.deepcopy(settings.POLICY);policy['wallet_payments'].update(enabled=False,release_days=1)
        with self.settings(POLICY=policy):
            self.assertEqual(w.detail(self.req(),payment.pk)['release_days'],7)
            orders.place(self.req(),**values)
            self.assertEqual(self.complete()[0]['status'],'RELEASED')
        self.assertEqual(self.balances(),(900,0,300))

    def test_native_payment_total_or_mapping_drift_blocks_disposition_without_losing_hold(self):
        self.buy();self.delivered();native=self.native_orders[self.checkout_id]
        native['isPaid']=True;self.error(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED,self.complete)
        native['isPaid']=False;native['transactions']=[{'id':'external-transaction'}]
        self.error(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED,self.complete)
        native['transactions']=[];native['lines'][0]['variant']['id']='replacement'
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.complete)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_recipient_capacity_error_and_rollback_preserve_both_wallets(self):
        self.buy();self.delivered()
        with patch('apps.commerce.wallet_payments.CAPACITY',Decimal('250')):
            self.error(ErrorCode.WALLET_RECIPIENT_LIMIT,self.complete)
        self.assertEqual(self.balances(),(1000,100,200));self.assertFalse(OrderReceiptConfirmation.objects.exists())
        with patch('apps.commerce.wallet_payments.append',side_effect=RuntimeError('Isolated event failure')):
            with self.assertRaises(RuntimeError):self.complete()
        self.assertEqual(self.balances(),(1000,100,200));self.assertFalse(OrderReceiptConfirmation.objects.exists())
        self.assertFalse(WalletEntry.objects.filter(reference__startswith='wallet-order:').exists())

    def test_owner_seller_admin_scope_and_current_session_guards(self):
        self.buy();payment=self.wallet_payment()
        self.error(ErrorCode.AUTH_REQUIRED,w.detail,self.req(AnonymousUser()),payment.pk)
        self.error(ErrorCode.NOT_FOUND,w.detail,self.req(self.other),payment.pk)
        self.assertEqual(w.listing(self.req(self.seller),side='seller')['total_count'],1)
        self.error(ErrorCode.AUTH_FORBIDDEN,w.detail,self.req(self.seller),payment.pk,'admin')
        User.objects.filter(pk=self.user.pk).update(session_version=1)
        self.error(ErrorCode.AUTH_REQUIRED,w.detail,self.req(),payment.pk)

    def test_replay_after_settlement_is_payload_bound_and_never_pays_twice(self):
        self.buy();self.delivered();ref=uuid.uuid4();payment=self.wallet_payment();row,_=self.complete(client_reference=ref)
        self.assertFalse(self.complete(payment,client_reference=ref)[1])
        self.error(ErrorCode.CONFLICT,self.complete,payment,client_reference=ref,action='REFUND')
        self.error(ErrorCode.CONFLICT,self.complete)
        self.assertEqual(self.balances(),(900,0,300));self.assertEqual(WalletEntry.objects.filter(reference__startswith='wallet-order:').count(),2)

    def test_wallet_statement_classifies_new_entries_by_relationship_not_legacy_prefix(self):
        self.buy();self.delivered();self.complete();self.buyer_wallet.refresh_from_db();self.seller_wallet.refresh_from_db()
        self.assertEqual(wallet_snapshot(self.buyer_wallet)['transactions'][0]['kind'],'ORDER_DEBIT')
        self.assertEqual(wallet_snapshot(self.seller_wallet)['transactions'][0]['kind'],'ORDER_CREDIT')
        WalletEntry.objects.create(wallet=self.buyer_wallet,reference='wallet-order:historical',amount=1)
        self.assertEqual(wallet_snapshot(self.buyer_wallet)['transactions'][0]['kind'],'OPENING_CREDIT')

    def test_new_policy_and_unsupported_currency_or_self_shop_cannot_create_intent(self):
        self.error(ErrorCode.ORDER_TERMS_REQUIRED,self.buy,terms_version='cod-v1')
        self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.buy,currency='USD')
        Store.objects.filter(pk=self.store.pk).update(owner=self.user)
        self.error(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,self.buy)
        self.assertFalse(OrderPlacement.objects.exists())

    def test_database_constraints_and_reverse_guard_preserve_credit_history(self):
        self.buy();payment=self.wallet_payment()
        with self.assertRaises(IntegrityError),transaction.atomic():Payment.objects.filter(pk=payment.pk).update(status='RELEASED')
        migration=importlib.import_module('apps.commerce.migrations.0026_wallet_order_payments')
        with self.assertRaisesRegex(RuntimeError,'do not discard wallet obligations'):
            migration.preserve_wallet_history(apps,type('Editor',(),{'connection':connection})())

    def test_graphql_place_scope_errors_and_csrf(self):
        values=self.wallet_values();query='mutation($r:UUID!,$t:DateTime!,$s:String!,$d:String!){placeMyWalletOrder(clientReference:$r,expectedUpdatedAt:$t,expectedTotal:"100",currency:"VND",termsVersion:"5.0.0",acceptedTerms:true,walletScope:$s,walletTermsDigest:$d){ok placement{id status paymentMethod} errors{code}}}'
        variables=dict(r=str(values['client_reference']),t=values['expected_updated_at'].isoformat(),s=values['wallet_scope'],d=values['wallet_terms_digest'])
        result=schema.execute(query,variable_values=variables,context_value=self.req())
        self.assertIsNone(result.errors);self.assertTrue(result.data['placeMyWalletOrder']['ok'])
        public=schema.execute('{publicConfig{walletPayments{enabled maxAmountVnd releaseDays termsVersion}}}',context_value=self.req())
        self.assertIsNone(public.errors);self.assertEqual(public.data['publicConfig']['walletPayments']['maxAmountVnd'],'100000000')
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        self.assertEqual(client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').status_code,403)
        for field in ('buyerWalletId','sellerWalletId','buyerBalance','email','evidenceReference'):
            invalid=schema.execute('{myWalletPayments{items{'+field+'}}}',context_value=self.req())
            self.assertTrue(invalid.errors)

    def test_late_buyer_receipt_after_auto_release_enables_review_without_second_transfer(self):
        self.buy();shipment=self.delivered()
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(recorded_at=timezone.now()-timedelta(days=8))
        self.assertEqual(w.settle_due()['released'],1);self.assertFalse(OrderReceiptConfirmation.objects.exists())
        before=self.balances();row,recorded=self.complete()
        self.assertTrue(recorded);self.assertEqual(row['status'],'RELEASED');self.assertEqual(self.balances(),before)
        self.assertEqual(Event.objects.last().kind,'BUYER_RECEIPT');self.assertEqual(WalletEntry.objects.filter(reference__startswith='wallet-order:').count(),2)
        self.assertEqual(OrderReceiptConfirmation.objects.get().confirmed_by,self.user)

    def test_optional_proof_outage_keeps_mapping_and_reservation_until_owner_refresh(self):
        original=self.provider.side_effect
        def unavailable(document,variables):
            if document==orders.PROOF_READ:return {'order':None}
            return original(document,variables)
        self.provider.side_effect=unavailable;row=self.buy()
        self.assertEqual(row['status'],'CREATED');self.assertEqual(self.wallet_payment().status,'RESERVED')
        self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.create_count,1)
        self.provider.side_effect=original;orders.refresh(self.req(),row['id'])
        self.assertEqual(self.wallet_payment().status,'HELD');self.assertEqual(self.create_count,1)

    def test_activation_audit_failure_keeps_mapping_and_recovers_without_resubmit(self):
        original=w.append
        def unavailable(row,user,ref,hashed,kind,buyer,seller=None):
            if kind=='CREATED':raise RuntimeError('Isolated activation audit failure')
            return original(row,user,ref,hashed,kind,buyer,seller)
        values=self.wallet_values()
        with patch('apps.commerce.wallet_payments.append',side_effect=unavailable):row=orders.place(self.req(),**values)
        self.assertEqual(row['status'],'CREATED');self.assertEqual(self.wallet_payment().status,'RESERVED')
        orders.refresh(self.req(),row['id'])
        self.assertEqual(self.wallet_payment().status,'HELD');self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.create_count,1)

    def test_scope_and_session_are_rechecked_after_native_read(self):
        self.buy();self.delivered();original=self.provider.side_effect
        def revoked(document,variables):
            value=original(document,variables)
            if document==execution.PREFLIGHT:User.objects.filter(pk=self.user.pk).update(session_version=1)
            return value
        self.provider.side_effect=revoked
        self.error(ErrorCode.AUTH_REQUIRED,self.complete)
        self.assertEqual(self.balances(),(1000,100,200));self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_admin_role_alone_cannot_manage_payments_and_admin_buyer_can_cancel_with_consent(self):
        self.user.role='ADMIN';self.user.is_superuser=True;self.user.save()
        self.admin=self.user;self.buy();self.cancel()
        self.assertEqual(self.refund()[0]['status'],'REFUNDED');self.assertEqual(self.balances(),(1000,0,200))
        viewer=User.objects.create_user('wallet_observer','observer@fuzcake.set',None,display_name='Payton Stone',role='ADMIN')
        self.error(ErrorCode.AUTH_FORBIDDEN,w.detail,self.req(viewer),self.wallet_payment().pk,'admin')
        viewer.user_permissions.add(Permission.objects.get(codename='view_wallet_payments'))
        self.assertEqual(w.detail(self.req(viewer),self.wallet_payment().pk,'admin')['status'],'REFUNDED')
        self.error(ErrorCode.AUTH_FORBIDDEN,w.execute,self.req(viewer),self.wallet_payment().pk,3,uuid.uuid4(),'REFUND',True,'admin')

    def test_admin_seller_is_a_real_cancellation_counterparty(self):
        self.seller.role='ADMIN';self.seller.save(update_fields=['role'])
        self.buy();self.cancel();self.assertEqual(self.refund()[0]['status'],'REFUNDED')

    def test_dispute_pauses_due_release_and_scan_cursor_rotates(self):
        self.buy();shipment=self.delivered();ent=OrderSellerEntitlement.objects.get()
        g.open_complaint(self.req(),ent.pk,uuid.uuid4(),'DAMAGED','Please inspect the damaged package.',True)
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(recorded_at=timezone.now()-timedelta(days=8))
        self.assertEqual(w.settle_due()['released'],0);self.assertEqual(self.balances(),(1000,100,200))
        self.assertTrue(w.detail(self.req(),self.wallet_payment().pk)['has_open_case'])

    def test_scan_high_water_mark_revisits_old_holds_under_new_arrivals(self):
        self.buy();original=self.wallet_payment()
        def clone():
            order=OrderPlacement.objects.get(pk=original.placement_id);order.pk=None;order.client_reference=uuid.uuid4();order.checkout_id=uuid.uuid4().hex;order.checkout_token=uuid.uuid4();order.native_order_id=uuid.uuid4().hex;order.save()
            return Payment.objects.create(placement=order,buyer_wallet=self.buyer_wallet,seller_wallet=self.seller_wallet,store=self.store,amount=100,release_days=7,terms=original.terms,status='HELD')
        second=clone();policy=copy.deepcopy(settings.POLICY);policy['wallet_payments']['batch_size']=1
        with self.settings(POLICY=policy):
            w.settle_due();clone();cursor=WalletSettlementCursor.objects.get();self.assertEqual(cursor.end_id,second.pk)
            w.settle_due();self.assertEqual(WalletSettlementCursor.objects.get().last_id,second.pk)
            w.settle_due();self.assertEqual(WalletSettlementCursor.objects.get().last_id,original.pk)

    def test_notifications_are_private_and_rollback_with_credit(self):
        from apps.notifications.models import NotificationEvent,Notification,NotificationPreference
        from apps.notifications.services import dispatch
        policy=copy.deepcopy(settings.POLICY);policy['notifications']['enabled']=True
        with self.settings(POLICY=policy):
            self.buy();self.delivered();NotificationPreference.objects.create(user=self.seller,category='ORDERS',enabled=False)
            with patch('apps.notifications.signals.emit',side_effect=RuntimeError('Isolated wallet outbox failure')):
                with self.assertRaises(RuntimeError):self.complete()
            self.assertEqual(self.balances(),(1000,100,200));self.assertFalse(OrderReceiptConfirmation.objects.exists())
            self.complete();dispatch();event=NotificationEvent.objects.get(kind='WALLET_PAYMENT_BUYER_RELEASE')
            self.assertFalse(Notification.objects.filter(event=event).exists())
            for private in ('buyer_wallet','seller_wallet','@','balance'):self.assertNotIn(private,event.body)

    def test_payment_overview_separates_wallet_credit_from_native_and_cash(self):
        self.buy()
        from apps.commerce.payment_overview import get
        view=get(self.req(),self.wallet_payment().placement_id)
        self.assertEqual(view['wallet_credit']['status'],'HELD');self.assertTrue(view['wallet_credit']['test_credit'])
        self.assertFalse(view['native']['is_paid']);self.assertEqual(view['cod_cash']['availability'],'DISABLED')

    def test_local_finalization_failure_keeps_durable_hold_until_reconciliation(self):
        values=self.wallet_values()
        with patch('apps.commerce.wallet_payments.native_created',side_effect=RuntimeError('Isolated finalization failure')):
            row=orders.place(self.req(),**values)
        self.assertEqual(row['status'],'UNKNOWN');self.assertEqual(self.wallet_payment().status,'RESERVED')
        orders.reconcile(self.req(),values['client_reference'])
        self.assertEqual(self.wallet_payment().status,'HELD');self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(self.create_count,1)


    def test_closed_complaint_does_not_restart_automatic_payout_without_a_new_decision(self):
        self.buy();shipment=self.delivered();ent=OrderSellerEntitlement.objects.get()
        case,_=g.open_complaint(self.req(),ent.pk,uuid.uuid4(),'DAMAGED','Please inspect this package.',True)
        g.close_complaint(self.req(),case['id'],uuid.uuid4(),case['revision'],'The issue has been discussed.',withdraw=True)
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(recorded_at=timezone.now()-timedelta(days=8))
        self.assertEqual(w.settle_due()['released'],0);self.assertTrue(self.wallet_payment().release_review_required)
        self.assertEqual(w.listing(self.req(self.admin),'admin',release_review_required=True)['total_count'],1)
        self.assertEqual(self.complete()[0]['status'],'RELEASED');self.assertFalse(self.wallet_payment().release_review_required)
        self.assertEqual(self.balances(),(900,0,300))


    def test_terms_changed_after_checkout_open_requires_review_before_reserving(self):
        values=self.wallet_values();policy=copy.deepcopy(settings.POLICY);policy['wallet_payments']['release_days']=1
        with self.settings(POLICY=policy):self.error(ErrorCode.CONFLICT,orders.place,self.req(),**values)
        self.assertFalse(OrderPlacement.objects.exists());self.assertEqual(self.balances(),(1000,0,200));self.assertEqual(self.create_count,0)

    def test_used_terms_version_is_immutable_and_new_version_can_be_used(self):
        WalletPaymentTermsVersion.objects.create(version='5.0.0',digest=w.terms_digest(),terms=w.frozen_terms())
        policy=copy.deepcopy(settings.POLICY);policy['wallet_payments']['release_days']=1
        with self.settings(POLICY=policy):
            self.error(ErrorCode.CONFLICT,self.buy)
            self.assertFalse(OrderPlacement.objects.exists());self.assertEqual(self.balances(),(1000,0,200))
            policy['wallet_payments']['terms_version']='5.0.1'
            self.buy()
        self.assertEqual(self.wallet_payment().release_days,1)
        self.assertEqual(WalletPaymentTermsVersion.objects.count(),2);self.assertEqual(self.create_count,1)



class WalletPaymentConcurrencyTests(WalletFixture,TransactionTestCase):
    def race(self,actions):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL row locks required')
        barrier=threading.Barrier(2);results=[]
        def run(action):
            close_old_connections()
            try:barrier.wait(timeout=10);result=action();results.append(('OK',result[1]))
            except DomainError as error:results.append(('ERROR',error.code))
            except Exception as error:results.append(('UNEXPECTED',repr(error)))
            finally:connections.close_all()
        threads=[threading.Thread(target=run,args=(action,)) for action in actions]
        for thread in threads:thread.start()
        for thread in threads:thread.join(30)
        self.assertFalse(any(thread.is_alive() for thread in threads));self.assertFalse(any(r[0]=='UNEXPECTED' for r in results),results)
        return results

    def test_two_buyer_completions_credit_seller_once(self):
        self.buy();self.delivered();payment=self.wallet_payment()
        results=self.race([lambda:self.complete(payment),lambda:self.complete(payment)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(self.balances(),(900,0,300))
        self.assertEqual(WalletEntry.objects.filter(reference__startswith='wallet-order:').count(),2)

    def test_same_completion_nonce_returns_one_record_and_one_replay(self):
        self.buy();self.delivered();payment=self.wallet_payment();ref=uuid.uuid4()
        results=self.race([lambda:self.complete(payment,client_reference=ref)]*2)
        self.assertEqual(sorted(results),[('OK',False),('OK',True)]);self.assertEqual(self.balances(),(900,0,300))

    def test_due_admin_release_races_buyer_receipt_without_double_disposition(self):
        self.buy();shipment=self.delivered();payment=self.wallet_payment()
        DemoShipmentEvent.objects.filter(shipment=shipment,status='DELIVERED').update(recorded_at=timezone.now()-timedelta(days=8))
        results=self.race([lambda:self.complete(payment),lambda:w.execute(self.req(self.admin),payment.pk,payment.revision,uuid.uuid4(),'RELEASE',True,'admin')])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(self.balances(),(900,0,300))

    def test_concurrent_refunds_release_only_one_reservation(self):
        self.buy();self.cancel();payment=self.wallet_payment()
        results=self.race([lambda:self.refund(payment),lambda:self.refund(payment)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(self.balances(),(1000,0,200))

    def test_complaint_and_release_serialize_on_the_same_order(self):
        self.buy();self.delivered();payment=self.wallet_payment();ent=OrderSellerEntitlement.objects.get()
        results=self.race([lambda:self.complete(payment),lambda:g.open_complaint(self.req(),ent.pk,uuid.uuid4(),'DAMAGED','Please review the package.',True)])
        row=self.wallet_payment()
        self.assertEqual(self.balances(),(900,0,300) if row.status=='RELEASED' else (1000,100,200))
        if row.status=='HELD':self.assertTrue(g.active_cases(row.placement))
        self.assertTrue(any(result[0]=='OK' for result in results))

    def test_create_transport_sees_committed_intent_and_held_credit_on_another_connection(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL independent connection required')
        original=self.provider.side_effect
        def observed(document,variables):
            if document==orders.CREATE.replace('value:"COD"','value:"FUZCAKE_WALLET"'):
                result=[]
                def read():
                    close_old_connections()
                    try:result.append((OrderPlacement.objects.get().state,Payment.objects.get().status,Wallet.objects.get(pk=self.buyer_wallet.pk).held_balance))
                    finally:connections.close_all()
                thread=threading.Thread(target=read);thread.start();thread.join(10)
                self.assertEqual(result,[('SUBMITTING','RESERVED',Decimal('100'))])
            return original(document,variables)
        self.provider.side_effect=observed;self.buy()

    def test_real_migration_preserves_legacy_balance_and_blocks_unsafe_reverse(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL migration required')
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes();before=[('commerce','0025_fuzcake_delivery')]
        try:
            executor.migrate(before);state=MigrationExecutor(connection).loader.project_state(before).apps
            legacy=state.get_model('commerce','OrderPlacement').objects.create(user_id=self.user.pk,client_reference=uuid.uuid4(),digest='0'*64,checkout_id='legacy-checkout',checkout_token=uuid.uuid4(),channel_slug='channel',state='REJECTED',expected_total=10,currency='VND',terms_snapshot={})
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(OrderPlacement.objects.get(pk=legacy.pk).payment_method,'COD');self.assertEqual(self.balances(),(1000,0,200))
            self.assertFalse(Payment.objects.exists());self.buy()
            with self.assertRaisesRegex(RuntimeError,'do not discard wallet obligations'):MigrationExecutor(connection).migrate(before)
            self.assertEqual(self.balances(),(1000,100,200));self.assertEqual(Payment.objects.count(),1)
        finally:MigrationExecutor(connection).migrate(latest)


class WalletPaymentPolicyTests(SimpleTestCase):
    def test_flags_terms_bounds_and_dependencies(self):
        for key,value in [('RELEASE_DAYS','0'),('RELEASE_DAYS','31'),('MAX_AMOUNT_VND','0'),('PAGE_SIZE','101'),('BATCH_SIZE','0'),('TERMS_VERSION','cod-v1'),('ENABLED','yes')]:
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_WALLET_PAYMENTS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
        with patch.dict(os.environ,{'POLICY_WALLET_PAYMENTS_ENABLED':'true','POLICY_SELLER_ORDERS_ENABLED':'false'}):
            with self.assertRaises(ImproperlyConfigured):load_policy()
