# SPDX-License-Identifier: AGPL-3.0-only
"""Participant consent, immutable terms, handover races, recovery and native proof."""
import copy
import importlib
import json
import os
import threading
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.db import connection, connections, close_old_connections, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client
from django.core.exceptions import ImproperlyConfigured
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.core.policy import load_policy
from apps.stores.models import Store
from apps.commerce import carrier_changes as c, seller_delivery as delivery, seller_orders as seller, orders
from apps.commerce.models import (OrderCarrierChange, OrderCarrierChangeEvent, OrderSellerEntitlement,
    OrderPlacement, SellerOrderWork, SellerOrderWorkEvent, StoreDeliveryOption, DemoShipment)
from .test_orders import OrderFixture


class CarrierFixture(OrderFixture):
    def setUp(self):
        super().setUp()
        policy=copy.deepcopy(settings.POLICY)
        for section in ('carrier_changes','seller_delivery','seller_orders','manual_operations','demo_shipping'):
            policy[section]['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.seller=User.objects.create_user('alex_fletcher','alex.fletcher@orchard.test',None,display_name='Alex Fletcher',role='SELLER')
        self.store=Store.objects.create(owner=self.seller,name='Orchard Collections',slug='orchard-collections')
        line=self.row['lines'][0]
        ManagedProduct.objects.create(store=self.store,saleor_id=line['variant']['product']['id'],variant_id=line['variant']['id'],
            name='Collection album',sku='ORCHARD-ALBUM',slug='orchard-album',price=100,product_type_id='album',
            desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        values=dict(name='Recipient-paid shipping',fee_payer='RECIPIENT',instructions='The recipient pays the carrier directly.',active=True)
        delivery.save(self.req(self.seller),'first',{**values,'carrier_code':'GHN'},0)
        delivery.save(self.req(self.seller),'second',{**values,'carrier_code':'VIETTEL_POST'},0)
        self.first=StoreDeliveryOption.objects.get(code='first');self.second=StoreDeliveryOption.objects.get(code='second')
        delivery.select(self.req(),self.first.pk,1)
        self.order_id=self.place()['id']
        self.ent=OrderSellerEntitlement.objects.get(placement_id=self.order_id)
        self.work=seller.refresh(self.req(self.seller),self.ent.pk,mode='MANUAL')
        self.original=copy.deepcopy(OrderPlacement.objects.get(pk=self.order_id).terms_snapshot)

    def native_order(self,checkout_id):
        value=super().native_order(checkout_id)
        variant=self.row['lines'][0]['variant']
        value['lines'][0]['variant']={'id':variant['id'],'product':{'id':variant['product']['id']}}
        return value

    def proposal_values(self,**changes):
        values=dict(entitlement_id=self.ent.pk,option_id=self.second.pk,expected_option_revision=1,
            expected_delivery_revision=0,reason='The original carrier cannot collect this parcel.',client_reference=uuid.uuid4())
        values.update(changes);return values

    def propose(self,**changes):return c.propose(self.req(self.seller),**self.proposal_values(**changes))

    def decide(self,row,**changes):
        values=dict(id=row['id'],expected_revision=row['revision'],client_reference=uuid.uuid4(),accept=True)
        values.update(changes);return c.decide(self.req(),**values)

    def ready(self):
        row=seller.detail(self.req(self.seller),self.ent.pk)
        for status in ('ACCEPTED','PACKING','READY_FOR_HANDOVER'):
            row,_=seller.advance(self.req(self.seller),id=self.ent.pk,client_reference=uuid.uuid4(),
                expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],
                status=status,demo_accepted=True,mode='MANUAL')
        return row

    def handover(self,row,**changes):
        values=dict(id=self.ent.pk,client_reference=uuid.uuid4(),expected_revision=row['revision'],
            expected_snapshot_revision=row['snapshot_revision'],status='HANDED_OVER',demo_accepted=True,
            mode='MANUAL',handover_reference='Orchard dispatch 204',tracking_number='ORCHARD-204')
        values.update(changes)
        return seller.advance(self.req(self.seller),**values)


class CarrierChangeTests(CarrierFixture,TestCase):
    def test_approval_updates_effective_terms_but_keeps_checkout_and_other_data(self):
        before_calls=len(self.calls);before_revision=self.work['revision']
        row,created=self.propose()
        self.assertTrue(created);self.assertEqual(row['status'],'PENDING')
        self.assertEqual(delivery.order_choices(self.req(),self.order_id)[0]['carrier_code'],'GHN')
        decided,recorded=self.decide(row)
        self.assertTrue(recorded);self.assertEqual(decided['status'],'ACCEPTED')
        self.assertEqual(decided['applied_delivery_revision'],1)
        self.ent.refresh_from_db()
        self.assertEqual(self.ent.delivery_revision,1)
        self.assertEqual(delivery.accepted_arrangement(self.ent)['carrier_code'],'VIETTEL_POST')
        self.assertEqual(delivery.order_choices(self.req(),self.order_id)[0]['carrier_code'],'VIETTEL_POST')
        self.assertEqual(seller.detail(self.req(self.seller),self.ent.pk)['revision'],before_revision+1)
        self.assertEqual(OrderPlacement.objects.get(pk=self.order_id).terms_snapshot,self.original)
        self.assertEqual(OrderPlacement.objects.get(pk=self.order_id).expected_total,100)
        self.assertEqual(self.create_count,1)
        self.assertTrue(all(query==orders.PROOF_READ for query,_ in self.calls[before_calls:]))
        self.assertEqual(OrderCarrierChangeEvent.objects.count(),2)
        self.assertEqual(SellerOrderWorkEvent.objects.get().message,'The buyer approved a different delivery service.')

    def test_pending_allows_packing_but_blocks_handover_then_uses_approved_carrier(self):
        row,_=self.propose();ready=self.ready()
        self.assertIn('CARRIER_CHANGE_PENDING',ready['hold_reasons'])
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.handover,ready)
        self.assertFalse(DemoShipment.objects.exists())
        self.decide(row)
        self.error(ErrorCode.CONFLICT,self.handover,ready)
        current=seller.detail(self.req(self.seller),self.ent.pk)
        self.assertEqual(current['selected_carrier_code'],'VIETTEL_POST')
        self.error(ErrorCode.VALIDATION_INVALID,self.handover,current,carrier='GHN')
        result,created=self.handover(current)
        self.assertTrue(created);self.assertEqual(result['carrier'],'VIETTEL_POST')
        self.error(ErrorCode.SELLER_ORDER_STATE,self.propose,option_id=self.first.pk,expected_delivery_revision=1)

    def test_decline_withdraw_and_followup_preserve_history_without_auto_acceptance(self):
        row,_=self.propose();declined,_=self.decide(row,accept=False)
        self.assertEqual(declined['status'],'DECLINED')
        self.error(ErrorCode.CONFLICT,self.decide,row)
        row,_=self.propose()
        withdrawn,_=c.decide(self.req(self.seller),row['id'],1,uuid.uuid4(),withdraw=True)
        self.assertEqual(withdrawn['status'],'WITHDRAWN')
        row,_=self.propose();self.decide(row)
        row,_=self.propose(option_id=self.first.pk,expected_delivery_revision=1)
        self.assertEqual(row['previous']['carrier_code'],'VIETTEL_POST')
        self.decide(row);self.ent.refresh_from_db()
        self.assertEqual(self.ent.delivery_revision,2)
        self.assertEqual(self.ent.delivery_override['carrier_code'],'GHN')
        self.assertEqual(OrderPlacement.objects.get(pk=self.order_id).terms_snapshot,self.original)
        self.assertEqual(OrderCarrierChange.objects.count(),4)

    def test_exact_replay_changed_nonce_payload_and_competing_pending_requests(self):
        values=self.proposal_values();row,_=c.propose(self.req(self.seller),**values)
        with patch('apps.commerce.cancellations.read_native') as native:
            replay,recorded=c.propose(self.req(self.seller),**values)
        native.assert_not_called();self.assertFalse(recorded);self.assertEqual(row['id'],replay['id'])
        self.error(ErrorCode.CONFLICT,c.propose,self.req(self.seller),**{**values,'reason':'The destination needs a different service.'})
        self.error(ErrorCode.CONFLICT,self.propose)
        ref=uuid.uuid4();self.decide(row,client_reference=ref)
        with patch('apps.commerce.cancellations.read_native') as native:
            _,recorded=self.decide(row,client_reference=ref)
        native.assert_not_called();self.assertFalse(recorded)
        self.error(ErrorCode.CONFLICT,self.decide,row,client_reference=ref,accept=False)
        self.assertEqual(OrderCarrierChangeEvent.objects.count(),2)

    def test_permissions_stale_password_profile_and_owner_change(self):
        row,_=self.propose()
        self.error(ErrorCode.AUTH_REQUIRED,c.listing,self.req(AnonymousUser()))
        for user in (self.other,self.seller):
            self.error(ErrorCode.NOT_FOUND,c.decide,self.req(user),row['id'],1,uuid.uuid4(),accept=True)
        self.error(ErrorCode.AUTH_FORBIDDEN,c.propose,self.req(),**self.proposal_values())
        self.error(ErrorCode.NOT_FOUND,c.detail,self.req(self.other),row['id'])
        self.error(ErrorCode.AUTH_FORBIDDEN,c.detail,self.req(),row['id'],seller=True)
        Store.objects.filter(pk=self.store.pk).update(owner=self.other)
        self.error(ErrorCode.NOT_FOUND,c.detail,self.req(self.seller),row['id'],seller=True)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.decide,row)
        self.assertEqual(self.decide(row,accept=False)[0]['status'],'DECLINED')
        User.objects.filter(pk=self.user.pk).update(password='revoked')
        self.error(ErrorCode.AUTH_REQUIRED,c.detail,self.req(),row['id'])

    def test_cannot_bypass_disabled_gates_but_reads_closing_and_replay_work(self):
        values=self.proposal_values();row,_=c.propose(self.req(self.seller),**values)
        policy=copy.deepcopy(settings.POLICY);policy['carrier_changes']['enabled']=False
        with self.settings(POLICY=policy):
            ready=self.ready()
            self.error(ErrorCode.SELLER_ORDER_HOLD,self.handover,ready)
            self.assertEqual(c.listing(self.req())['total_count'],1)
            self.assertFalse(c.propose(self.req(self.seller),**values)[1])
            self.error(ErrorCode.FEATURE_DISABLED,self.propose)
            self.error(ErrorCode.FEATURE_DISABLED,self.decide,row)
            self.assertEqual(self.decide(row,accept=False)[0]['status'],'DECLINED')
        self.assertEqual(OrderCarrierChange.objects.count(),1)

    def test_option_or_order_changes_and_session_revocation_during_native_read(self):
        row,_=self.propose()
        original=self.provider.side_effect
        def changed(query,variables):
            result=original(query,variables)
            if query==orders.PROOF_READ:StoreDeliveryOption.objects.filter(pk=self.second.pk).update(revision=2)
            return result
        self.provider.side_effect=changed
        self.error(ErrorCode.CONFLICT,self.decide,row)
        self.ent.refresh_from_db();self.assertEqual(self.ent.delivery_revision,0)
        StoreDeliveryOption.objects.filter(pk=self.second.pk).update(revision=1)
        def revoked(query,variables):
            result=original(query,variables)
            if query==orders.PROOF_READ:User.objects.filter(pk=self.user.pk).update(is_active=False)
            return result
        self.provider.side_effect=revoked
        self.error(ErrorCode.AUTH_REQUIRED,self.decide,row)
        self.assertEqual(OrderCarrierChange.objects.get().status,'PENDING')

    def test_seller_password_change_during_handover_cannot_create_a_parcel(self):
        ready=self.ready();original=self.provider.side_effect
        def revoke(query,variables):
            value=original(query,variables)
            if query==orders.PROOF_READ:User.objects.filter(pk=self.seller.pk).update(password='revoked')
            return value
        self.provider.side_effect=revoke
        self.error(ErrorCode.AUTH_REQUIRED,self.handover,ready)
        self.assertFalse(DemoShipment.objects.exists())

    def test_native_state_mapping_local_holds_and_no_shipping_terms_fail_closed(self):
        native=self.native_orders[self.checkout_id]
        native['status']='CANCELED'
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.propose)
        native['status']='UNCONFIRMED';native['lines'][0]['quantity']+=1
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.propose)
        native['lines'][0]['quantity']-=1
        with patch('apps.commerce.seller_orders.holds',return_value=['ORDER_COMPLAINT_OPEN']):
            self.error(ErrorCode.SELLER_ORDER_HOLD,self.propose)
        OrderPlacement.objects.filter(pk=self.order_id).update(terms_snapshot={})
        self.error(ErrorCode.VALIDATION_INVALID,self.propose)
        self.assertFalse(OrderCarrierChange.objects.exists())

    def test_paused_store_can_fulfil_existing_orders_but_suspension_blocks_approval(self):
        Store.objects.filter(pk=self.store.pk).update(is_active=False)
        row,_=self.propose()
        Store.objects.filter(pk=self.store.pk).update(is_suspended=True)
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.decide,row)
        Store.objects.filter(pk=self.store.pk).update(is_suspended=False)
        self.assertEqual(self.decide(row)[0]['status'],'ACCEPTED')

    def test_validation_limits_pages_privacy_and_read_only_history(self):
        for changes in ({'reason':'short'},{'reason':'invalid\x00reason'},{'reason':'x'*1001},
                        {'expected_delivery_revision':True},{'expected_option_revision':0},{'client_reference':'wrong'},
                        {'option_id':self.first.pk},{'expected_delivery_revision':1}):
            with self.subTest(changes=changes),self.assertRaises(DomainError):self.propose(**changes)
        policy=copy.deepcopy(settings.POLICY);policy['carrier_changes'].update(max_requests=2,page_size=1)
        with self.settings(POLICY=policy):
            first,_=self.propose();self.decide(first,accept=False)
            second,_=self.propose();self.decide(second,accept=False)
            self.error(ErrorCode.RATE_LIMITED,self.propose)
            page=c.listing(self.req(),status='DECLINED',order_id=self.order_id)
            self.assertEqual(page['total_count'],2);self.assertTrue(page['has_next_page'])
            other=c.listing(self.req(),before_id=page['end_id'])
            self.assertEqual(other['items'][0]['id'],first['id'])
            self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(),first=2)
        with CaptureQueriesContext(connection) as queries,patch('apps.commerce.cancellations.read_native') as native:
            result=c.listing(self.req())
        native.assert_not_called()
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))
        text=json.dumps(result,default=str)
        for secret in ('checkout_id','native_order_id','userEmail','shippingAddress','private-native','seller_id','buyer_id'):
            self.assertNotIn(secret,text)

    def test_transaction_failure_rolls_back_agreement_audit_and_nonce(self):
        row,_=self.propose();before=SellerOrderWork.objects.get().revision;ref=uuid.uuid4()
        with patch('apps.commerce.carrier_changes.OrderCarrierChangeEvent.objects.create',side_effect=RuntimeError('Isolated write failure')):
            with self.assertRaises(RuntimeError):self.decide(row,client_reference=ref)
        self.ent.refresh_from_db()
        self.assertEqual(self.ent.delivery_revision,0);self.assertIsNone(self.ent.delivery_override)
        self.assertEqual(OrderCarrierChange.objects.get().status,'PENDING')
        self.assertEqual(SellerOrderWork.objects.get().revision,before)
        self.assertFalse(SellerOrderWorkEvent.objects.exists())
        self.assertEqual(self.decide(row,client_reference=ref)[0]['status'],'ACCEPTED')

    def test_graphql_contract_and_csrf(self):
        query='mutation($e:ID!,$o:ID!,$r:UUID!){requestMySellerCarrierChange(entitlementId:$e,optionId:$o,expectedOptionRevision:1,expectedDeliveryRevision:0,reason:"The first carrier cannot collect today.",clientReference:$r){ok recorded change{id revision proposed{carrierCode feeNotice} events{displayName}} errors{code}}}'
        values={'e':str(self.ent.pk),'o':str(self.second.pk),'r':str(uuid.uuid4())}
        response=schema.execute(query,variable_values=values,context_value=self.req(self.seller))
        self.assertIsNone(response.errors);self.assertTrue(response.data['requestMySellerCarrierChange']['ok'])
        row=response.data['requestMySellerCarrierChange']['change']
        response=schema.execute('mutation($id:ID!,$r:UUID!){respondMyCarrierChange(id:$id,expectedRevision:1,accept:true,clientReference:$r){ok change{status appliedDeliveryRevision} errors{code}}}',
            variable_values={'id':row['id'],'r':str(uuid.uuid4())},context_value=self.req())
        self.assertIsNone(response.errors);self.assertTrue(response.data['respondMyCarrierChange']['ok'])
        self.assertEqual(response.data['respondMyCarrierChange']['change']['status'],'ACCEPTED')
        client=Client(enforce_csrf_checks=True);client.force_login(self.seller)
        denied=client.post('/graphql/',json.dumps({'query':query,'variables':values}),content_type='application/json')
        self.assertEqual(denied.status_code,403)
        self.assertEqual(OrderCarrierChange.objects.count(),1)

    def test_fuzcake_choices_and_persona_isolation(self):
        from apps.fuzcake.models import Persona
        Persona.objects.create(index=1,user=self.seller)
        with self.settings(FUZCAKE_ENABLED=False):self.error(ErrorCode.AUTH_REQUIRED,self.propose)
        with self.settings(FUZCAKE_ENABLED=True):
            option=StoreDeliveryOption.objects.create(store=self.store,code='sweetlemon',name='SweetLemon dispatch',carrier_code='SWEETLEMON_DELIVERY',fee_payer='RECIPIENT',instructions='Pay the carrier directly.')
            row,_=self.propose(option_id=option.pk)
            self.assertEqual(row['proposed']['carrier_code'],'SWEETLEMON_DELIVERY')
            self.decide(row)
            self.assertEqual(delivery.order_choices(self.req(),self.order_id)[0]['carrier_code'],'SWEETLEMON_DELIVERY')

    def test_database_constraints_and_downgrade_guard_preserve_audit(self):
        row,_=self.propose()
        with self.assertRaises(IntegrityError),transaction.atomic():
            OrderCarrierChange.objects.filter(pk=row['id']).update(status='ACCEPTED',revision=2,decided_at=timezone.now(),applied_revision=None)
        migration=importlib.import_module('apps.commerce.migrations.0024_order_carrier_changes')
        with self.assertRaisesRegex(RuntimeError,'do not discard delivery agreements'):
            migration.preserve_delivery_history(apps,type('Editor',(),{'connection':connection})())

    def test_private_notifications_follow_preferences_and_atomic_event_commit(self):
        from apps.notifications.models import NotificationEvent,Notification,NotificationPreference
        from apps.notifications.services import dispatch
        policy=copy.deepcopy(settings.POLICY);policy['notifications']['enabled']=True
        with self.settings(POLICY=policy):
            row,_=self.propose()
            event=NotificationEvent.objects.get(kind='CARRIER_CHANGE_PENDING')
            self.assertNotIn(row['reason'],event.body)
            dispatch()
            self.assertEqual(list(Notification.objects.filter(event=event).values_list('user_id',flat=True)),[self.user.pk])
            before=set(NotificationEvent.objects.values_list('key',flat=True))
            with patch('apps.notifications.signals.emit',side_effect=RuntimeError('Isolated outbox failure')):
                with self.assertRaises(RuntimeError):self.decide(row)
            self.ent.refresh_from_db()
            self.assertEqual(self.ent.delivery_revision,0)
            self.assertEqual(OrderCarrierChange.objects.get().status,'PENDING')
            self.assertEqual(set(NotificationEvent.objects.values_list('key',flat=True)),before)
            NotificationPreference.objects.create(user=self.seller,category='ORDERS',enabled=False)
            self.decide(row);dispatch()
            event=NotificationEvent.objects.get(kind='CARRIER_CHANGE_ACCEPTED')
            self.assertFalse(Notification.objects.filter(event=event).exists())

    def test_seller_native_refresh_keeps_buyer_order_search_consistent(self):
        native=self.native_orders[self.checkout_id]
        native['lines'][0]['productName']='Orchard Linen Album'
        native['updatedAt']=(timezone.now()+timedelta(seconds=2)).isoformat()
        seller.refresh(self.req(self.seller),self.ent.pk,mode='MANUAL')
        self.assertEqual(orders.listing(self.req(),filter={'search':'Orchard Linen Album'})['total_count'],1)


