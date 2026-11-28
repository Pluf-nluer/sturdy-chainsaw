# SPDX-License-Identifier: AGPL-3.0-only
"""Historical whole-order ownership proof and race boundaries for actual seller cancellations."""
import copy
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TransactionTestCase
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import ErrorCode
from apps.commerce import cancellations as c, cancellation_execution as e, demo_shipping, seller_orders
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, OrderCancellationExecution as Execution, OrderCancellationRequest as Request
from .test_cancellation_execution import CancellationExecutionFixture


class SellerCancellationExecutionTests(CancellationExecutionFixture,TransactionTestCase):
    def setUp(self):
        super().setUp()
        c.review(self.req(self.admin),self.row['id'],uuid.uuid4(),self.row['revision'],'REJECTED','Closing the independent buyer inquiry.')
        policy=copy.deepcopy(settings.POLICY);policy['order_cancellations']['seller_execution_enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.permission=Permission.objects.get(codename='execute_seller_order_cancellations')
        self.admin.user_permissions.add(self.permission)
        row,_=c.open_request(self.req(self.seller),self.id,uuid.uuid4(),parse_datetime(self.value['updatedAt']),'OUT_OF_STOCK',kind='SELLER',store_id=self.store.pk)
        from apps.commerce.order_governance import decide_cancellation
        agreed,_=decide_cancellation(self.req(),row['id'],uuid.uuid4(),row['revision'],True)
        row['revision']=agreed['revision']
        self.row,_=c.review(self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'AWAITING_NATIVE_CANCELLATION','Approved the seller whole-order cancellation.')
        self.values.update(id=self.row['id'],expected_revision=self.row['revision'],message='Cancel the unpaid COD order for this store.')

    def no_attempt(self):
        self.assertEqual(self.cancel_count,0);self.assertFalse(Execution.objects.exists())

    def test_single_store_cancellation_is_native_and_requester_private(self):
        row,changed=self.run_execution()
        self.assertTrue(changed);self.assertEqual(row['status'],'COMPLETED');self.assertTrue(row['native_write_performed'])
        self.assertEqual(row['requester_kind'],'SELLER');self.assertEqual(row['store_id'],self.store.pk)
        self.assertEqual(self.cancel_count,1);self.assertEqual(self.value['status'],'CANCELED')
        owner=c.listing(self.req(self.seller))['items'][0]
        self.assertEqual(owner['execution_state'],'CONFIRMED');self.assertNotIn('Private staff reason',str(owner))
        self.error(ErrorCode.NOT_FOUND,c.history,self.req(),row['id'])
        self.assertEqual(c.listing(self.req())['items'][0]['requester_kind'],'CUSTOMER')

    def test_lost_response_is_read_only_reconciled_by_seller(self):
        self.mode='after';row,_=self.run_execution();self.assertEqual(row['execution_state'],'UNKNOWN')
        row,changed=c.observe(self.req(self.seller),row['id'])
        self.assertTrue(changed);self.assertEqual(row['status'],'COMPLETED');self.assertFalse(row['native_write_performed'])
        self.assertFalse(self.run_execution()[1]);self.assertEqual(self.cancel_count,1)

    def test_new_permission_and_separate_opt_in_are_required_even_on_replay(self):
        self.admin.user_permissions.remove(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution);self.no_attempt()
        self.admin.user_permissions.add(self.permission)
        policy=copy.deepcopy(settings.POLICY);policy['order_cancellations']['seller_execution_enabled']=False
        with self.settings(POLICY=policy):self.error(ErrorCode.FEATURE_DISABLED,self.run_execution)
        self.no_attempt()
        self.run_execution();before=len(self.calls)
        self.admin.user_permissions.remove(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution);self.assertEqual(len(self.calls),before)

    def test_native_extra_unmapped_line_cannot_be_canceled(self):
        line=copy.deepcopy(self.value['lines'][0]);line['variant']={'id':'foreign-v','product':{'id':'foreign-p'}}
        self.value['lines'].append(line)
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_other_historical_store_blocks_even_when_native_contains_only_own_lines(self):
        order=OrderPlacement.objects.get(pk=self.id)
        order.seller_snapshot.append({**order.seller_snapshot[0],'store_id':self.store.pk+100})
        order.save(update_fields=['seller_snapshot'])
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_extra_entitlement_is_not_ignored_even_if_historical_lines_are_own(self):
        second=User.objects.create_user('extra_entitled_seller','extra@example.test',None,display_name='Other Seller',role='SELLER')
        store=Store.objects.create(owner=second,name='Second store',slug='second-store')
        OrderSellerEntitlement.objects.create(placement_id=self.id,store=store,seller=second,quantity=1)
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_mixed_seller_manifest_and_native_coverage_fail_closed(self):
        second=User.objects.create_user('other_store_owner','other-store@example.test',None,display_name='Other Seller',role='SELLER')
        store=Store.objects.create(owner=second,name='Other store',slug='other-store')
        order=OrderPlacement.objects.get(pk=self.id)
        order.seller_snapshot.append(dict(store_id=store.pk,seller_id=second.pk,product_id='p2',variant_id='v2',quantity=1))
        order.save(update_fields=['seller_snapshot'])
        line=copy.deepcopy(self.value['lines'][0]);line['quantity']=1;line['variant']={'id':'v2','product':{'id':'p2'}}
        self.value['lines'].append(line)
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_equal_total_with_replaced_variant_is_not_ownership_proof(self):
        self.value['lines'][0]['variant']['id']='replacement'
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_deleted_variant_is_not_ownership_proof(self):
        self.value['lines'][0]['variant']=None
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_missing_historical_snapshot_and_quantity_mismatch_fail_closed(self):
        order=OrderPlacement.objects.get(pk=self.id);saved=copy.deepcopy(order.seller_snapshot)
        for invalid in ([],None,[{**saved[0],'quantity':1}],[{**saved[0],'product_id':None}]):
            with self.subTest(snapshot=invalid):
                OrderPlacement.objects.filter(pk=self.id).update(seller_snapshot=invalid if invalid is not None else {})
                self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_current_catalog_owner_is_not_historical_authority(self):
        # Catalog removal must not lose the checkout/native provenance already frozen for the sale.
        ManagedProduct.objects.filter(store=self.store).delete()
        row,_=self.run_execution();self.assertEqual(row['status'],'COMPLETED');self.assertEqual(self.cancel_count,1)

    def test_changed_store_owner_seller_status_and_suspension_block_execution(self):
        original=self.store.owner_id
        Store.objects.filter(pk=self.store.pk).update(owner=self.other)
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution)
        Store.objects.filter(pk=self.store.pk).update(owner_id=original,is_suspended=True)
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution)
        Store.objects.filter(pk=self.store.pk).update(is_suspended=False)
        User.objects.filter(pk=self.seller.pk).update(is_active=False)
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution)
        User.objects.filter(pk=self.seller.pk).update(is_active=True,role='CUSTOMER')
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution);self.no_attempt()

    def test_store_pause_does_not_cancel_existing_obligations(self):
        Store.objects.filter(pk=self.store.pk).update(is_active=False)
        self.assertEqual(self.run_execution()[0]['status'],'COMPLETED')

    def test_owner_change_during_native_read_is_rechecked_before_intent(self):
        self.after_preflight=lambda:Store.objects.filter(pk=self.store.pk).update(owner=self.other)
        self.error(ErrorCode.CANCELLATION_STATE,self.run_execution);self.no_attempt()

    def test_mapping_change_between_preflight_proof_and_commit_is_rechecked(self):
        original=e.seller_scope
        def changing(row,order,native,lock=False):
            result=original(row,order,native,lock)
            if not lock:OrderPlacement.objects.filter(pk=self.id).update(seller_snapshot=[])
            return result
        with patch.object(e,'seller_scope',side_effect=changing):
            self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution)
        self.no_attempt()

    def test_reviewer_cannot_execute_own_seller_request(self):
        Request.objects.filter(pk=self.row['id']).update(requester=self.admin)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution);self.no_attempt()

    def test_permission_loss_during_native_preflight_never_sends_cancel(self):
        self.after_preflight=lambda:self.admin.user_permissions.remove(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.run_execution);self.no_attempt()

    def test_native_quantity_change_during_read_cannot_invalidate_proof_silently(self):
        self.value['lines'][0]['quantity']+=1
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.run_execution);self.no_attempt()

    def test_unknown_seller_execution_holds_legacy_whole_order_shipments(self):
        self.mode='before';row,_=self.run_execution();self.assertEqual(row['execution_state'],'UNKNOWN')
        self.assertTrue(seller_orders.cancellation_hold(self.id,None))
        self.error(ErrorCode.SELLER_ORDER_HOLD,demo_shipping.create,self.req(self.admin),self.id,uuid.uuid4(),'Operator')
        self.error(ErrorCode.CANCELLATION_STATE,c.review,self.req(self.admin),row['id'],uuid.uuid4(),row['revision'],'REJECTED','Cannot release an unresolved native attempt.')
