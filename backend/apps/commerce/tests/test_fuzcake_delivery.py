# SPDX-License-Identifier: AGPL-3.0-only
"""Owned courier dispatch: privacy, retries, atomic handover and live row locks."""
import copy
import importlib
import json
import os
import threading
import uuid
from datetime import timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, Permission
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, connections, close_old_connections, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client
from django.utils import timezone

from apps.accounts.models import Address, User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.core import provenance
from apps.core.schema import schema
from apps.commerce import fuzcake_delivery as f, seller_orders, demo_shipping, orders
from apps.commerce.models import (FuzcakeDelivery, FuzcakeDeliveryEvent, OrderPlacement,
    SellerOrderWork, SellerOrderWorkEvent, DemoShipment, DemoShipmentEvent)
from .test_carrier_changes import CarrierFixture


class CourierFixture(CarrierFixture):
    def native_order(self,checkout_id):
        value=super().native_order(checkout_id)
        value['shippingAddress'].update(country={'code':'VN'},city='Orchard Bay',streetAddress1='17 Fuzzy Future Street')
        return value

    def setUp(self):
        super().setUp()
        policy=copy.deepcopy(settings.POLICY);policy['fuzcake_delivery']['enabled']=True
        self.enterContext(self.settings(FUZCAKE_ENABLED=True,POLICY=policy))
        self.second.carrier_code='SWEETLEMON_DELIVERY';self.second.save(update_fields=['carrier_code'])
        placement=OrderPlacement.objects.get(pk=self.order_id)
        # The native-order fixture remains identical; only the accepted local
        # carrier differs from the shared carrier-change fixture.
        for item in placement.terms_snapshot['seller_delivery']:
            item['carrier_code']=f.CARRIER
        placement.save(update_fields=['terms_snapshot'])
        self.ent.refresh_from_db()
        self.address=Address.objects.create(user=self.seller,recipient='Alex Fletcher',street_line1='24 Tophat Street',city='Orchard Bay',country='VN')
        self.operator=User.objects.create_user('courier_admin','casey.morgan@fuzcake.set',None,display_name='Casey Morgan',role='ADMIN')
        self.operator.user_permissions.add(Permission.objects.get(codename='manage_fuzcake_delivery'))
        self.ready()

    def pickup_values(self,**changes):
        work=SellerOrderWork.objects.get(entitlement=self.ent)
        values=dict(entitlement_id=self.ent.pk,pickup_address_id=self.address.pk,
            expected_address_updated_at=self.address.updated_at,expected_revision=work.revision,
            expected_snapshot_revision=work.snapshot_revision,client_reference=uuid.uuid4())
        values.update(changes);return values

    def pickup(self,**changes):return f.request_pickup(self.req(self.seller),**self.pickup_values(**changes))

    def observe(self,row,status='PICKED_UP',**changes):
        values=dict(id=row['id'],expected_revision=row['revision'],status=status,
            client_reference=uuid.uuid4(),operations_confirmed=True)
        values.update(changes);return f.update(self.req(self.operator),**values)