class CarrierChangeConcurrencyTests(CarrierFixture,TransactionTestCase):
    def race(self, actions, same_reference=False):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL row locks required')
        row,_=self.propose();barrier=threading.Barrier(2);results=[];shared=uuid.uuid4()
        def run(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                reference=shared if same_reference else uuid.uuid4()
                if action=='WITHDRAW':result=c.decide(self.req(self.seller),row['id'],1,reference,withdraw=True)
                else:result=c.decide(self.req(),row['id'],1,reference,accept=True)
                results.append(('OK' if result[1] else 'REPLAY',result[0]['status']))
            except DomainError as error:results.append(('ERROR',error.code))
            except Exception as error:results.append(('UNEXPECTED',type(error).__name__))
            finally:connections.close_all()
        workers=[threading.Thread(target=run,args=(action,),daemon=True) for action in actions]
        for worker in workers:worker.start()
        for worker in workers:worker.join(timeout=20)
        self.assertFalse(any(w.is_alive() for w in workers),'Concurrent decisions did not finish')
        self.assertEqual(sum(kind=='OK' for kind,_ in results),1,results)
        if same_reference:self.assertEqual(sum(kind=='REPLAY' for kind,_ in results),1,results)
        else:self.assertEqual(sum(value==ErrorCode.CONFLICT for kind,value in results if kind=='ERROR'),1,results)
        self.assertEqual(OrderCarrierChangeEvent.objects.count(),2)
        terminal=OrderCarrierChange.objects.get();self.ent.refresh_from_db()
        self.assertEqual(self.ent.delivery_revision,1 if terminal.status=='ACCEPTED' else 0)

    def test_two_buyer_tabs_apply_one_change(self):self.race(('ACCEPT','ACCEPT'))
    def test_same_reference_concurrently_records_one_action_and_one_replay(self):self.race(('ACCEPT','ACCEPT'),same_reference=True)
    def test_buyer_approval_races_seller_withdrawal(self):self.race(('ACCEPT','WITHDRAW'))

    def test_handover_races_a_new_proposal_without_shipping_a_pending_change(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL row locks required')
        ready=self.ready();barrier=threading.Barrier(2);results=[]
        def run(proposal):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                self.propose() if proposal else self.handover(ready)
                results.append(('OK',proposal))
            except DomainError as error:results.append(('ERROR',error.code))
            except Exception as error:results.append(('UNEXPECTED',type(error).__name__))
            finally:connections.close_all()
        workers=[threading.Thread(target=run,args=(value,),daemon=True) for value in (True,False)]
        for worker in workers:worker.start()
        for worker in workers:worker.join(timeout=20)
        self.assertFalse(any(w.is_alive() for w in workers))
        self.assertEqual(sum(kind=='OK' for kind,_ in results),1,results)
        self.assertEqual(sum(kind=='ERROR' for kind,_ in results),1,results)
        self.assertFalse(DemoShipment.objects.exists() and OrderCarrierChange.objects.filter(status='PENDING').exists())


class CarrierChangeMigrationTests(CarrierFixture,TransactionTestCase):
    def test_upgrade_preserves_existing_terms_and_reverse_cannot_drop_new_history(self):
        latest=MigrationExecutor(connection).loader.graph.leaf_nodes()
        before=[('commerce','0023_orderplacement_search_text')]
        try:
            executor=MigrationExecutor(connection);executor.migrate(before)
            old=executor.loader.project_state(before).apps
            ent=old.get_model('commerce','OrderSellerEntitlement').objects.get(pk=self.ent.pk)
            self.assertEqual((ent.seller_id,ent.store_id,ent.placement_id),(self.seller.pk,self.store.pk,self.order_id))
            self.assertNotIn('delivery_revision',[field.name for field in ent._meta.fields])
            self.assertEqual(old.get_model('commerce','OrderPlacement').objects.get(pk=self.order_id).terms_snapshot,self.original)
            MigrationExecutor(connection).migrate(latest)
            self.ent.refresh_from_db()
            self.assertEqual(self.ent.delivery_revision,0);self.assertIsNone(self.ent.delivery_override)
            self.assertEqual(delivery.accepted_arrangement(self.ent)['carrier_code'],'GHN')
            row,_=self.propose();self.decide(row)
            with self.assertRaisesRegex(RuntimeError,'do not discard delivery agreements'):
                MigrationExecutor(connection).migrate(before)
            self.ent.refresh_from_db();self.assertEqual(self.ent.delivery_revision,1)
            self.assertEqual(OrderCarrierChange.objects.get().status,'ACCEPTED')
            self.assertEqual(OrderCarrierChangeEvent.objects.count(),2)
        finally:MigrationExecutor(connection).migrate(latest)


class CarrierChangePolicyTests(SimpleTestCase):
    def test_enable_dependencies_and_operator_limits(self):
        with patch.dict(os.environ,{'POLICY_CARRIER_CHANGES_ENABLED':'true','POLICY_SELLER_DELIVERY_ENABLED':'false'}):
            with self.assertRaises(ImproperlyConfigured):load_policy()
        enabled={'POLICY_CARRIER_CHANGES_ENABLED':'true','POLICY_SELLER_DELIVERY_ENABLED':'true',
            'POLICY_SELLER_ORDERS_ENABLED':'true','POLICY_MANUAL_OPERATIONS_ENABLED':'true'}
        with patch.dict(os.environ,enabled):self.assertTrue(load_policy()['carrier_changes']['enabled'])
        for key,value in [('POLICY_CARRIER_CHANGES_PAGE_SIZE','0'),('POLICY_CARRIER_CHANGES_MAX_REQUESTS','101'),
                          ('POLICY_CARRIER_CHANGES_REASON_MAX_LENGTH','9'),('POLICY_CARRIER_CHANGES_ENABLED','yes')]:
            with self.subTest(key=key),patch.dict(os.environ,{key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
