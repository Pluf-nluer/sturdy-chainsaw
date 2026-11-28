# SPDX-License-Identifier: AGPL-3.0-only
"""Store-slice privacy, native freshness, inquiry holds and atomic demo handover."""
import copy
import json
import os
import uuid
import re
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.commerce import seller_orders as s, cancellations as c, demo_shipping as shipping, orders
from apps.commerce.models import OrderSellerEntitlement, OrderPlacement, SellerOrderWork, SellerOrderWorkEvent, DemoShipment, DemoShipmentEvent
from .test_orders import OrderFixture


class SellerOrderTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('work_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        self.second_seller=User.objects.create_user('work_second','second@example.test',None,display_name='Second Seller',role='SELLER')
        self.admin=User.objects.create_user('work_admin','admin@example.test',None,display_name='Admin',role='ADMIN')
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['manage_demo_shipments','manage_order_cancellations']))
        self.store=Store.objects.create(owner=self.seller,name='First Store',slug='work-first')
        self.second_store=Store.objects.create(owner=self.second_seller,name='Second Store',slug='work-second')
        for store,product,variant,sku in ((self.store,'p1','v1','FIRST-SKU'),(self.second_store,'p2','v2','SECOND-SKU')):
            ManagedProduct.objects.create(store=store,saleor_id=product,variant_id=variant,name='Card',slug='work-'+product,sku=sku,price=100,
                product_type_id='type',desired_published=True,sync_status='READY',created_by=store.owner,updated_by=store.owner)
        line=copy.deepcopy(self.row['lines'][0]);line['variant'].update(id='v2',sku='SECOND-SKU');line['variant']['product'].update(id='p2',name='Second Store Card',slug='second-card')
        self.row['lines'].append(line)
        self.order_id=self.place()['id'];self.value=self.native_orders[self.checkout_id]
        self.entitlement=OrderSellerEntitlement.objects.get(store=self.store)
        self.second_entitlement=OrderSellerEntitlement.objects.get(store=self.second_store)
        p=copy.deepcopy(settings.POLICY);p['demo_shipping']['enabled']=True
        self.enterContext(self.settings(POLICY=p))

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id)
        row['lines'][0].update(variant={'id':'v1','product':{'id':'p1'}},productSku='FIRST-SKU',productName='First Store Card')
        other=copy.deepcopy(row['lines'][0]);other.update(variant={'id':'v2','product':{'id':'p2'}},productSku='SECOND-SKU',productName='Private Other Store Card')
        row['lines'].append(other)
        return row

    def refresh(self):return s.refresh(self.req(self.seller),self.entitlement.pk)

    def advance(self,row,status,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],
            status=status,demo_accepted=True,message='Demo preparation update.',internal_note='Private seller packing note.')
        if status=='HANDED_OVER':values.update(carrier='Demo Carrier',tracking_number='DEMO-HANDOVER')
        values.update(changes)
        return s.advance(self.req(self.seller),**values)

    def ready(self):
        row=self.refresh()
        for status in ('ACCEPTED','PACKING','READY_FOR_HANDOVER'):row,_=self.advance(row,status)
        return row

    def cancel(self,user=None,**changes):
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),expected_order_updated_at=parse_datetime(self.value['updatedAt']),reason='CHANGED_MIND')
        values.update(changes);return c.open_request(self.req(user),**values)[0]



    def manual_ready_with_agreed_carrier(self):
        p=copy.deepcopy(settings.POLICY);p['manual_operations']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        order=OrderPlacement.objects.get(pk=self.order_id)
        order.terms_snapshot['seller_delivery']=[dict(store_id=self.store.pk,name='Viettel recipient paid',
            carrier_code='VIETTEL_POST',carrier={'name':'Viettel Post'},fee_payer='RECIPIENT',
            instructions='Seller arranges delivery',fee_notice='Recipient pays carrier separately')]
        order.save(update_fields=['terms_snapshot'])
        row=s.refresh(self.req(self.seller),self.entitlement.pk,mode='MANUAL')
        for status in ('ACCEPTED','PACKING','READY_FOR_HANDOVER'):
            row,_=s.advance(self.req(self.seller),id=row['id'],client_reference=uuid.uuid4(),
                expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],
                status=status,demo_accepted=True,mode='MANUAL')
        return row

    def test_actual_handover_accepts_human_reference_and_reuses_agreed_carrier(self):
        row=self.manual_ready_with_agreed_carrier()
        self.assertEqual(row['selected_carrier_code'],'VIETTEL_POST')
        self.assertEqual(row['selected_carrier_name'],'Viettel Post')
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],
            expected_snapshot_revision=row['snapshot_revision'],status='HANDED_OVER',demo_accepted=True,
            mode='MANUAL',tracking_number='425636',handover_reference='3456')
        result,changed=s.advance(self.req(self.seller),**values)
        self.assertTrue(changed);self.assertEqual(result['status'],'HANDED_OVER')
        shipment=DemoShipment.objects.get()
        self.assertEqual(shipment.carrier,'VIETTEL_POST');self.assertEqual(shipment.tracking_number,'425636')
        self.assertEqual(shipment.handover_reference,'3456');self.assertIsNone(shipment.evidence_reference)
        self.assertEqual(shipping.project(shipment,admin=True)['handover_reference'],'3456')
        self.assertIsNone(shipping.project(shipment,admin=False)['handover_reference'])
        again,repeated=s.advance(self.req(self.seller),**values)
        self.assertFalse(repeated);self.assertEqual(again['shipment_id'],result['shipment_id'])
        self.assertEqual(DemoShipment.objects.count(),1)
        self.error(ErrorCode.CONFLICT,s.advance,self.req(self.seller),**{**values,'handover_reference':'other receipt'})
        progress=s.buyer_progress(self.req(),self.order_id)[0]
        self.assertEqual(progress['carrier'],'VIETTEL_POST');self.assertIn('viettelpost.com.vn',progress['tracking_url'])



    def test_matching_legacy_carrier_name_and_uuid_remain_idempotent(self):
        row=self.manual_ready_with_agreed_carrier()
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],
            expected_snapshot_revision=row['snapshot_revision'],status='HANDED_OVER',demo_accepted=True,
            mode='MANUAL',carrier='Viettel Post',tracking_number='425636',evidence_reference=uuid.uuid4())
        result,changed=s.advance(self.req(self.seller),**values)
        self.assertTrue(changed)
        self.assertEqual(DemoShipment.objects.get().carrier,'Viettel Post')
        repeat,changed=s.advance(self.req(self.seller),**values)
        self.assertFalse(changed);self.assertEqual(repeat['shipment_id'],result['shipment_id'])
        self.assertEqual(DemoShipment.objects.count(),1)

    def test_generated_handover_mutation_accepts_user_codes_and_returns_money(self):
        row=self.manual_ready_with_agreed_carrier()
        source=(Path(__file__).resolve().parents[4]/'frontend-builtin/src/api/operations/recordMySellerOrderPreparation.js').read_text()
        document=re.search(r'GraphQL \*/ `([\s\S]*?)`',source).group(1)
        self.client.force_login(self.seller)
        response=self.client.post('/graphql/',{'query':document,'variables':dict(id=str(row['id']),
            clientReference=str(uuid.uuid4()),expectedRevision=row['revision'],
            expectedSnapshotRevision=row['snapshot_revision'],status='HANDED_OVER',operationsConfirmed=True,
            trackingNumber='425636',handoverReference='3456')},content_type='application/json')
        self.assertEqual(response.status_code,200,response.content)
        body=response.json();self.assertNotIn('errors',body)
        result=body['data']['recordMySellerOrderPreparation'];self.assertTrue(result['ok'],result)
        self.assertEqual(result['order']['selectedCarrierCode'],'VIETTEL_POST')
        self.assertEqual(result['order']['trackingNumber'],'425636')
        self.assertEqual(result['order']['handoverReference'],'3456')
        self.assertEqual(result['order']['lines'][0]['totalPrice']['gross']['currency'],'VND')
        self.assertIsNotNone(result['order']['lines'][0]['totalPrice']['gross']['amount'])

    def test_customer_agreed_carrier_cannot_be_overridden_or_handover_saved_without_reference(self):
        row=self.manual_ready_with_agreed_carrier()
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],
            expected_snapshot_revision=row['snapshot_revision'],status='HANDED_OVER',demo_accepted=True,
            mode='MANUAL',tracking_number='425636',handover_reference='3456')
        self.error(ErrorCode.VALIDATION_INVALID,s.advance,self.req(self.seller),**{**values,'carrier':'GHN'})
        self.error(ErrorCode.VALIDATION_REQUIRED,s.advance,self.req(self.seller),**{**values,'handover_reference':''})
        self.assertFalse(DemoShipment.objects.exists())
        self.assertEqual(s.detail(self.req(self.seller),row['id'])['status'],'READY_FOR_HANDOVER')

    def test_refresh_requests_real_variant_proof_instead_of_the_core_order_projection(self):
        # The provider fixture now omits fields not selected by core READ/CREATE.
        from apps.commerce import order_client
        core=order_client.query(orders.READ,{'id':self.value['id']})['order']
        self.assertNotIn('variant',core['lines'][0])
        row=self.refresh()
        self.assertEqual(row['lines'][0]['sku'],'FIRST-SKU')
        self.assertTrue(row['can_advance'])
        self.assertEqual(self.calls[-1][0],orders.PROOF_READ)

    def test_inbox_counts_and_search_use_only_the_sellers_owned_slice(self):
        before=len(self.calls)
        summary=s.summary(self.req(self.seller))
        self.assertEqual(summary,dict(total=1,new=1,preparing=0,ready=0,handed_over=0,review_required=0))
        self.assertEqual(len(self.calls),before)
        own=s.listing(self.req(self.seller),search='FIRST-SKU')['items']
        self.assertEqual(len(own),1)
        self.assertEqual(own[0]['item_count'],2)
        self.assertEqual(own[0]['lines'][0]['sku'],'FIRST-SKU')
        self.assertEqual(s.listing(self.req(self.seller),search='SECOND-SKU')['items'],[])
        self.assertEqual(s.listing(self.req(self.seller),search='Private Other')['items'],[])
        self.error(ErrorCode.VALIDATION_INVALID,s.listing,self.req(self.seller),search='x'*121)
        row=self.refresh();self.advance(row,'ACCEPTED')
        self.assertEqual(s.summary(self.req(self.seller))['new'],0)
        self.assertEqual(s.summary(self.req(self.seller))['preparing'],1)
        self.assertEqual(len(s.listing(self.req(self.seller),status='PREPARING')['items']),1)
        self.assertEqual(s.summary(self.req(self.second_seller))['new'],1)
        self.error(ErrorCode.AUTH_FORBIDDEN,s.summary,self.req())

    def test_recipient_carrier_handover_can_leave_unbilled_fee_unknown(self):
        p=copy.deepcopy(settings.POLICY);p['manual_operations']['enabled']=True
        with self.settings(POLICY=p):
            order=OrderPlacement.objects.get(pk=self.order_id)
            order.terms_snapshot['seller_delivery']=[{'store_id':self.store.pk,'fee_payer':'RECIPIENT'}]
            order.save(update_fields=['terms_snapshot'])
            row=s.refresh(self.req(self.seller),self.entitlement.pk,mode='MANUAL')
            for status in ('ACCEPTED','PACKING','READY_FOR_HANDOVER','HANDED_OVER'):
                args=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],status=status,demo_accepted=True,mode='MANUAL')
                if status=='HANDED_OVER':args.update(carrier='GHN',tracking_number='E2E-TRACK-REF',evidence_reference=uuid.uuid4())
                row,_=s.advance(self.req(self.seller),**args)
            self.assertIsNone(row['shipping_fee']);self.assertTrue(row['carrier_fee_external'])
            progress=s.buyer_progress(self.req(),self.order_id)[0]
            self.assertIn('ghn.vn',progress['tracking_url']);self.assertIsNone(progress['shipping_fee'])

    def test_read_only_list_does_not_create_work_or_native_reads(self):
        before=len(self.calls);row=s.listing(self.req(self.seller))['items'][0]
        self.assertEqual(row['status'],'NEW');self.assertEqual(row['revision'],0);self.assertEqual(len(row['lines']),1);self.assertEqual(row['lines'][0]['sku'],'FIRST-SKU')
        self.assertFalse(row['has_snapshot']);self.assertIn('REFRESH_REQUIRED',row['hold_reasons'])
        self.assertFalse(SellerOrderWork.objects.exists());self.assertEqual(len(self.calls),before)

    def test_explicit_refresh_projects_only_owned_slice_without_native_capabilities_or_buyer_pii(self):
        row=self.refresh();self.assertTrue(row['has_snapshot']);self.assertTrue(row['can_advance'])
        self.assertEqual(len(row['lines']),1);self.assertEqual(row['lines'][0]['sku'],'FIRST-SKU')
        for secret in ('SECOND-SKU','Private Other Store Card',self.user.email,self.checkout_id,self.value['id'],'shipping_address','p1','v1'):
            self.assertNotIn(secret,str(row))
        self.assertEqual(s.refresh(self.req(self.second_seller),self.second_entitlement.pk)['lines'][0]['sku'],'SECOND-SKU')

    def test_foreign_store_buyer_and_admin_cannot_use_seller_scope(self):
        before=len(self.calls)
        self.error(ErrorCode.NOT_FOUND,s.refresh,self.req(self.second_seller),self.entitlement.pk)
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(),self.entitlement.pk)
        self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.admin),self.entitlement.pk)
        self.assertEqual(len(self.calls),before)

    def test_admin_with_a_store_can_read_only_its_own_seller_orders(self):
        self.seller.role='ADMIN';self.seller.save(update_fields=['role'])
        rows=s.listing(self.req(self.seller))['items']
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['lines'][0]['sku'],'FIRST-SKU')
        self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.seller),self.second_entitlement.pk)

    def test_full_demo_preparation_creates_one_store_bound_parcel_and_safe_buyer_progress(self):
        row=self.ready();row,changed=self.advance(row,'HANDED_OVER')
        self.assertTrue(changed);self.assertEqual(row['status'],'HANDED_OVER');self.assertTrue(row['is_demo']);self.assertFalse(row['native_write_performed'])
        shipment=DemoShipment.objects.get();self.assertEqual(shipment.entitlement,self.entitlement);self.assertEqual(shipment.status,'PICKED_UP')
        view=shipping.listing(self.req(),self.order_id)[0]
        self.assertEqual(view['source'],'SELLER_DEMO');self.assertEqual(view['store_id'],self.store.pk)
        progress=s.buyer_progress(self.req(),self.order_id)[0]
        self.assertEqual(progress['status'],'HANDED_OVER');self.assertNotIn('Private seller packing note.',str(progress));self.assertNotIn('internal_note',str(progress))
        self.assertEqual(len(s.history(self.req(self.seller),self.entitlement.pk)),4)
        self.error(ErrorCode.NOT_FOUND,s.buyer_progress,self.req(self.other),self.order_id)
        self.assertEqual(OrderPlacement.objects.get(pk=self.order_id).snapshot['status'],'UNCONFIRMED')
        self.assertEqual([q for q,v in self.calls if q.startswith('mutation')],[orders.CREATE])

    def test_native_change_conflicts_and_keeps_latest_visible_snapshot(self):
        row=self.refresh();self.value['updatedAt']=timezone.now().isoformat()
        self.value['lines'][0]['productName']='Updated First Store Card'
        self.error(ErrorCode.CONFLICT,self.advance,row,'ACCEPTED')
        latest=s.detail(self.req(self.seller),self.entitlement.pk)
        self.assertEqual(latest['snapshot_revision'],2);self.assertEqual(latest['status'],'NEW')
        self.assertEqual(latest['lines'][0]['product_name'],'Updated First Store Card')
        self.assertTrue(self.advance(latest,'ACCEPTED')[1])

    def test_changed_quantities_deleted_variant_and_legacy_mapping_fail_closed(self):
        row=self.refresh();baseline=copy.deepcopy(self.value)
        self.value['lines'][0]['quantity']=1
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.refresh)
        self.value.clear();self.value.update(copy.deepcopy(baseline));self.value['lines'][0]['variant']=None
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.refresh)
        self.value.clear();self.value.update(baseline)
        order=OrderPlacement.objects.get();order.seller_snapshot=[];order.save()
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.refresh)
        self.assertEqual(SellerOrderWork.objects.get().snapshot_revision,row['snapshot_revision'])

    def test_state_machine_uuid_retry_and_no_duplicate_handover(self):
        row=self.refresh();self.error(ErrorCode.SELLER_ORDER_STATE,self.advance,row,'PACKING')
        ref=uuid.uuid4();accepted,_=self.advance(row,'ACCEPTED',client_reference=ref);before=len(self.calls)
        same,changed=self.advance(row,'ACCEPTED',client_reference=ref)
        self.assertFalse(changed);self.assertEqual(same['revision'],accepted['revision']);self.assertEqual(len(self.calls),before)
        self.error(ErrorCode.CONFLICT,self.advance,row,'PACKING',client_reference=ref)
        for status in ('PACKING','READY_FOR_HANDOVER'):accepted,_=self.advance(accepted,status)
        ref=uuid.uuid4();done,_=self.advance(accepted,'HANDED_OVER',client_reference=ref)
        same,changed=self.advance(accepted,'HANDED_OVER',client_reference=ref)
        self.assertFalse(changed);self.assertEqual(same['shipment_id'],done['shipment_id']);self.assertEqual(DemoShipment.objects.count(),1)
        self.error(ErrorCode.SELLER_ORDER_STATE,self.advance,done,'ACCEPTED')

    def test_buyer_cancellation_blocks_all_store_preparation_until_withdrawn(self):
        row=self.refresh();inquiry=self.cancel()
        self.assertIn('CANCELLATION_REVIEW_REQUIRED',s.detail(self.req(self.seller),self.entitlement.pk)['hold_reasons'])
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'ACCEPTED')
        second=s.refresh(self.req(self.second_seller),self.second_entitlement.pk)
        self.assertIn('CANCELLATION_REVIEW_REQUIRED',second['hold_reasons'])
        c.withdraw(self.req(),inquiry['id'],uuid.uuid4(),inquiry['revision'])
        self.assertTrue(self.advance(row,'ACCEPTED')[1])

    def test_seller_cancellation_blocks_only_its_own_store(self):
        row=self.refresh();self.cancel(self.second_seller,kind='SELLER',store_id=self.second_store.pk,reason='OUT_OF_STOCK')
        self.assertNotIn('CANCELLATION_REVIEW_REQUIRED',s.detail(self.req(self.seller),self.entitlement.pk)['hold_reasons'])
        second=s.refresh(self.req(self.second_seller),self.second_entitlement.pk)
        self.assertIn('CANCELLATION_REVIEW_REQUIRED',second['hold_reasons']);self.assertTrue(self.advance(row,'ACCEPTED')[1])

    def test_inquiry_arriving_during_fresh_read_is_checked_again_at_commit(self):
        row=self.refresh();original=s.refresh
        def race(*args):
            result=original(*args);self.cancel();return result
        with patch.object(s,'refresh',side_effect=race):self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'ACCEPTED')
        self.assertFalse(SellerOrderWorkEvent.objects.exists())

    def test_other_refresh_between_native_read_and_commit_is_rejected(self):
        row=self.refresh();original=s.refresh
        def race(*args):
            result=original(*args);self.value['updatedAt']=timezone.now().isoformat();original(*args);return result
        with patch.object(s,'refresh',side_effect=race):self.error(ErrorCode.CONFLICT,self.advance,row,'ACCEPTED')
        self.assertEqual(SellerOrderWork.objects.get().status,'NEW')

    def test_native_terminal_state_and_store_suspension_hold_but_pause_allows_existing_work(self):
        row=self.refresh();self.store.is_active=False;self.store.save()
        row,_=self.advance(row,'ACCEPTED')
        self.store.is_suspended=True;self.store.save()
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'PACKING')
        self.store.is_suspended=False;self.store.save();self.value['status']='CANCELED';self.value['updatedAt']=timezone.now().isoformat()
        self.error(ErrorCode.CONFLICT,self.advance,row,'PACKING')
        latest=s.detail(self.req(self.seller),self.entitlement.pk)
        self.assertIn('NATIVE_STATE_REQUIRES_REVIEW',latest['hold_reasons'])
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,latest,'PACKING')

    def test_handover_requires_shipping_gate_and_quota(self):
        row=self.ready();p=copy.deepcopy(settings.POLICY);p['demo_shipping']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.advance,row,'HANDED_OVER')
        p['demo_shipping'].update(enabled=True,max_shipments=1)
        shipping.create(self.req(self.admin),self.order_id,uuid.uuid4(),'Demo Carrier')
        with self.settings(POLICY=p):self.error(ErrorCode.DEMO_SHIPMENT_LIMIT,self.advance,row,'HANDED_OVER')
        self.assertIsNone(SellerOrderWork.objects.get().shipment_id)

    def test_handover_event_failure_rolls_back_parcel_and_work(self):
        row=self.ready()
        with patch.object(SellerOrderWorkEvent.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.advance(row,'HANDED_OVER')
        self.assertFalse(DemoShipment.objects.exists());self.assertFalse(DemoShipmentEvent.objects.exists())
        work=SellerOrderWork.objects.get();self.assertEqual(work.status,'READY_FOR_HANDOVER');self.assertIsNone(work.shipment_id)
        self.assertTrue(self.advance(row,'HANDED_OVER')[1])

    def test_linked_demo_parcel_progress_honors_cancellation_hold(self):
        row=self.ready();done,_=self.advance(row,'HANDED_OVER');inquiry=self.cancel()
        self.error(ErrorCode.SELLER_ORDER_HOLD,shipping.update,self.req(self.admin),done['shipment_id'],uuid.uuid4(),1,'IN_TRANSIT')
        c.withdraw(self.req(),inquiry['id'],uuid.uuid4(),inquiry['revision'])
        result,_=shipping.update(self.req(self.admin),done['shipment_id'],uuid.uuid4(),1,'IN_TRANSIT')
        self.assertEqual(result['status'],'IN_TRANSIT')

    def test_demo_ack_input_gate_and_inactive_role_recheck(self):
        row=self.refresh();self.error(ErrorCode.SELLER_ORDER_DEMO_ACK_REQUIRED,self.advance,row,'ACCEPTED',demo_accepted=False)
        self.error(ErrorCode.VALIDATION_INVALID,self.advance,row,'ACCEPTED',carrier='Unexpected')
        self.error(ErrorCode.VALIDATION_INVALID,self.advance,row,'ACCEPTED',message=None)
        self.error(ErrorCode.AUTH_REQUIRED,s.detail,self.req(AnonymousUser()),self.entitlement.pk)
        self.seller.is_active=False;self.seller.save();self.error(ErrorCode.AUTH_REQUIRED,self.refresh)

    def test_permission_change_during_native_read_prevents_persistence(self):
        original=self.native
        def revoke(document,variables):
            result=original(document,variables)
            if document in (orders.READ,orders.PROOF_READ):self.seller.role='CUSTOMER';self.seller.save()
            return result
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_FORBIDDEN,self.refresh)
        self.assertFalse(SellerOrderWork.objects.exists())

    def test_failed_native_refresh_preserves_snapshot_and_prevents_transition(self):
        row=self.refresh();before=SellerOrderWork.objects.get().observed_at
        self.provider.side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)
        self.error(ErrorCode.UPSTREAM_NETWORK,self.advance,row,'ACCEPTED')
        work=SellerOrderWork.objects.get();self.assertEqual(work.observed_at,before);self.assertEqual(work.status,'NEW')
        self.assertFalse(SellerOrderWorkEvent.objects.exists())

    def test_regular_order_refresh_after_fresh_read_holds_transition(self):
        row=self.refresh();original=s.refresh
        def race(*args):
            result=original(*args)
            self.value['updatedAt']=timezone.now().isoformat()
            orders.refresh(self.req(),self.order_id)
            return result
        with patch.object(s,'refresh',side_effect=race):self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'ACCEPTED')
        self.assertEqual(SellerOrderWork.objects.get().status,'NEW')

    def test_policy_bounds_and_listing_filters(self):
        self.assertEqual(len(s.listing(self.req(self.seller),status='NEW')['items']),1)
        row=self.refresh();self.advance(row,'ACCEPTED')
        self.assertEqual(s.listing(self.req(self.seller),status='NEW')['items'],[])
        self.assertEqual(len(s.listing(self.req(self.seller),status='ACCEPTED')['items']),1)
        with patch.dict(os.environ,{'POLICY_SELLER_ORDERS_MAX_LINES':'101'}),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_seller_and_buyer_progress_with_csrf(self):
        self.client.force_login(self.seller)
        query='mutation($id:ID!){refreshMySellerOrder(id:$id){ok order{id revision snapshotRevision lines{sku quantity} isDemo} errors{code}}}'
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':{'id':self.entitlement.pk}}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['refreshMySellerOrder']['ok'])
        query='mutation($id:ID!,$ref:UUID!){advanceMySellerOrder(id:$id,clientReference:$ref,expectedRevision:1,expectedSnapshotRevision:1,status:"ACCEPTED",demoAccepted:true,internalNote:"Private"){ok order{status} errors{code}}}'
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':{'id':self.entitlement.pk,'ref':str(uuid.uuid4())}}),content_type='application/json').json()
        self.assertTrue(result['data']['advanceMySellerOrder']['ok'])
        self.client.force_login(self.user)
        query='{myOrderSellerProgress(orderId:"%s"){status isDemo events{message}}}'%self.order_id
        result=self.client.post('/graphql/',json.dumps({'query':query}),content_type='application/json').json()
        self.assertNotIn('Private',str(result));self.assertEqual(result['data']['myOrderSellerProgress'][0]['status'],'ACCEPTED')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.seller)
        self.assertEqual(csrf.post('/graphql/',{'query':query},content_type='application/json').status_code,403)
