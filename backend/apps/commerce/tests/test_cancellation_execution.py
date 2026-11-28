# SPDX-License-Identifier: AGPL-3.0-only
"""Real transaction boundaries and pinned SDL contract for one native COD cancellation attempt."""
import copy
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import transaction, connection
from django.test import TransactionTestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from graphql import parse, validate
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.commerce import cancellations as c, cancellation_execution as e, orders, demo_shipping
from apps.commerce.models import OrderCancellationExecution as Execution, OrderCancellationRequest as Request, OrderPlacement, DemoShipment, DemoShipmentEvent
from .test_orders import OrderFixture, schema


class CancellationExecutionFixture(OrderFixture):
    def setUp(self):
        super().setUp()
        policy=copy.deepcopy(settings.POLICY);policy['order_cancellations']['execution_enabled']=True
        policy['demo_shipping']['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.admin=User.objects.create_user('cancel_operator','operator@example.test',None,display_name='Operator',role='ADMIN')
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['manage_order_cancellations','execute_order_cancellations','manage_demo_shipments']))
        self.seller=User.objects.create_user('cancel_store_owner','store@example.test',None,display_name='Seller',role='SELLER')
        self.store=Store.objects.create(owner=self.seller,name='COD Store',slug='cod-store')
        ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Card',slug='cancel-card',sku='CANCEL-1',price=100,
            product_type_id='type',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        self.id=self.place()['id'];self.value=self.native_orders[self.checkout_id]
        self.value.update(authorizeStatus='NONE',totalAuthorized={'amount':'0.00','currency':'VND'},transactions=[],payments=[],giftCards=[],fulfillments=[],metadata=[{'key':'cxtra.payment_method','value':'COD'}])
        self.cancel_count=0;self.preflight_count=0;self.mode='success';self.after_preflight=None
        row,_=c.open_request(self.req(),self.id,uuid.uuid4(),parse_datetime(self.value['updatedAt']),'CHANGED_MIND')
        from apps.commerce.order_governance import decide_cancellation
        agreed,_=decide_cancellation(self.req(self.seller),row['id'],uuid.uuid4(),row['revision'],True)
        row['revision']=agreed['revision']
        self.row,_=c.review(self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'AWAITING_NATIVE_CANCELLATION','Approved for explicit native cancellation.')
        self.values=dict(id=self.row['id'],client_reference=uuid.uuid4(),expected_revision=self.row['revision'],
            expected_order_updated_at=self.row['native_updated_at'],message='Cancel the whole unpaid COD order.',internal_note='Private staff reason.')

    def native_order(self,checkout_id):
        value=super().native_order(checkout_id);value['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}}
        return value

    def native(self,document,variables):
        if document not in (e.PREFLIGHT,e.CANCEL):return super().native(document,variables)
        self.assertEqual(validate(schema(),parse(document)),[])
        self.calls.append((document,copy.deepcopy(variables)))
        self.assertEqual(variables,{'id':self.value['id']})
        if document==e.PREFLIGHT:
            self.preflight_count+=1;value=copy.deepcopy(self.value)
            if self.after_preflight:self.after_preflight()
            return {'order':value}
        self.cancel_count+=1
        self.assertFalse(connection.in_atomic_block)
        self.assertEqual(Execution.objects.get().state,'SUBMITTING')
        self.assertEqual(Request.objects.get(pk=Execution.objects.get().request_id).revision,self.values['expected_revision']+1)
        if self.mode=='before':raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        if self.mode=='reject':return {'orderCancel':{'order':None,'errors':[{'code':'CANNOT_CANCEL_ORDER'}]}}
        self.value.update(status='CANCELED',updatedAt=timezone.now().isoformat())
        if self.mode=='after':raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        if self.mode=='malformed':return {'orderCancel':{'order':{'id':'foreign'},'errors':[]}}
        if self.mode=='mixed':return {'orderCancel':{'order':copy.deepcopy(self.value),'errors':[{'code':'CANNOT_CANCEL_ORDER'}]}}
        if self.mode=='racing_read':c.observe(self.req(),self.row['id'])
        return {'orderCancel':{'order':copy.deepcopy(self.value),'errors':[]}}

    def run_execution(self,**changes):
        values={**self.values,**changes}
        return e.execute(self.req(self.admin),**values)


class CancellationExecutionTests(CancellationExecutionFixture,TransactionTestCase):

    def test_durable_single_write_native_proof_and_private_audit(self):
        row,changed=self.run_execution()
        self.assertTrue(changed);self.assertEqual(row['status'],'COMPLETED');self.assertEqual(row['execution_state'],'CONFIRMED');self.assertTrue(row['native_write_performed'])
        self.assertEqual(self.cancel_count,1)
        self.assertEqual(OrderPlacement.objects.get(pk=self.id).snapshot['status'],'CANCELED')
        self.assertEqual(c.history(self.req(),row['id'])['items'][0]['source'],'SALEOR_WRITE')
        self.assertNotIn('Private staff reason',str(c.history(self.req(),row['id'])))
        self.assertNotIn(self.value['id'],str(c.listing(self.req())))

    def test_exact_replay_is_read_only_and_changed_replay_conflicts(self):
        first,_=self.run_execution();before=len(self.calls)
        again,changed=self.run_execution();self.assertFalse(changed);self.assertEqual(again['id'],first['id']);self.assertEqual(len(self.calls),before)
        self.error(ErrorCode.CONFLICT,self.run_execution,message='Different intent.')
        self.assertEqual(self.cancel_count,1)

    def test_new_reference_cannot_repeat_attempt(self):
        self.mode='before';row,_=self.run_execution()
        self.error(ErrorCode.CONFLICT,self.run_execution,client_reference=uuid.uuid4(),expected_revision=row['revision'])
        self.assertEqual(self.cancel_count,1)

    def test_timeout_before_write_remains_held_and_read_does_not_retry(self):
        self.mode='before';row,_=self.run_execution()
        self.assertEqual(row['execution_state'],'UNKNOWN');self.assertEqual(row['status'],'AWAITING_NATIVE_CANCELLATION')
        self.assertFalse(c.observe(self.req(),row['id'])[1]);self.assertEqual(self.cancel_count,1)
        self.error(ErrorCode.CANCELLATION_STATE,c.review,self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'REJECTED','Do not release an unresolved hold.')

    def test_timeout_after_commit_reconciles_without_claiming_write_response(self):
        self.mode='after';row,_=self.run_execution();self.assertEqual(row['execution_state'],'UNKNOWN')
        row,changed=c.observe(self.req(),row['id']);self.assertTrue(changed);self.assertEqual(row['status'],'COMPLETED')
        self.assertEqual(row['execution_state'],'CONFIRMED');self.assertFalse(row['native_write_performed']);self.assertEqual(self.cancel_count,1)

    def test_malformed_response_is_unknown_until_native_read(self):
        self.mode='malformed';row,_=self.run_execution();self.assertEqual(row['execution_state'],'UNKNOWN')
        self.assertEqual(c.observe(self.req(),row['id'])[0]['execution_state'],'CONFIRMED')

    def test_mixed_response_is_unknown(self):
        self.mode='mixed';self.assertEqual(self.run_execution()[0]['execution_state'],'UNKNOWN')

    def test_definite_native_validation_rejection_still_does_not_resend(self):
        self.mode='reject';row,_=self.run_execution();self.assertEqual(row['execution_state'],'REJECTED')
        self.assertEqual(row['status'],'AWAITING_NATIVE_CANCELLATION')
        self.assertFalse(self.run_execution()[1]);self.assertEqual(self.cancel_count,1)
        row,_=c.review(self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'REJECTED','Native validation rejected the action.')
        self.assertEqual(row['status'],'REJECTED')

    def test_separate_execution_permission_and_kill_switch_before_network(self):
        self.admin.user_permissions.remove(Permission.objects.get(codename='execute_order_cancellations'))
        before=len(self.calls);self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution);self.assertEqual(len(self.calls),before)
        self.admin.user_permissions.add(Permission.objects.get(codename='execute_order_cancellations'))
        policy=copy.deepcopy(settings.POLICY);policy['order_cancellations']['execution_enabled']=False
        with self.settings(POLICY=policy):self.error(ErrorCode.FEATURE_DISABLED,self.run_execution)
        self.assertFalse(Execution.objects.exists())

    def test_stale_revision_and_native_date_do_not_write(self):
        self.error(ErrorCode.CONFLICT,self.run_execution,expected_revision=999)
        self.error(ErrorCode.CONFLICT,self.run_execution,expected_order_updated_at=self.values['expected_order_updated_at']-timedelta(seconds=1))
        self.assertEqual(self.cancel_count,0);self.assertFalse(Execution.objects.exists())

    def test_all_financial_or_fulfillment_facts_fail_closed(self):
        original=copy.deepcopy(self.value)
        for key,value in dict(transactions=[{'id':'t'}],payments=[{'id':'p'}],giftCards=[{'id':'g'}],fulfillments=[{'id':'f'}],authorizeStatus='PARTIAL',totalAuthorized={'amount':'1','currency':'VND'},metadata=[]).items():
            with self.subTest(key=key):
                self.value.clear();self.value.update(copy.deepcopy(original));self.value[key]=value
                self.error(ErrorCode.CANCELLATION_STATE,self.run_execution)
        self.value.clear();self.value.update(original);del self.value['transactions']
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution)
        self.assertEqual(self.cancel_count,0);self.assertFalse(Execution.objects.exists())

    def test_recheck_local_revision_after_native_read(self):
        self.after_preflight=lambda:Request.objects.filter(pk=self.row['id']).update(revision=self.row['revision']+1)
        self.error(ErrorCode.CONFLICT,self.run_execution);self.assertEqual(self.cancel_count,0)

    def test_cannot_run_inside_rollbackable_outer_transaction(self):
        with transaction.atomic():
            with self.assertRaises(RuntimeError):self.run_execution()
        self.assertFalse(Execution.objects.exists());self.assertEqual(self.cancel_count,0)

    def test_read_confirmation_racing_response_keeps_single_completion(self):
        self.mode='racing_read';row,_=self.run_execution()
        self.assertEqual(row['status'],'COMPLETED');self.assertTrue(row['native_write_performed']);self.assertEqual(self.cancel_count,1)

    def test_legacy_whole_order_shipments_cannot_advance_during_hold(self):
        shipment=DemoShipment.objects.create(placement_id=self.id,created_by=self.admin,client_reference=uuid.uuid4(),digest='0'*64,carrier='Operator')
        DemoShipmentEvent.objects.create(shipment=shipment,actor=self.admin,client_reference=uuid.uuid4(),digest='0'*64,revision=1,status='CREATED',occurred_at=timezone.now())
        self.error(ErrorCode.SELLER_ORDER_HOLD,demo_shipping.update,self.req(self.admin),shipment.pk,uuid.uuid4(),1,'PICKED_UP')
        self.error(ErrorCode.SELLER_ORDER_HOLD,demo_shipping.create,self.req(self.admin),self.id,uuid.uuid4(),'Operator')

    def test_historical_pickup_blocks_even_if_shipment_later_canceled(self):
        shipment=DemoShipment.objects.create(placement_id=self.id,created_by=self.admin,client_reference=uuid.uuid4(),digest='0'*64,carrier='Operator',status='CANCELED')
        DemoShipmentEvent.objects.create(shipment=shipment,actor=self.admin,client_reference=uuid.uuid4(),digest='0'*64,revision=1,status='PICKED_UP',occurred_at=timezone.now())
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution);self.assertEqual(self.cancel_count,0)

    def test_seller_inquiry_requires_separate_execution_permission(self):
        row,_=c.open_request(self.req(self.seller),self.id,uuid.uuid4(),parse_datetime(self.value['updatedAt']),'OUT_OF_STOCK',kind='SELLER',store_id=self.store.pk)
        row,_=c.review(self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'AWAITING_NATIVE_CANCELLATION','Review the seller slice separately.')
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution,id=row['id'],expected_revision=row['revision'])
        self.assertEqual(self.cancel_count,0)

    def test_cleanup_preserves_latch_and_reference_without_private_inquiry(self):
        from django.core.management import call_command
        import io
        row,_=self.run_execution()
        Request.objects.filter(pk=row['id']).update(closed_at=timezone.now()-timedelta(days=366))
        call_command('prune_order_cancellations',stdout=io.StringIO())
        self.assertFalse(Request.objects.filter(pk=row['id']).exists())
        self.assertIsNone(Execution.objects.get().request_id)
        self.error(ErrorCode.CANCELLATION_EXPIRED,self.run_execution)
        self.assertEqual(self.cancel_count,1)

    def test_self_review_conflict_and_preflight_identity_never_send_write(self):
        Request.objects.filter(pk=self.row['id']).update(requester=self.admin)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution)
        Request.objects.filter(pk=self.row['id']).update(requester=self.user)
        self.value['checkoutId']='foreign-checkout'
        self.error(ErrorCode.PROVIDER_UNAVAILABLE,self.run_execution)
        self.assertEqual(self.cancel_count,0);self.assertFalse(Execution.objects.exists())

    def test_finalization_failure_preserves_committed_latch(self):
        with patch.object(e,'finalize',side_effect=RuntimeError('Local persistence unavailable')):
            self.error(ErrorCode.CANCELLATION_OUTCOME_UNKNOWN,self.run_execution)
        self.assertEqual(Execution.objects.get().state,'SUBMITTING');self.assertEqual(self.cancel_count,1)
        row,_=c.observe(self.req(),self.row['id']);self.assertEqual(row['execution_state'],'CONFIRMED')

    def test_nonce_already_used_for_review_is_conflict_before_network(self):
        ref=uuid.uuid4()
        # Existing inquiry events share the actor nonce namespace with execution.
        Request.objects.filter(pk=self.row['id']).update(status='IN_REVIEW')
        row,_=c.review(self.req(self.admin),self.row['id'],ref,self.row['revision'],'AWAITING_NATIVE_CANCELLATION','Approved again after review.')
        before=len(self.calls)
        self.error(ErrorCode.CONFLICT,self.run_execution,client_reference=ref,expected_revision=row['revision'])
        self.assertEqual(len(self.calls),before);self.assertEqual(self.cancel_count,0)
