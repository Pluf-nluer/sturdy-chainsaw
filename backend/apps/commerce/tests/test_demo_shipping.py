# SPDX-License-Identifier: AGPL-3.0-only
"""Simulation permissions, bounded timelines, state transitions and native isolation."""
import copy
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import ErrorCode
from apps.commerce import demo_shipping as demo
from apps.commerce.models import DemoShipment, DemoShipmentEvent, OrderPlacement, OrderReceiptConfirmation
from .test_orders import OrderFixture


class DemoShippingTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp();self.order_id=self.place()['id']
        p=copy.deepcopy(settings.POLICY);p['demo_shipping']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.admin=User.objects.create_user('demo_operator','operator@example.test',None,role='ADMIN',is_staff=True,display_name='Operator')
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['view_demo_shipments','manage_demo_shipments']))
        self.admin_req=SimpleNamespace(user=self.admin)

    def create(self,**changes):
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),carrier='Demo Carrier',tracking_number='DEMO-TRACK-1');values.update(changes)
        return demo.create(self.admin_req,**values)

    def update(self,shipment,status,**changes):
        values=dict(id=shipment['id'],client_reference=uuid.uuid4(),expected_revision=shipment['revision'],status=status,location='Demo Hub',message='Simulated progress')
        values.update(changes);return demo.update(self.admin_req,**values)

    def test_simulated_full_journey_and_owner_visibility(self):
        row,changed=self.create();self.assertTrue(changed)
        for state in ('PICKED_UP','IN_TRANSIT','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):
            row,changed=self.update(row,state);self.assertTrue(changed)
        view=demo.listing(self.req(),self.order_id)[0]
        self.assertEqual(view['status'],'DELIVERED');self.assertEqual(len(view['events']),6)
        self.assertTrue(view['is_demo']);self.assertEqual(view['source'],'ADMIN_DEMO')
        self.assertTrue(all(e['actor_id'] is None for e in view['events']))
        self.assertTrue(all(e['actor_id']==self.admin.pk for e in row['events']))
        native=OrderPlacement.objects.get(pk=self.order_id)
        self.assertEqual(native.snapshot['status'],'UNCONFIRMED');self.assertFalse(native.snapshot['is_paid'])
        self.assertFalse(OrderReceiptConfirmation.objects.exists());self.assertEqual(self.create_count,1)

    def test_admin_permissions_require_role_and_recheck_revocation(self):
        self.error(ErrorCode.AUTH_FORBIDDEN,demo.admin_orders,self.req())
        self.other.role='ADMIN';self.other.is_staff=True;self.other.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,demo.admin_orders,self.req(self.other))
        self.admin.user_permissions.clear()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create)
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename='manage_demo_shipments'))
        self.admin.role='CUSTOMER';self.admin.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create)

    def test_private_order_scope_and_native_capabilities(self):
        self.create()
        self.error(ErrorCode.NOT_FOUND,demo.listing,self.req(self.other),self.order_id)
        value=str(demo.listing(self.req(),self.order_id))
        self.assertNotIn(self.checkout_id,value);self.assertNotIn(self.native_orders[self.checkout_id]['id'],value)
        summary=str(demo.admin_orders(self.admin_req))
        self.assertNotIn('buyer@example.test',summary);self.assertNotIn(self.checkout_id,summary)

    def test_gate_and_inactive_identity(self):
        from django.conf import settings
        p=copy.deepcopy(settings.POLICY);p['demo_shipping']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.create)
        self.admin.is_active=False;self.admin.save()
        self.error(ErrorCode.AUTH_REQUIRED,self.create)
        self.error(ErrorCode.AUTH_REQUIRED,demo.listing,self.req(AnonymousUser()),self.order_id)

    def test_creation_retry_conflict_and_atomic_initial_event(self):
        ref=uuid.uuid4();first,_=self.create(client_reference=ref)
        same,changed=self.create(client_reference=ref);self.assertFalse(changed);self.assertEqual(first,same)
        self.error(ErrorCode.CONFLICT,self.create,client_reference=ref,carrier='Different')
        self.assertEqual(DemoShipment.objects.count(),1);self.assertEqual(DemoShipmentEvent.objects.count(),1)
        with patch.object(DemoShipmentEvent.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertEqual(DemoShipment.objects.count(),1)

    def test_update_retry_stale_revision_and_terminal_state(self):
        row,_=self.create();ref=uuid.uuid4()
        updated,_=self.update(row,'PICKED_UP',client_reference=ref)
        same,changed=self.update(row,'PICKED_UP',client_reference=ref)
        self.assertFalse(changed);self.assertEqual(updated,same)
        self.error(ErrorCode.CONFLICT,self.update,row,'PICKED_UP')
        self.error(ErrorCode.CONFLICT,self.update,row,'PICKED_UP',client_reference=ref,message='Changed')
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.update,updated,'DELIVERED')
        for state in ('EXCEPTION','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):updated,_=self.update(updated,state)
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.update,updated,'IN_TRANSIT')

    def test_timeline_chronology_and_optional_null_validation(self):
        row,_=self.create();old=timezone.now()-timedelta(days=1);future=timezone.now()+timedelta(days=1)
        for date in (old,future,timezone.now().replace(tzinfo=None)):
            self.error(ErrorCode.VALIDATION_INVALID,self.update,row,'PICKED_UP',occurred_at=date)
        for values in (dict(message=None),dict(location='x'*201),dict(message='bad\nmessage')):
            self.error(ErrorCode.VALIDATION_INVALID,self.update,row,'PICKED_UP',**values)
        self.error(ErrorCode.VALIDATION_INVALID,self.create,carrier=' ')
        self.error(ErrorCode.VALIDATION_INVALID,self.create,tracking_number=None)
        self.error(ErrorCode.VALIDATION_INVALID,self.create,client_reference='bad')

    def test_bounds_and_rollback_preserve_revision(self):
        from django.conf import settings
        row,_=self.create();p=copy.deepcopy(settings.POLICY);p['demo_shipping'].update(max_shipments=1,max_events=1)
        with self.settings(POLICY=p):
            self.error(ErrorCode.DEMO_SHIPMENT_LIMIT,self.create)
            self.error(ErrorCode.DEMO_SHIPMENT_LIMIT,self.update,row,'PICKED_UP')
        with patch.object(DemoShipmentEvent.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.update(row,'PICKED_UP')
        current=DemoShipment.objects.get();self.assertEqual(current.revision,1);self.assertEqual(current.status,'CREATED')

    def test_canceled_order_does_not_accept_new_simulation_progress(self):
        row,_=self.create();order=OrderPlacement.objects.get(pk=self.order_id);order.snapshot['status']='CANCELED';order.save()
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.create)
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.update,row,'PICKED_UP')

    def test_graphql_admin_owner_and_csrf(self):
        self.client.force_login(self.admin)
        mutation='mutation($o:ID!,$r:UUID!){adminCreateDemoShipment(orderId:$o,clientReference:$r,carrier:"Demo Carrier"){ok changed shipment{id revision source isDemo events{actorId}} errors{code}}}'
        response=self.client.post('/graphql/',json.dumps({'query':mutation,'variables':{'o':self.order_id,'r':str(uuid.uuid4())}}),content_type='application/json').json()
        self.assertNotIn('errors',response);self.assertTrue(response['data']['adminCreateDemoShipment']['ok'])
        self.client.force_login(self.user)
        query='{myDemoShipments(orderId:"%s"){isDemo events{actorId}}}'%self.order_id
        result=self.client.post('/graphql/',json.dumps({'query':query}),content_type='application/json').json()
        self.assertIsNone(result['data']['myDemoShipments'][0]['events'][0]['actorId'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.admin)
        self.assertEqual(csrf.post('/graphql/',{'query':mutation},content_type='application/json').status_code,403)