class FuzcakeDeliveryTests(CourierFixture,TestCase):
    def test_request_quotes_and_freezes_contacts_without_handover_or_native_write(self):
        before=len(self.calls);row,recorded=self.pickup()
        self.assertTrue(recorded);self.assertEqual(row['status'],'REQUESTED')
        self.assertEqual(row['tracking_number'],f"FZC-{row['id']:012d}")
        self.assertEqual(row['fee']['amount'],'21000');self.assertFalse(row['fee_finalized'])
        self.assertEqual(SellerOrderWork.objects.get().status,'READY_FOR_HANDOVER')
        self.assertFalse(DemoShipment.objects.exists());self.assertEqual(self.create_count,1)
        self.assertTrue(all(query==orders.PROOF_READ for query,_ in self.calls[before:]))
        Address.objects.filter(pk=self.address.pk).update(street_line1='81 Fuzzy Future Street')
        self.assertEqual(f.detail(self.req(self.seller),row['id'],'seller')['pickup_address']['street_line1'],'24 Tophat Street')
        self.assertEqual(f.detail(self.req(self.operator),row['id'],'operator')['tariff']['quantity'],2)
        self.error(ErrorCode.CONFLICT,self.pickup)

    def test_dispatch_full_timeline_fee_and_work_sync_without_receipt_or_payment(self):
        row,_=self.pickup();row,_=self.observe(row,fee=23000)
        self.assertTrue(row['fee_finalized']);self.assertFalse(row['carrier_verified'])
        self.assertFalse(row['native_fulfillment_created'])
        work=SellerOrderWork.objects.get();self.assertEqual(work.status,'HANDED_OVER')
        self.assertEqual(work.shipping_fee,23000);self.assertEqual(work.shipment_id,row['shipment_id'])
        self.assertEqual(DemoShipmentEvent.objects.get().revision,1)
        for state in ('IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):
            row,_=self.observe(row,state,location='Fuzzy Future depot')
        self.assertEqual(DemoShipment.objects.get().status,'DELIVERED')
        self.assertEqual([e['status'] for e in row['events']],['REQUESTED','PICKED_UP','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'])
        self.assertEqual(self.create_count,1)
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.observe,row,'IN_TRANSIT')
        row,_=self.observe(row,'IN_TRANSIT',correction=True,fee=25000)
        self.assertEqual(row['events'][-1]['kind'],'CORRECTION')
        self.assertEqual(SellerOrderWork.objects.get().shipping_fee,25000)
        self.error(ErrorCode.CONFLICT,self.observe,row,'OUT_FOR_DELIVERY',fee=24000)
        self.error(ErrorCode.DEMO_SHIPMENT_STATE,self.observe,row,'REQUESTED',correction=True)

    def test_scopes_permissions_and_contact_contract(self):
        row,_=self.pickup()
        self.error(ErrorCode.AUTH_REQUIRED,f.detail,self.req(AnonymousUser()),row['id'])
        self.error(ErrorCode.NOT_FOUND,f.detail,self.req(self.other),row['id'])
        self.error(ErrorCode.AUTH_FORBIDDEN,f.detail,self.req(self.seller),row['id'],'operator')
        buyer=f.detail(self.req(),row['id']);seller=f.detail(self.req(self.seller),row['id'],'seller')
        for key in ('pickup_address','destination','tariff'):self.assertNotIn(key,buyer)
        self.assertNotIn('destination',seller)
        text=json.dumps(buyer,default=str)
        for private in ('buyer_id','seller_id','phone_number','street_line1'):self.assertNotIn(private,text)
        self.operator.user_permissions.clear()
        self.operator.user_permissions.add(Permission.objects.get(codename='view_fuzcake_delivery'))
        self.assertEqual(f.summary(self.req(self.operator))['requested'],1)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.observe,row)
        self.operator.role='CUSTOMER';self.operator.is_superuser=True;self.operator.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,f.detail,self.req(self.operator),row['id'],'operator')

    def test_retry_normalization_conflict_and_stale_revision(self):
        values=self.pickup_values();row,_=f.request_pickup(self.req(self.seller),**values)
        with patch('apps.commerce.cancellations.read_native') as native:
            replay,recorded=f.request_pickup(self.req(self.seller),**values)
        self.assertFalse(recorded);self.assertEqual(row['id'],replay['id']);native.assert_not_called()
        self.error(ErrorCode.CONFLICT,f.request_pickup,self.req(self.seller),**{**values,'expected_revision':99})
        date=timezone.now();ref=uuid.uuid4()
        row,_=self.observe(row,fee=Decimal('23000.00'),occurred_at=date,client_reference=ref)
        with patch('apps.commerce.cancellations.read_native') as native:
            replay,recorded=self.observe(row,expected_revision=1,fee=23000,
                occurred_at=date.astimezone(dt_timezone(timedelta(hours=7))),client_reference=ref)
        native.assert_not_called();self.assertFalse(recorded)
        self.error(ErrorCode.CONFLICT,self.observe,row,expected_revision=1)
        self.error(ErrorCode.CONFLICT,self.observe,row,expected_revision=1,fee=24000,occurred_at=date,client_reference=ref)
        self.assertEqual(FuzcakeDeliveryEvent.objects.count(),2)

    def test_address_validation_versions_native_destination_and_holds(self):
        for changes,code in [({'pickup_address_id':999999},ErrorCode.NOT_FOUND),
                ({'expected_address_updated_at':self.address.updated_at-timedelta(seconds=1)},ErrorCode.CONFLICT),
                ({'expected_revision':True},ErrorCode.VALIDATION_INVALID)]:
            self.error(code,self.pickup,**changes)
        Address.objects.filter(pk=self.address.pk).update(country='US')
        self.error(ErrorCode.VALIDATION_INVALID,self.pickup)
        Address.objects.filter(pk=self.address.pk).update(country='VN',user=self.other)
        self.error(ErrorCode.NOT_FOUND,self.pickup)
        Address.objects.filter(pk=self.address.pk).update(user=self.seller)
        with patch('apps.commerce.seller_orders.holds',return_value=['ORDER_COMPLAINT_OPEN']):
            self.error(ErrorCode.SELLER_ORDER_HOLD,self.pickup)
        row,_=self.pickup()
        self.native_orders[self.checkout_id]['shippingAddress']['streetAddress1']='51 Changed Road'
        self.error(ErrorCode.CONFLICT,self.observe,row)
        self.assertFalse(DemoShipment.objects.exists())

    def test_cancel_rebook_and_approved_carrier_change_cancel_atomically(self):
        row,_=self.pickup();canceled,_=f.cancel(self.req(self.seller),row['id'],1,uuid.uuid4())
        self.assertEqual(canceled['status'],'CANCELED');second,_=self.pickup()
        self.assertNotEqual(row['tracking_number'],second['tracking_number'])
        proposal,_=self.propose()
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.observe,second)
        self.decide(proposal)
        self.assertEqual(FuzcakeDelivery.objects.get(pk=second['id']).status,'CANCELED')
        self.assertEqual(FuzcakeDeliveryEvent.objects.filter(delivery_id=second['id']).last().kind,'DELIVERY_CHANGED')
        self.error(ErrorCode.CONFLICT,self.pickup)
        self.assertFalse(DemoShipment.objects.exists())

    def test_feature_off_retains_history_cancel_replay_and_physical_progress(self):
        values=self.pickup_values();row,_=f.request_pickup(self.req(self.seller),**values)
        policy=copy.deepcopy(settings.POLICY);policy['fuzcake_delivery']['enabled']=False
        with self.settings(POLICY=policy):
            self.assertEqual(f.detail(self.req(),row['id'])['status'],'REQUESTED')
            self.assertFalse(f.request_pickup(self.req(self.seller),**values)[1])
            self.error(ErrorCode.FEATURE_DISABLED,self.pickup)
            self.error(ErrorCode.FEATURE_DISABLED,self.observe,row)
            row,_=f.cancel(self.req(self.seller),row['id'],1,uuid.uuid4())
        row,_=self.pickup();row,_=self.observe(row)
        with self.settings(POLICY=policy),patch('apps.commerce.cancellations.read_native') as native:
            row,_=self.observe(row,'IN_TRANSIT')
        native.assert_not_called();self.assertEqual(row['status'],'IN_TRANSIT')
        with self.settings(FUZCAKE_ENABLED=False):self.error(ErrorCode.FEATURE_DISABLED,f.detail,self.req(),row['id'])

    def test_generic_manual_paths_cannot_override_managed_courier(self):
        ready=seller_orders.detail(self.req(self.seller),self.ent.pk)
        self.error(ErrorCode.SELLER_ORDER_STATE,self.handover,ready)
        row,_=self.pickup();row,_=self.observe(row)
        self.operator.user_permissions.add(Permission.objects.get(codename='manage_manual_shipments'))
        self.error(ErrorCode.CONFLICT,demo_shipping.update,self.req(self.operator),row['shipment_id'],
            expected_revision=1,status='IN_TRANSIT',client_reference=uuid.uuid4(),mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())
        self.error(ErrorCode.SELLER_ORDER_STATE,demo_shipping.create,self.req(self.operator),self.order_id,
            client_reference=uuid.uuid4(),carrier=f.CARRIER,mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())

    def test_revoked_session_or_permission_during_native_read_is_rechecked(self):
        original=self.provider.side_effect
        def revoke(query,variables):
            result=original(query,variables)
            if query==orders.PROOF_READ:User.objects.filter(pk=self.seller.pk).update(session_version=1)
            return result
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_REQUIRED,self.pickup)
        self.assertFalse(FuzcakeDelivery.objects.exists())
        User.objects.filter(pk=self.seller.pk).update(session_version=0);self.provider.side_effect=original
        row,_=self.pickup()
        def revoke_permission(query,variables):
            result=original(query,variables)
            if query==orders.PROOF_READ:self.operator.user_permissions.clear()
            return result
        self.provider.side_effect=revoke_permission
        self.error(ErrorCode.AUTH_FORBIDDEN,self.observe,row)
        self.assertFalse(DemoShipment.objects.exists())

    def test_rollback_includes_work_shipment_contacts_event_and_outbox(self):
        row,_=self.pickup();before=SellerOrderWork.objects.get().revision
        with patch('apps.commerce.fuzcake_delivery.append',side_effect=RuntimeError('Isolated event failure')):
            with self.assertRaises(RuntimeError):self.observe(row)
        self.assertFalse(DemoShipment.objects.exists());self.assertEqual(SellerOrderWork.objects.get().revision,before)
        self.assertEqual(FuzcakeDelivery.objects.get().status,'REQUESTED')
        self.assertEqual(FuzcakeDeliveryEvent.objects.count(),1)
        self.assertEqual(self.observe(row)[0]['status'],'PICKED_UP')

    def test_event_budget_keeps_terminal_capacity_and_limits_requests(self):
        policy=copy.deepcopy(settings.POLICY);policy['fuzcake_delivery'].update(max_events=5,max_requests=1)
        with self.settings(POLICY=policy):
            row,_=self.pickup();row,_=self.observe(row);row,_=self.observe(row,'IN_TRANSIT');row,_=self.observe(row,'OUT_FOR_DELIVERY')
            self.error(ErrorCode.RATE_LIMITED,self.observe,row,'EXCEPTION')
            row,_=self.observe(row,'RETURNED')
            self.assertEqual(row['status'],'RETURNED')
            self.error(ErrorCode.SELLER_ORDER_STATE,self.pickup)

    def test_shared_shipment_budget_reserves_a_final_observation(self):
        policy=copy.deepcopy(settings.POLICY);policy['demo_shipping']['max_events']=4
        with self.settings(POLICY=policy):
            row,_=self.pickup();row,_=self.observe(row);row,_=self.observe(row,'IN_TRANSIT')
            row,_=self.observe(row,'IN_TRANSIT',location='Fuzzy Future depot')
            self.error(ErrorCode.DEMO_SHIPMENT_LIMIT,self.observe,row,'OUT_FOR_DELIVERY')
            row,_=self.observe(row,'RETURNED')
            self.assertEqual(row['status'],'RETURNED');self.assertEqual(DemoShipment.objects.get().revision,4)

    def test_notifications_are_private_atomic_and_respect_preferences(self):
        from apps.notifications.models import NotificationEvent,Notification,NotificationPreference
        from apps.notifications.services import dispatch
        policy=copy.deepcopy(settings.POLICY);policy['notifications']['enabled']=True
        with self.settings(POLICY=policy):
            row,_=self.pickup();event=NotificationEvent.objects.get(kind='FUZCAKE_DELIVERY_REQUESTED')
            self.assertNotIn('Tophat',event.body);dispatch()
            self.assertEqual(set(Notification.objects.filter(event=event).values_list('user_id',flat=True)),{self.user.pk,self.operator.pk})
            NotificationPreference.objects.create(user=self.seller,category='ORDERS',enabled=False)
            with patch('apps.notifications.signals.emit',side_effect=RuntimeError('Isolated outbox failure')):
                with self.assertRaises(RuntimeError):self.observe(row)
            self.assertFalse(DemoShipment.objects.exists())
            self.observe(row);dispatch()
            event=NotificationEvent.objects.get(kind='FUZCAKE_DELIVERY_OBSERVATION')
            self.assertFalse(Notification.objects.filter(user=self.seller,event=event).exists())
            self.assertEqual(NotificationEvent.objects.filter(kind='SHIPMENT_STATUS_CHANGED').count(),0)

    def test_graphql_typed_privacy_mutations_and_csrf(self):
        query='mutation($e:ID!,$a:Int!,$t:DateTime!,$w:Int!,$s:Int!,$r:UUID!){requestMyFuzcakePickup(entitlementId:$e,pickupAddressId:$a,expectedAddressUpdatedAt:$t,expectedRevision:$w,expectedSnapshotRevision:$s,clientReference:$r){ok recorded delivery{id trackingNumber fee{amount currency} pickupAddress} errors{code}}}'
        work=SellerOrderWork.objects.get();variables=dict(e=str(self.ent.pk),a=self.address.pk,t=self.address.updated_at.isoformat(),w=work.revision,s=work.snapshot_revision,r=str(uuid.uuid4()))
        result=schema.execute(query,variable_values=variables,context_value=self.req(self.seller))
        self.assertIsNone(result.errors);self.assertTrue(result.data['requestMyFuzcakePickup']['ok'])
        row=result.data['requestMyFuzcakePickup']['delivery']
        for secret in ('pickupAddress','destination','tariff'):
            denied=schema.execute('query{myFuzcakeDeliveries{items{'+secret+'}}}',context_value=self.req())
            self.assertTrue(denied.errors)
        result=schema.execute('mutation($id:ID!,$r:UUID!){updateAdminFuzcakeDelivery(id:$id,expectedRevision:1,status:"PICKED_UP",clientReference:$r,operationsConfirmed:true){ok delivery{status destination tariff feeFinalized} errors{code}}}',variable_values={'id':row['id'],'r':str(uuid.uuid4())},context_value=self.req(self.operator))
        self.assertIsNone(result.errors);self.assertTrue(result.data['updateAdminFuzcakeDelivery']['ok'])
        client=Client(enforce_csrf_checks=True);client.force_login(self.seller)
        self.assertEqual(client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').status_code,403)

    def test_pages_search_validation_constraints_and_downgrade_guard(self):
        first,_=self.pickup();f.cancel(self.req(self.seller),first['id'],1,uuid.uuid4());second,_=self.pickup()
        page=f.listing(self.req(),first=1);self.assertTrue(page['has_next_page']);self.assertEqual(page['total_count'],2)
        self.assertEqual(f.listing(self.req(),first=1,before_id=page['end_id'])['items'][0]['id'],first['id'])
        self.assertEqual(f.listing(self.req(),search=second['tracking_number'])['total_count'],1)
        for values in ({'first':0},{'status':'WRONG'},{'search':'x'*101},{'first':True}):
            self.error(ErrorCode.VALIDATION_INVALID,f.listing,self.req(),**values)
        with self.assertRaises(IntegrityError),transaction.atomic():FuzcakeDelivery.objects.filter(pk=second['id']).update(fee=-1)
        migration=importlib.import_module('apps.commerce.migrations.0025_fuzcake_delivery')
        with self.assertRaisesRegex(RuntimeError,'do not discard courier records'):
            migration.preserve_courier_history(apps,type('Editor',(),{'connection':connection})())

    def test_operator_can_record_own_parcel_without_signing_buyer_receipt(self):
        OrderPlacement.objects.filter(pk=self.order_id).update(user=self.operator)
        row,_=self.pickup();row,_=self.observe(row,'DELIVERED',correction=True)
        self.assertEqual(row['status'],'DELIVERED')
        self.assertFalse(hasattr(OrderPlacement.objects.get(pk=self.order_id),'receipt_confirmation'))

    def test_physical_updates_continue_without_native_or_new_consent(self):
        row,_=self.pickup();row,_=self.observe(row)
        with patch('apps.commerce.cancellations.read_native',side_effect=RuntimeError('Native unavailable')):
            row,_=self.observe(row,'EXCEPTION',message='The recipient requested a later delivery.')
            row,_=self.observe(row,'RETURNED')
        self.assertEqual(row['status'],'RETURNED');self.assertEqual(DemoShipment.objects.get().status,'RETURNED')
        self.error(ErrorCode.SELLER_ORDER_STATE,f.cancel,self.req(self.seller),row['id'],row['revision'],uuid.uuid4())

    def test_carrier_acceptance_rolls_back_when_pickup_cancel_audit_fails(self):
        row,_=self.pickup();proposal,_=self.propose()
        with patch('apps.commerce.fuzcake_delivery.append',side_effect=RuntimeError('Isolated courier audit failure')):
            with self.assertRaises(RuntimeError):self.decide(proposal)
        self.ent.refresh_from_db();self.assertEqual(self.ent.delivery_revision,0)
        self.assertEqual(FuzcakeDelivery.objects.get(pk=row['id']).status,'REQUESTED')
        self.assertEqual(self.decide(proposal)[0]['status'],'ACCEPTED')

    def test_operator_acknowledgement_invalid_money_and_future_time(self):
        row,_=self.pickup()
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.observe,row,operations_confirmed=False)
        for value in (-1,True,'NaN','Infinity','1.1',1000000001):
            self.error(ErrorCode.VALIDATION_INVALID,self.observe,row,fee=value)
        self.error(ErrorCode.VALIDATION_INVALID,self.observe,row,occurred_at=timezone.now()+timedelta(days=1))
        self.assertFalse(DemoShipment.objects.exists())

    def test_legacy_manual_handover_replay_does_not_relabel_or_create_courier(self):
        work=SellerOrderWork.objects.get();ref=uuid.uuid4()
        binding=[self.ent.pk,'HANDED_OVER',work.snapshot_revision,'','',f.CARRIER,'FZC-EARLIER',
            'handover_reference','Earlier dispatch']
        hashed=seller_orders.digest(provenance.bind(binding,'MANUAL',None))
        shipment=DemoShipment.objects.create(placement_id=self.order_id,entitlement=self.ent,created_by=self.seller,
            client_reference=uuid.uuid4(),digest=hashed,carrier=f.CARRIER,tracking_number='FZC-EARLIER',
            status='PICKED_UP',mode='MANUAL',handover_reference='Earlier dispatch')
        previous_revision=work.revision;work.status='HANDED_OVER';work.shipment=shipment;work.revision+=1
        work.save(update_fields=['status','shipment','revision'])
        SellerOrderWorkEvent.objects.create(work=work,actor=self.seller,client_reference=ref,digest=hashed,
            revision=work.revision,snapshot_revision=work.snapshot_revision,snapshot=work.snapshot,status='HANDED_OVER')
        result,recorded=self.handover({'revision':previous_revision,'snapshot_revision':work.snapshot_revision},
            client_reference=ref,tracking_number='FZC-EARLIER',handover_reference='Earlier dispatch')
        self.assertFalse(recorded);self.assertEqual(result['status'],'HANDED_OVER')
        self.assertEqual(DemoShipment.objects.count(),1);self.assertFalse(FuzcakeDelivery.objects.exists())


