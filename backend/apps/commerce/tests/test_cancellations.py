# SPDX-License-Identifier: AGPL-3.0-only
"""Private cancellation inquiries, role/store boundaries and native-read-only completion."""
import copy
import io
import json
import os
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.commerce import cancellations as c, orders
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, OrderCancellationRequest as Request, OrderCancellationEvent as Event
from .test_orders import OrderFixture


class CancellationTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('cancel_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        self.admin=User.objects.create_user('cancel_admin','admin@example.test',None,display_name='Admin',role='ADMIN')
        self.admin.user_permissions.add(Permission.objects.get(content_type__app_label='commerce',codename='manage_order_cancellations'))
        self.store=Store.objects.create(owner=self.seller,name='Cancellation Store',slug='cancel-store')
        ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Card',slug='cancel-card',sku='CANCEL-1',price=100,
            product_type_id='type',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        self.id=self.place()['id'];self.value=self.native_orders[self.checkout_id]

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id);row['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}}
        return row

    def open(self,user=None,**changes):
        values=dict(order_id=self.id,client_reference=uuid.uuid4(),expected_order_updated_at=parse_datetime(self.value['updatedAt']),reason='CHANGED_MIND',message='Please review my request.')
        values.update(changes);return c.open_request(self.req(user),**values)

    def review(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],status='IN_REVIEW',message='Reviewing the cancellation inquiry.',internal_note='Private operator note.')
        values.update(changes);return c.review(self.req(self.admin),**values)

    def withdraw(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision']);values.update(changes)
        return c.withdraw(self.req(),**values)

    def change_native(self,status,**changes):
        self.value.update(status=status,updatedAt=timezone.now().isoformat(),**changes)

    def test_buyer_request_review_and_native_observation_are_distinct(self):
        row,changed=self.open();self.assertTrue(changed);self.assertEqual(row['status'],'OPEN')
        row,_=self.review(row);row,_=self.review(row,status='AWAITING_NATIVE_CANCELLATION')
        self.assertEqual(row['status'],'AWAITING_NATIVE_CANCELLATION');self.assertFalse(row['native_write_performed'])
        self.assertEqual(self.value['status'],'UNCONFIRMED')
        observed,changed=c.observe(self.req(),row['id']);self.assertFalse(changed)
        self.assertEqual(observed['status'],'AWAITING_NATIVE_CANCELLATION')
        self.change_native('CANCELED')
        completed,changed=c.observe(self.req(),row['id']);self.assertTrue(changed);self.assertEqual(completed['status'],'COMPLETED')
        self.assertEqual(completed['native_status'],'CANCELED');self.assertIsNotNone(completed['closed_at'])
        self.assertEqual(c.history(self.req(),row['id'])['items'][0]['source'],'SALEOR_READ')
        self.assertEqual(OrderPlacement.objects.get(pk=self.id).snapshot['status'],'CANCELED')
        self.assertEqual([q for q,v in self.calls if q.startswith('mutation')],[orders.CREATE])
        self.assertFalse(c.observe(self.req(),row['id'])[1])

    def test_admin_awaiting_action_is_stored_in_full(self):
        row,_=self.open()
        row,_=self.review(row,status='AWAITING_NATIVE_CANCELLATION')
        event=Event.objects.get(request_id=row['id'],revision=row['revision'])
        action='ADMIN_AWAITING_NATIVE_CANCELLATION'
        self.assertGreater(len(action),32)
        self.assertGreaterEqual(Event._meta.get_field('reason').max_length,len(action))
        event.refresh_from_db()
        self.assertEqual(event.reason,action)
        self.assertEqual(self.value['status'],'UNCONFIRMED')

    def test_admin_cannot_claim_completion_without_native_evidence(self):
        row,_=self.open()
        self.error(ErrorCode.VALIDATION_INVALID,self.review,row,status='COMPLETED')
        self.assertEqual(Request.objects.get().status,'OPEN')

    def test_seller_mapping_minimal_discovery_and_private_refresh(self):
        view=c.seller_orders(self.req(self.seller))['items'][0]
        self.assertEqual(view['order_id'],self.id);self.assertTrue(view['can_request'])
        self.change_native('UNFULFILLED')
        latest=c.refresh_seller_order(self.req(self.seller),self.id,self.store.pk)
        self.assertEqual(latest['order_updated_at'],parse_datetime(self.value['updatedAt']))
        for private in (self.user.email,self.checkout_id,self.value['id'],'shipping_address','total'):
            self.assertNotIn(private,str(latest))
        row,_=self.open(self.seller,kind='SELLER',store_id=self.store.pk,reason='OUT_OF_STOCK')
        self.assertEqual(row['requester_kind'],'SELLER');self.assertEqual(row['store_id'],self.store.pk)
        self.assertEqual(c.listing(self.req())['items'],[])
        self.error(ErrorCode.NOT_FOUND,c.history,self.req(),row['id'])

    def test_buyer_and_seller_inquiries_do_not_expose_each_other(self):
        buyer,_=self.open();seller,_=self.open(self.seller,kind='SELLER',store_id=self.store.pk,reason='UNAVAILABLE')
        self.assertEqual(len(c.listing(self.req(self.admin),staff=True)['items']),2)
        self.error(ErrorCode.NOT_FOUND,c.observe,self.req(self.seller),buyer['id'])
        self.error(ErrorCode.NOT_FOUND,c.observe,self.req(),seller['id'])
        self.assertEqual(len(c.listing(self.req())['items']),1)

    def test_foreign_order_and_store_scope_fail_before_network(self):
        before=len(self.calls)
        self.error(ErrorCode.NOT_FOUND,self.open,self.other)
        self.other.role='SELLER';self.other.save()
        self.error(ErrorCode.NOT_FOUND,self.open,self.other,kind='SELLER',store_id=self.store.pk,reason='OTHER',message='Wrong store')
        self.error(ErrorCode.NOT_FOUND,c.refresh_seller_order,self.req(self.other),self.id,self.store.pk)
        self.assertEqual(len(self.calls),before)
        OrderSellerEntitlement.objects.all().delete()
        self.error(ErrorCode.NOT_FOUND,self.open,self.seller,kind='SELLER',store_id=self.store.pk,reason='OUT_OF_STOCK')

    def test_staff_permission_and_self_review_guard(self):
        row,_=self.open()
        self.error(ErrorCode.AUTH_FORBIDDEN,c.listing,self.req(self.other),staff=True)
        self.admin.user_permissions.clear();self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row)
        self.user.role='ADMIN';self.user.save();self.user.user_permissions.add(Permission.objects.get(content_type__app_label='commerce',codename='manage_order_cancellations'))
        self.error(ErrorCode.AUTH_FORBIDDEN,c.review,self.req(),row['id'],uuid.uuid4(),row['revision'],'IN_REVIEW','Self review')

    def test_pending_fulfillment_paid_and_completed_orders_are_ineligible(self):
        baseline=copy.deepcopy(self.value)
        for status,changes in (('FULFILLED',{}),('PARTIALLY_FULFILLED',{}),('CANCELED',{}),('UNCONFIRMED',{'isPaid':True}),('UNCONFIRMED',{'chargeStatus':'PARTIAL'})):
            self.value.clear();self.value.update(copy.deepcopy(baseline));self.change_native(status,**changes)
            self.error(ErrorCode.CANCELLATION_STATE,self.open)
        self.assertFalse(Request.objects.exists())

    def test_native_change_during_open_requires_new_quote(self):
        old=parse_datetime(self.value['updatedAt']);self.change_native('UNFULFILLED')
        self.error(ErrorCode.CONFLICT,self.open,expected_order_updated_at=old)
        self.assertFalse(Request.objects.exists())
        c.refresh_seller_order(self.req(self.seller),self.id,self.store.pk)
        self.assertTrue(self.open()[1])

    def test_uuid_replay_never_creates_another_request_or_native_write(self):
        ref=uuid.uuid4();first,_=self.open(client_reference=ref);before=len(self.calls)
        same,changed=self.open(client_reference=ref);self.assertFalse(changed);self.assertEqual(same,first);self.assertEqual(len(self.calls),before)
        self.error(ErrorCode.CONFLICT,self.open,client_reference=ref,message='Changed payload')
        self.error(ErrorCode.CONFLICT,self.open)
        nonce=uuid.uuid4();reviewed,_=self.review(first,client_reference=nonce)
        same,changed=self.review(first,client_reference=nonce);self.assertFalse(changed);self.assertEqual(same['revision'],reviewed['revision'])

    def test_discretionary_notes_are_private_and_native_capabilities_are_absent(self):
        row,_=self.open();self.review(row)
        public=c.history(self.req(),row['id'])['items'][0]
        self.assertNotIn('internal_note',public);self.assertNotIn('actor_id',public)
        self.assertNotIn(self.checkout_id,str(c.listing(self.req())));self.assertNotIn(self.value['id'],str(c.listing(self.req())))
        staff=c.history(self.req(self.admin),row['id'],staff=True)['items'][0]
        self.assertEqual(staff['internal_note'],'Private operator note.')

    def test_withdrawal_stops_local_review_only_and_late_native_cancel_is_not_hidden(self):
        row,_=self.open();row,_=self.withdraw(row)
        self.assertEqual(row['status'],'WITHDRAWN');self.assertEqual(self.value['status'],'UNCONFIRMED')
        self.error(ErrorCode.CANCELLATION_STATE,self.review,row)
        self.change_native('CANCELED');latest,_=c.observe(self.req(),row['id'])
        self.assertEqual(latest['status'],'WITHDRAWN');self.assertEqual(latest['native_status'],'CANCELED')

    def test_withdrawal_after_awaiting_and_stale_admin_actions_are_rejected(self):
        row,_=self.open();old=row;row,_=self.review(row,status='AWAITING_NATIVE_CANCELLATION')
        self.error(ErrorCode.CONFLICT,self.review,old,status='REJECTED')
        self.error(ErrorCode.CANCELLATION_STATE,self.withdraw,row)
        self.change_native('CANCELED');c.observe(self.req(),row['id'])
        self.error(ErrorCode.CONFLICT,self.review,row,status='REJECTED')

    def test_known_payment_or_fulfillment_change_blocks_awaiting(self):
        row,_=self.open();self.change_native('FULFILLED')
        row,_=c.observe(self.req(),row['id'])
        self.assertIn('ORDER_NOT_PRE_FULFILLMENT',row['attention_reasons'])
        self.error(ErrorCode.CANCELLATION_STATE,self.review,row,status='AWAITING_NATIVE_CANCELLATION')
        rejected,_=self.review(row,status='REJECTED')
        self.assertEqual(rejected['status'],'REJECTED')

    def test_snapshot_binding_failure_and_network_error_preserve_previous_observation(self):
        row,_=self.open()
        self.provider.side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)
        self.error(ErrorCode.UPSTREAM_NETWORK,c.observe,self.req(),row['id'])
        self.assertEqual(Request.objects.get().observed_at,row['observed_at'])
        self.provider.side_effect=self.native;self.value['checkoutId']='foreign-checkout'
        self.error(ErrorCode.PROVIDER_UNAVAILABLE,c.observe,self.req(),row['id'])
        self.assertEqual(Request.objects.get().status,'OPEN')

    def test_inactive_account_and_feature_gates_rechecked_after_native_read(self):
        original=self.native
        def deactivate(document,variables):
            result=original(document,variables)
            if document in (orders.READ,orders.PROOF_READ):self.user.is_active=False;self.user.save()
            return result
        self.provider.side_effect=deactivate
        self.error(ErrorCode.AUTH_REQUIRED,self.open);self.assertFalse(Request.objects.exists())
        self.error(ErrorCode.AUTH_REQUIRED,c.listing,self.req(AnonymousUser()))
        self.user.is_active=True;self.user.save();self.provider.side_effect=self.native
        p=copy.deepcopy(settings.POLICY);p['order_cancellations']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.open)

    def test_quota_and_event_failure_leave_no_partial_workflow(self):
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.open()
        self.assertFalse(Request.objects.exists())
        row,_=self.open()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.review(row)
            with self.assertRaises(RuntimeError):self.withdraw(row)
        self.assertEqual(Request.objects.get().revision,1)
        p=copy.deepcopy(settings.POLICY);p['order_cancellations']['max_admin_updates']=1
        with self.settings(POLICY=p):
            row,_=self.review(row)
            self.error(ErrorCode.CANCELLATION_LIMIT,self.review,row,status='REJECTED')
            self.assertEqual(self.withdraw(row)[0]['status'],'WITHDRAWN')

    def test_closed_retention_cleanup_preserves_orders_and_active_requests(self):
        row,_=self.open();self.review(row,status='REJECTED')
        old=timezone.now()-timedelta(days=31);Request.objects.filter(pk=row['id']).update(closed_at=old)
        self.error(ErrorCode.NOT_FOUND,c.history,self.req(),row['id'])
        self.assertEqual(c.listing(self.req())['items'],[])
        newer,_=self.open();Request.objects.filter(pk=newer['id']).update(created_at=old)
        call_command('prune_order_cancellations',stdout=io.StringIO())
        self.assertEqual(list(Request.objects.values_list('pk',flat=True)),[newer['id']])
        self.assertEqual(OrderPlacement.objects.count(),1);self.assertEqual(OrderSellerEntitlement.objects.count(),1)

    def test_withdrawal_during_native_read_is_not_overwritten_by_observation(self):
        row,_=self.open();original=c.read_native
        def race(order):
            result=original(order)
            self.withdraw(row)
            return result
        self.change_native('CANCELED')
        with patch.object(c,'read_native',side_effect=race):latest,changed=c.observe(self.req(),row['id'])
        self.assertFalse(changed);self.assertEqual(latest['status'],'WITHDRAWN');self.assertEqual(latest['native_status'],'CANCELED')

    def test_stale_native_snapshot_cannot_roll_back_a_completed_inquiry(self):
        row,_=self.open();old=copy.deepcopy(self.value);self.change_native('CANCELED')
        c.observe(self.req(),row['id']);self.value.clear();self.value.update(old)
        self.error(ErrorCode.CONFLICT,c.observe,self.req(),row['id'])
        self.assertEqual(Request.objects.get().status,'COMPLETED')
        self.assertEqual(OrderPlacement.objects.get().snapshot['status'],'CANCELED')

    def test_completion_event_failure_rolls_back_local_order_cache_and_can_be_retried(self):
        row,_=self.open();self.change_native('CANCELED')
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):c.observe(self.req(),row['id'])
        self.assertEqual(Request.objects.get().status,'OPEN')
        self.assertEqual(OrderPlacement.objects.get().snapshot['status'],'UNCONFIRMED')
        self.assertEqual(c.observe(self.req(),row['id'])[0]['status'],'COMPLETED')

    def test_known_native_cancel_requires_reconciliation_instead_of_admin_rejection(self):
        row,_=self.open();self.change_native('CANCELED');orders.refresh(self.req(),self.id)
        self.error(ErrorCode.CANCELLATION_STATE,self.review,row,status='REJECTED')
        self.assertEqual(c.observe(self.req(),row['id'])[0]['status'],'COMPLETED')

    def test_expired_reference_and_policy_bounds(self):
        ref=uuid.uuid4();row,_=self.open(client_reference=ref);self.withdraw(row)
        Request.objects.filter(pk=row['id']).update(closed_at=timezone.now()-timedelta(days=31))
        self.error(ErrorCode.CANCELLATION_EXPIRED,self.open,client_reference=ref)
        with patch.dict(os.environ,{'POLICY_ORDER_CANCELLATIONS_MAX_OPEN_REQUESTS':'101'}),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_buyer_seller_admin_and_csrf(self):
        self.client.force_login(self.user)
        query='mutation($o:ID!,$r:UUID!,$t:DateTime!){requestMyOrderCancellation(orderId:$o,clientReference:$r,expectedOrderUpdatedAt:$t,reason:"CHANGED_MIND"){ok changed request{id status nativeWritePerformed} errors{code}}}'
        variables={'o':self.id,'r':str(uuid.uuid4()),'t':self.value['updatedAt']}
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['requestMyOrderCancellation']['ok'])
        self.client.force_login(self.seller)
        query='mutation($o:ID!,$s:ID!,$r:UUID!,$t:DateTime!){requestMySellerOrderCancellation(orderId:$o,storeId:$s,clientReference:$r,expectedOrderUpdatedAt:$t,reason:"OUT_OF_STOCK"){ok request{requesterKind} errors{code}}}'
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':{**variables,'s':self.store.pk,'r':str(uuid.uuid4())}}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['requestMySellerOrderCancellation']['ok'])
        self.client.force_login(self.admin)
        result=self.client.post('/graphql/',json.dumps({'query':'{adminOrderCancellations{items{id requesterId}}}'}),content_type='application/json').json()
        self.assertEqual(len(result['data']['adminOrderCancellations']['items']),2)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.seller)
        self.assertEqual(csrf.post('/graphql/',json.dumps({'query':query}),content_type='application/json').status_code,403)
