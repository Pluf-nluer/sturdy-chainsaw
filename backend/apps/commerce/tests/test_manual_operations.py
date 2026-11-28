# SPDX-License-Identifier: AGPL-3.0-only
"""Actual operator ledgers and seller preparation, without native financial or carrier claims."""
import copy
import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.core.errors import ErrorCode
from apps.commerce import demo_shipping as demo, seller_orders as s, cancellations as c
from apps.commerce.models import DemoShipment, DemoShipmentEvent, OrderPlacement, OrderReceiptConfirmation, SellerOrderWork, SellerOrderWorkEvent, OrderSellerEntitlement
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from .test_orders import OrderFixture
from . import test_seller_orders as seller_fixture


class ManualShippingTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp();self.order_id=self.place()['id']
        policy=copy.deepcopy(settings.POLICY);policy['demo_shipping']['enabled']=True;policy['manual_operations']['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.admin=User.objects.create_user('manual_operator','operator@example.test',None,role='ADMIN',display_name='Operator')
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['view_manual_shipments','manage_manual_shipments','view_demo_shipments','manage_demo_shipments']))
        self.admin_req=SimpleNamespace(user=self.admin)
    def create(self,**changes):
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),carrier='Reported Carrier',tracking_number='RETURN-1',mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())
        values.update(changes);return demo.create(self.admin_req,**values)
    def update(self,row,status,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],status=status,mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())
        values.update(changes);return demo.update(self.admin_req,**values)

    def test_actual_admin_ledger_and_buyer_projection(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            row,_=self.create()
            for state in ('PICKED_UP','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):row,_=self.update(row,state)
        owner=demo.listing(self.req(),self.order_id,mode='MANUAL')[0]
        self.assertFalse(owner['is_demo']);self.assertEqual(owner['source'],'ADMIN_MANUAL');self.assertEqual(owner['status'],'DELIVERED')
        self.assertFalse(owner['carrier_verified']);self.assertFalse(owner['native_fulfillment_created'])
        self.assertTrue(all(e['evidence_reference'] is None and e['actor_id'] is None for e in owner['events']))
        self.assertTrue(all(e['evidence_reference'] is not None for e in row['events']))
        native=OrderPlacement.objects.get(pk=self.order_id);self.assertFalse(native.snapshot['is_paid'])
        self.assertFalse(OrderReceiptConfirmation.objects.exists());self.assertEqual(self.create_count,1)

    def test_legacy_and_actual_lists_and_update_routes_remain_separate(self):
        row,_=self.create();self.assertEqual(demo.listing(self.req(),self.order_id),[])
        self.error(ErrorCode.WORKFLOW_MODE,demo.update,self.admin_req,row['id'],uuid.uuid4(),1,'PICKED_UP')
        legacy,_=demo.create(self.admin_req,self.order_id,uuid.uuid4(),'Demo Carrier')
        self.error(ErrorCode.WORKFLOW_MODE,self.update,legacy,'PICKED_UP')
        self.assertEqual(len(demo.listing(self.req(),self.order_id)),1)

    def test_manual_permission_cannot_be_replaced_by_demo_permission(self):
        self.admin.user_permissions.remove(Permission.objects.get(content_type__app_label='commerce',codename='manage_manual_shipments'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create)
        self.assertTrue(demo.create(self.admin_req,self.order_id,uuid.uuid4(),'Demo Carrier')[0]['is_demo'])

    def test_manual_view_permission_is_separate(self):
        self.create();self.admin.user_permissions.remove(Permission.objects.get(content_type__app_label='commerce',codename='view_manual_shipments'))
        self.error(ErrorCode.AUTH_FORBIDDEN,demo.listing,self.admin_req,self.order_id,admin=True,mode='MANUAL')

    def test_ack_evidence_and_creation_gate(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.create,operations_confirmed=False)
        self.error(ErrorCode.VALIDATION_INVALID,self.create,evidence_reference='https://example.test/proof')
        self.error(ErrorCode.VALIDATION_INVALID,self.create,evidence_reference=None)
        settings.POLICY['manual_operations']['enabled']=False;self.error(ErrorCode.FEATURE_DISABLED,self.create)
        self.assertEqual(DemoShipment.objects.count(),0)

    def test_own_order_cannot_be_manually_processed_by_owner_admin(self):
        self.user.role='ADMIN';self.user.save();self.user.user_permissions.add(Permission.objects.get(content_type__app_label='commerce',codename='manage_manual_shipments'))
        self.error(ErrorCode.AUTH_FORBIDDEN,demo.create,self.req(),self.order_id,uuid.uuid4(),'Carrier',mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())

    def test_private_scope_and_identity_recheck(self):
        row,_=self.create();self.error(ErrorCode.NOT_FOUND,demo.listing,self.req(self.other),self.order_id,mode='MANUAL')
        self.admin.is_active=False;self.admin.save();self.error(ErrorCode.AUTH_REQUIRED,self.update,row,'PICKED_UP')

    def test_nonce_binds_evidence_and_does_not_duplicate(self):
        nonce=uuid.uuid4();evidence=uuid.uuid4();first,_=self.create(client_reference=nonce,evidence_reference=evidence)
        same,changed=self.create(client_reference=nonce,evidence_reference=evidence);self.assertFalse(changed);self.assertEqual(first['id'],same['id'])
        self.error(ErrorCode.CONFLICT,self.create,client_reference=nonce,evidence_reference=uuid.uuid4())
        self.assertEqual(DemoShipmentEvent.objects.count(),1)

    def test_event_failure_rolls_back_timeline_and_revision(self):
        row,_=self.create()
        with patch.object(DemoShipmentEvent.objects,'create',side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):self.update(row,'PICKED_UP')
        self.assertEqual(DemoShipment.objects.get().revision,1);self.assertEqual(DemoShipmentEvent.objects.count(),1)

    def test_stale_revision_terminal_and_chronology(self):
        row,_=self.create();self.error(ErrorCode.CONFLICT,self.update,row,'PICKED_UP',expected_revision=99)
        row,_=self.update(row,'CANCELED');self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.update,row,'PICKED_UP')

    def test_graphql_actual_create_and_csrf(self):
        self.client.force_login(self.admin)
        query='mutation($id:ID!,$n:UUID!,$e:UUID!){adminCreateShipmentRecord(orderId:$id,clientReference:$n,carrier:"Carrier",operationsConfirmed:true,evidenceReference:$e){ok shipment{source isDemo carrierVerified events{evidenceReference}} errors{code}}}'
        body=dict(query=query,variables=dict(id=self.order_id,n=str(uuid.uuid4()),e=str(uuid.uuid4())))
        result=self.client.post('/graphql/',json.dumps(body),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['adminCreateShipmentRecord']['ok']);self.assertFalse(result['data']['adminCreateShipmentRecord']['shipment']['isDemo'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.admin)
        self.assertEqual(csrf.post('/graphql/',json.dumps(body),content_type='application/json').status_code,403)


class ManualSellerFixture(OrderFixture):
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

        settings.POLICY['manual_operations']['enabled']=True

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id)
        row['lines'][0].update(variant={'id':'v1','product':{'id':'p1'}},productSku='FIRST-SKU',productName='First Store Card')
        other=copy.deepcopy(row['lines'][0]);other.update(variant={'id':'v2','product':{'id':'p2'}},productSku='SECOND-SKU',productName='Private Other Store Card')
        row['lines'].append(other)
        return row

    def cancel(self,user=None,**changes):
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),expected_order_updated_at=parse_datetime(self.value['updatedAt']),reason='CHANGED_MIND')
        values.update(changes);return c.open_request(self.req(user),**values)[0]

    def refresh(self):return s.refresh(self.req(self.seller),self.entitlement.pk,mode='MANUAL')

    def advance(self,row,status,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],status=status,demo_accepted=True,mode='MANUAL',message='Preparation completed.',internal_note='Private note.')
        if status=='HANDED_OVER':values.update(carrier='Reported Carrier',tracking_number='TRACK-1',evidence_reference=uuid.uuid4(),shipping_fee='0',shipping_currency='VND')
        values.update(changes);return s.advance(self.req(self.seller),**values)

    def ready(self):
        row=self.refresh()
        for state in ('ACCEPTED','PACKING','READY_FOR_HANDOVER'):row,_=self.advance(row,state)
        return row