class FuzcakeDeliveryConcurrencyTests(CourierFixture,TransactionTestCase):
    def race(self,actions):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL row locks required')
        barrier=threading.Barrier(2);results=[]
        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10);result=action();results.append(('OK',result[1]))
            except DomainError as error:results.append(('ERROR',error.code))
            except Exception as error:results.append(('UNEXPECTED',repr(error)))
            finally:connections.close_all()
        threads=[threading.Thread(target=run,args=(action,)) for action in actions]
        for thread in threads:thread.start()
        for thread in threads:thread.join(30)
        self.assertFalse(any(thread.is_alive() for thread in threads));self.assertFalse(any(r[0]=='UNEXPECTED' for r in results),results)
        return results

    def test_two_pickup_requests_do_not_allocate_two_active_tracking_numbers(self):
        values=self.pickup_values()
        results=self.race([lambda:f.request_pickup(self.req(self.seller),**values),lambda:f.request_pickup(self.req(self.seller),**{**values,'client_reference':uuid.uuid4()})])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(FuzcakeDelivery.objects.count(),1)

    def test_same_pickup_nonce_converges_to_one_booking(self):
        values=self.pickup_values();results=self.race([lambda:f.request_pickup(self.req(self.seller),**values)]*2)
        self.assertEqual(sorted(results),[('OK',False),('OK',True)]);self.assertEqual(FuzcakeDeliveryEvent.objects.count(),1)

    def test_cancel_and_operator_pickup_cannot_both_win(self):
        row,_=self.pickup()
        results=self.race([lambda:f.cancel(self.req(self.seller),row['id'],1,uuid.uuid4()),lambda:self.observe(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results)
        row=FuzcakeDelivery.objects.get();self.assertEqual(DemoShipment.objects.count(),int(row.status=='PICKED_UP'))

    def test_two_operator_updates_keep_one_revision_and_parcel(self):
        row,_=self.pickup();results=self.race([lambda:self.observe(row),lambda:self.observe(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results)
        self.assertEqual(DemoShipment.objects.count(),1);self.assertEqual(FuzcakeDeliveryEvent.objects.count(),2)

    def test_buyer_carrier_approval_and_pickup_keep_one_effective_arrangement(self):
        row,_=self.pickup();proposal,_=self.propose()
        results=self.race([lambda:self.decide(proposal),lambda:self.observe(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results)
        self.assertEqual(FuzcakeDelivery.objects.get().status,'CANCELED')
        self.assertFalse(DemoShipment.objects.exists());self.ent.refresh_from_db()
        self.assertEqual(self.ent.delivery_revision,1)

    def test_real_migration_empty_down_up_and_guarded_history(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL migration required')
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        before=[('commerce','0024_order_carrier_changes')]
        try:
            executor.migrate(before);MigrationExecutor(connection).migrate(latest)
            self.assertFalse(FuzcakeDelivery.objects.exists());self.pickup()
            with self.assertRaisesRegex(RuntimeError,'do not discard courier records'):
                MigrationExecutor(connection).migrate(before)
            self.assertEqual(FuzcakeDelivery.objects.count(),1)
        finally:MigrationExecutor(connection).migrate(latest)


class FuzcakeDeliveryPolicyTests(SimpleTestCase):
    def test_enable_dependencies_and_tariff_bounds(self):
        enabled={'POLICY_FUZCAKE_DELIVERY_ENABLED':'true','POLICY_SELLER_DELIVERY_ENABLED':'true',
            'POLICY_SELLER_ORDERS_ENABLED':'true','POLICY_MANUAL_OPERATIONS_ENABLED':'true','POLICY_DEMO_SHIPPING_ENABLED':'true'}
        with patch.dict(os.environ,enabled):self.assertTrue(load_policy()['fuzcake_delivery']['enabled'])
        for key,value in [('POLICY_FUZCAKE_DELIVERY_PAGE_SIZE','0'),('POLICY_FUZCAKE_DELIVERY_MAX_REQUESTS','101'),
                ('POLICY_FUZCAKE_DELIVERY_MAX_EVENTS','4'),('POLICY_FUZCAKE_DELIVERY_MAX_FEE_VND','19999'),
                ('POLICY_FUZCAKE_DELIVERY_ENABLED','yes'),('POLICY_SELLER_ORDERS_ENABLED','false')]:
            with self.subTest(key=key),patch.dict(os.environ,{**enabled,key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