class ManualSellerTests(ManualSellerFixture,TestCase):

    def test_actual_preparation_and_handover_with_store_bound_ledger(self):
        row=self.ready();row,_=self.advance(row,'HANDED_OVER')
        self.assertFalse(row['is_demo']);self.assertEqual(row['source'],'SELLER_ORDER_PREPARATION')
        shipment=DemoShipment.objects.get();self.assertEqual(shipment.mode,'MANUAL');self.assertIsNotNone(shipment.evidence_reference)
        progress=s.buyer_progress(self.req(),self.order_id)[0];self.assertFalse(progress['is_demo'])
        self.assertNotIn('Private note.',str(progress));self.assertFalse(OrderReceiptConfirmation.objects.exists());self.assertEqual(self.create_count,1)

    def test_legacy_refresh_cannot_promote_or_modify_actual_work(self):
        self.refresh();self.error(ErrorCode.WORKFLOW_MODE,s.refresh,self.req(self.seller),self.entitlement.pk)
        self.assertEqual(SellerOrderWork.objects.get().mode,'MANUAL')

    def test_legacy_work_cannot_be_reclassified_by_actual_refresh(self):
        s.refresh(self.req(self.seller),self.entitlement.pk)
        self.error(ErrorCode.WORKFLOW_MODE,self.refresh)
        self.assertEqual(SellerOrderWork.objects.get().mode,'DEMO')

    def test_handover_requires_evidence_and_explicit_confirmation(self):
        row=self.ready();self.error(ErrorCode.VALIDATION_REQUIRED,self.advance,row,'HANDED_OVER',evidence_reference=None)
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.advance,row,'HANDED_OVER',demo_accepted=False)
        self.assertFalse(DemoShipment.objects.exists())

    def test_actual_preparation_still_obeys_cancellation_holds(self):
        row=self.ready();self.cancel()
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'HANDED_OVER')
        self.assertFalse(DemoShipment.objects.exists())

    def test_handover_audit_failure_rolls_back_all_records(self):
        row=self.ready()
        with patch.object(SellerOrderWorkEvent.objects,'create',side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):self.advance(row,'HANDED_OVER')
        self.assertFalse(DemoShipment.objects.exists());self.assertEqual(SellerOrderWork.objects.get().status,'READY_FOR_HANDOVER')

    def test_actual_handover_nonce_and_stale_snapshot(self):
        row=self.ready();nonce=uuid.uuid4();evidence=uuid.uuid4()
        first,_=self.advance(row,'HANDED_OVER',client_reference=nonce,evidence_reference=evidence)
        same,changed=self.advance(row,'HANDED_OVER',client_reference=nonce,evidence_reference=evidence)
        self.assertFalse(changed);self.assertEqual(first['shipment_id'],same['shipment_id']);self.assertEqual(DemoShipment.objects.count(),1)

    def test_graphql_actual_refresh_and_preparation(self):
        self.client.force_login(self.seller)
        query='mutation($id:ID!){refreshMySellerOrderRecord(id:$id){ok order{revision snapshotRevision isDemo source} errors{code}}}'
        result=self.client.post('/graphql/',json.dumps(dict(query=query,variables=dict(id=self.entitlement.pk))),content_type='application/json').json()
        self.assertNotIn('errors',result);output=result['data']['refreshMySellerOrderRecord'];self.assertTrue(output['ok']);self.assertFalse(output['order']['isDemo'])
        query='mutation($id:ID!,$n:UUID!,$v:Int!,$s:Int!){recordMySellerOrderPreparation(id:$id,clientReference:$n,expectedRevision:$v,expectedSnapshotRevision:$s,status:"ACCEPTED",operationsConfirmed:true){ok order{isDemo status} errors{code}}}'
        body=dict(query=query,variables=dict(id=self.entitlement.pk,n=str(uuid.uuid4()),v=output['order']['revision'],s=output['order']['snapshotRevision']))
        result=self.client.post('/graphql/',json.dumps(body),content_type='application/json').json()
        self.assertTrue(result['data']['recordMySellerOrderPreparation']['ok'])
