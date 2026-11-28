# SPDX-License-Identifier: AGPL-3.0-only
"""Participant privacy, mandatory agreement, held-custody guards and audit rollback."""
import copy
import json
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.core.errors import ErrorCode
from apps.commerce import order_governance as g, cancellations as c, seller_orders as s, orders
from apps.commerce.models import (CancellationConsent, OrderPlacement, OrderFunds, OrderComplaint,
    OrderGovernanceEvent, SellerOrderWork, SellerObligationConfirmation, OrderSellerEntitlement)
from apps.core.schema import schema
from .test_manual_operations import ManualSellerFixture
from .test_cancellation_execution import CancellationExecutionFixture
from .test_orders import OrderFixture


class GovernanceFixture(ManualSellerFixture):
    def setUp(self):
        super().setUp()
        p=copy.deepcopy(settings.POLICY);p['order_governance']['enabled']=True;p['order_governance']['held_transfer_enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.operator=User.objects.create_user('fund_operator','funds@example.test',None,role='ADMIN',display_name='Custody operator')
        self.corrector=User.objects.create_user('fund_reviewer','reviewer@example.test',None,role='ADMIN',display_name='Payout operator')
        for u in (self.operator,self.corrector):u.user_permissions.add(*Permission.objects.filter(codename__in=['manage_held_order_funds','manage_order_complaints']))

    def complaint(self,user=None,**changes):
        values=dict(entitlement_id=self.entitlement.pk,client_reference=uuid.uuid4(),category='DAMAGED',details='Private damage details.',share_with_counterparty=True)
        values.update(changes);return g.open_complaint(self.req(user),**values)

    def create_funds(self):
        order=OrderPlacement.objects.get(pk=self.order_id);order.payment_method='HELD_TRANSFER';order.save(update_fields=['payment_method'])
        return OrderFunds.objects.create(placement=order,amount=order.expected_total,currency=order.currency)

    def action(self,action,user=None,**changes):
        row=OrderFunds.objects.get(placement_id=self.order_id)
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),expected_revision=row.revision,action=action,operations_confirmed=True)
        if action not in ('BUYER_COMPLETE','SELLER_COMPLETE'):values.update(amount=row.amount,currency=row.currency,evidence_reference=uuid.uuid4())
        values.update(changes);return g.funds_action(self.req(user or self.operator),**values)


class CancellationAgreementTests(GovernanceFixture,TestCase):
    def test_buyer_request_requires_every_affected_seller(self):
        request=self.cancel();row=c.Request.objects.get(pk=request['id'])
        self.error(ErrorCode.ORDER_CONSENT_REQUIRED,g.require_cancellation_consents,row)
        one,_=g.decide_cancellation(self.req(self.seller),row.pk,uuid.uuid4(),row.revision,True)
        self.assertEqual(one['accepted_count'],2);self.assertEqual(one['required_count'],3);self.assertFalse(one['all_accepted'])
        row.refresh_from_db();two,_=g.decide_cancellation(self.req(self.second_seller),row.pk,uuid.uuid4(),row.revision,True)
        row.refresh_from_db();g.require_cancellation_consents(row);self.assertTrue(two['all_accepted'])

    def test_rejection_closes_inquiry_without_canceling_native_order(self):
        request=self.cancel();row,changed=g.decide_cancellation(self.req(self.seller),request['id'],uuid.uuid4(),request['revision'],False)
        self.assertTrue(changed);self.assertEqual(row['status'],'REJECTED')
        self.assertNotEqual(OrderPlacement.objects.get(pk=self.order_id).snapshot['status'],'CANCELED')
        self.assertEqual(CancellationConsent.objects.count(),1)

    def test_requester_and_foreign_accounts_cannot_vote_for_counterparty(self):
        request=self.cancel()
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,g.decide_cancellation,self.req(),request['id'],uuid.uuid4(),request['revision'],True)
        self.error(ErrorCode.NOT_FOUND,g.decide_cancellation,self.req(self.other),request['id'],uuid.uuid4(),request['revision'],True)
        self.error(ErrorCode.NOT_FOUND,g.cancellation_inbox,self.req(self.other),self.order_id)

    def test_retry_does_not_add_decisions_and_rechecks_scope(self):
        request=self.cancel();ref=uuid.uuid4()
        first,_=g.decide_cancellation(self.req(self.seller),request['id'],ref,request['revision'],True)
        again,changed=g.decide_cancellation(self.req(self.seller),request['id'],ref,request['revision'],True)
        self.assertFalse(changed);self.assertEqual(first,again)
        self.error(ErrorCode.CONFLICT,g.decide_cancellation,self.req(self.seller),request['id'],ref,request['revision'],False)
        self.store.owner=self.other;self.store.save(update_fields=['owner'])
        self.error(ErrorCode.NOT_FOUND,g.decide_cancellation,self.req(self.seller),request['id'],ref,request['revision'],True)

    def test_audit_error_rolls_back_decision_revision_and_status(self):
        request=self.cancel()
        with patch.object(c,'append',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError):g.decide_cancellation(self.req(self.seller),request['id'],uuid.uuid4(),request['revision'],False)
        self.assertFalse(CancellationConsent.objects.exists());row=c.Request.objects.get(pk=request['id']);self.assertEqual(row.revision,request['revision']);self.assertEqual(row.status,'OPEN')


class ComplaintTests(GovernanceFixture,TestCase):
    def test_counterparty_can_read_but_other_store_cannot(self):
        row,_=self.complaint()
        self.assertEqual(g.complaints(self.req(self.seller),self.order_id)[0]['details'],'Private damage details.')
        self.assertEqual(g.complaints(self.req(self.second_seller),self.order_id),[])
        self.error(ErrorCode.NOT_FOUND,g.complaints,self.req(self.other),self.order_id)
        self.assertEqual(g.complaints(self.req(self.operator),self.order_id,staff=True)[0]['id'],row['id'])

    def test_seller_can_raise_case_and_buyer_can_read(self):
        row,_=self.complaint(self.seller,category='BUYER_OBLIGATION')
        self.assertEqual(g.complaints(self.req(),self.order_id)[0]['id'],row['id'])
        self.error(ErrorCode.NOT_FOUND,self.complaint,self.second_seller)

    def test_sharing_ack_and_quota_required(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.complaint,share_with_counterparty=False)
        self.complaint();self.error(ErrorCode.CONFLICT,self.complaint)

    def test_open_case_holds_only_own_preparation_even_when_gate_disabled(self):
        self.refresh();self.complaint()
        p=copy.deepcopy(settings.POLICY);p['order_governance']['enabled']=False
        with self.settings(POLICY=p):
            self.assertIn('ORDER_COMPLAINT_OPEN',s.detail(self.req(self.seller),self.entitlement.pk)['hold_reasons'])
            self.assertNotIn('ORDER_COMPLAINT_OPEN',s.detail(self.req(self.second_seller),self.second_entitlement.pk)['hold_reasons'])

    def test_case_resolution_needs_dedicated_independent_support(self):
        row,_=self.complaint()
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=1,message='Verified support resolution.')
        self.error(ErrorCode.AUTH_FORBIDDEN,g.close_complaint,self.req(self.admin),**values)
        self.seller.user_permissions.add(Permission.objects.get(codename='manage_order_complaints'));self.seller.role='ADMIN';self.seller.save(update_fields=['role'])
        self.error(ErrorCode.AUTH_FORBIDDEN,g.close_complaint,self.req(self.seller),**values)
        done,_=g.close_complaint(self.req(self.operator),**values);self.assertEqual(done['status'],'RESOLVED')
        self.assertFalse(OrderFunds.objects.exists())

    def test_withdrawal_only_by_requester_and_retry_keeps_terminal_state(self):
        ref=uuid.uuid4();row,_=self.complaint(client_reference=ref)
        self.error(ErrorCode.AUTH_FORBIDDEN,g.close_complaint,self.req(self.seller),row['id'],uuid.uuid4(),1,'Withdraw.',withdraw=True)
        done,_=g.close_complaint(self.req(),row['id'],uuid.uuid4(),1,'Withdraw.',withdraw=True)
        replay,changed=self.complaint(client_reference=ref);self.assertFalse(changed);self.assertEqual(replay['status'],'WITHDRAWN')

    def test_case_audit_failure_rolls_back_payout_hold_and_case(self):
        row=self.create_funds();row.status='RELEASE_READY';row.save(update_fields=['status'])
        with patch.object(g,'append',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError):self.complaint()
        self.assertFalse(OrderComplaint.objects.exists());row.refresh_from_db();self.assertEqual(row.status,'RELEASE_READY')

    def test_graphql_csrf_and_ownership(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        query='mutation($id:ID!,$ref:UUID!){openMyOrderComplaint(entitlementId:$id,clientReference:$ref,category:"DAMAGED",details:"Missing corner.",shareWithCounterparty:true){ok complaint{id revision} errors{code}}}'
        payload=dict(query=query,variables={'id':str(self.entitlement.pk),'ref':str(uuid.uuid4())})
        self.assertEqual(client.post('/graphql/',data=json.dumps(payload),content_type='application/json').status_code,403)
        token=client.get('/auth/csrf/').json()['csrfToken']
        answer=client.post('/graphql/',data=json.dumps(payload),content_type='application/json',HTTP_X_CSRFTOKEN=token).json()
        self.assertTrue(answer['data']['openMyOrderComplaint']['ok'])


class FundsTests(GovernanceFixture,TestCase):
    def test_payment_is_required_before_seller_accepts_order(self):
        self.create_funds();row=self.refresh();self.assertIn('PAYMENT_HOLD_REQUIRED',row['hold_reasons'])
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.advance,row,'ACCEPTED')
        held,_=self.action('RECORD_HELD');self.assertEqual(held['status'],'HELD');self.assertFalse(held['psp_hold_verified'])
        accepted,_=self.advance(self.refresh(),'ACCEPTED');self.assertEqual(accepted['display_status'],'CONFIRMED_PREPARING')

    def test_staff_permission_ack_and_exact_amount_are_required(self):
        self.create_funds()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.action,'RECORD_HELD',user=self.admin)
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.action,'RECORD_HELD',operations_confirmed=False)
        self.error(ErrorCode.CONFLICT,self.action,'RECORD_HELD',amount='1')
        self.error(ErrorCode.VALIDATION_INVALID,self.action,'RECORD_HELD',evidence_reference='not-a-uuid')
        self.assertFalse(OrderGovernanceEvent.objects.exists())

    def test_seller_cannot_read_grand_total_or_admin_evidence(self):
        self.create_funds();self.action('RECORD_HELD')
        row=g.funds(self.req(self.seller),self.order_id);self.assertIsNone(row['amount']);self.assertEqual(row['instructions'],'')
        self.assertEqual(g.funds(self.req(),self.order_id)['amount'],OrderFunds.objects.get().amount)
        self.error(ErrorCode.NOT_FOUND,g.funds,self.req(self.other),self.order_id)
        self.assertNotIn('evidence_reference',row)

    def test_buyer_and_seller_cannot_self_record_money(self):
        self.create_funds()
        self.user.role='ADMIN';self.user.save(update_fields=['role']);self.user.user_permissions.add(Permission.objects.get(codename='manage_held_order_funds'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.action,'RECORD_HELD',user=self.user)

    def test_open_complaint_revokes_release_authorization_and_blocks_payout(self):
        row=self.create_funds();row.status='RELEASE_READY';row.recorded_by=self.operator;row.save()
        self.complaint();row.refresh_from_db();self.assertEqual(row.status,'HELD');self.assertEqual(row.revision,2)
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'RECORD_PAYOUT',user=self.corrector)

    def test_incomplete_delivery_cannot_complete_buyer_obligations_or_release(self):
        self.create_funds();self.action('RECORD_HELD')
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'BUYER_COMPLETE',user=self.user)
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'AUTHORIZE_RELEASE')

    def test_canceled_order_after_authorization_blocks_payout(self):
        row=self.create_funds();row.status='RELEASE_READY';row.recorded_by=self.operator;row.save()
        self.value['status']='CANCELED'
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'RECORD_PAYOUT',user=self.corrector)
        row.refresh_from_db();self.assertEqual(row.status,'RELEASE_READY')

    def test_native_amount_change_before_held_record_is_rejected(self):
        self.create_funds();self.value['total']['gross']['amount']='1'
        self.error(ErrorCode.CONFLICT,self.action,'RECORD_HELD')
        self.assertEqual(OrderFunds.objects.get().status,'AWAITING_PAYMENT')

    def test_retry_is_not_a_second_money_record_and_audit_failure_rolls_back(self):
        self.create_funds();ref=uuid.uuid4();proof=uuid.uuid4()
        first,_=self.action('RECORD_HELD',client_reference=ref,evidence_reference=proof)
        again,changed=self.action('RECORD_HELD',client_reference=ref,evidence_reference=proof,expected_revision=1)
        self.assertFalse(changed);self.assertEqual(first,again);self.assertEqual(OrderGovernanceEvent.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.action,'RECORD_HELD',client_reference=ref)

    def test_fund_audit_error_rolls_back_record_and_actor(self):
        self.create_funds()
        with patch.object(g,'append',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError):self.action('RECORD_HELD')
        row=OrderFunds.objects.get();self.assertEqual(row.status,'AWAITING_PAYMENT');self.assertIsNone(row.recorded_by)

    def test_handover_requires_tracking_fee_and_currency(self):
        row=self.ready()
        self.error(ErrorCode.VALIDATION_INVALID,self.advance,row,'HANDED_OVER',shipping_fee=None)
        self.error(ErrorCode.VALIDATION_REQUIRED,self.advance,row,'HANDED_OVER',tracking_number='')
        self.error(ErrorCode.VALIDATION_INVALID,self.advance,row,'HANDED_OVER',shipping_currency='USD')
        done,_=self.advance(row,'HANDED_OVER',shipping_fee='25000')
        self.assertEqual(str(done['shipping_fee']),'25000');self.assertEqual(done['display_status'],'HANDED_TO_CARRIER')
        self.assertEqual(s.buyer_progress(self.req(),self.order_id)[0]['shipping_fee'],done['shipping_fee'])


class MandatoryExecutionConsentTests(CancellationExecutionFixture,TestCase):
    def test_native_write_is_blocked_without_counterparty_agreement(self):
        CancellationConsent.objects.all().delete()
        self.error(ErrorCode.ORDER_CONSENT_REQUIRED,self.run_execution)
        self.assertEqual(self.cancel_count,0)


class HeldPlacementFixture(OrderFixture):
    def setUp(self):
        super().setUp();p=copy.deepcopy(settings.POLICY);p['order_governance']['held_transfer_enabled']=True
        self.enterContext(self.settings(POLICY=p));self.held_native_calls=0
        from apps.stores.models import Store
        from apps.catalog.models import ManagedProduct
        self.seller=User.objects.create_user('held_seller','held@example.test',None,role='SELLER',display_name='Held seller')
        self.store=Store.objects.create(owner=self.seller,name='Held Store',slug='held-store')
        ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Card',slug='held-card',sku='HELD',price=100,product_type_id='type',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id);row['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}}
        return row

    def native(self,document,variables):
        held=orders.CREATE.replace('value:"COD"','value:"HELD_TRANSFER"')
        if document==held:
            self.held_native_calls+=1
            self.assertEqual(OrderPlacement.objects.get().payment_method,'HELD_TRANSFER')
            self.assertEqual(OrderFunds.objects.get().status,'AWAITING_PAYMENT')
            return super().native(orders.CREATE,variables)
        return super().native(document,variables)

class HeldPlacementTests(HeldPlacementFixture,TestCase):

    def test_held_transfer_intent_commits_before_one_native_create(self):
        values=self.values();result=orders.place(self.req(),payment_method='HELD_TRANSFER',**values)
        self.assertEqual(result['status'],'CREATED');self.assertEqual(result['payment_method'],'HELD_TRANSFER')
        self.assertEqual(self.held_native_calls,1);self.assertEqual(OrderFunds.objects.get().status,'AWAITING_PAYMENT')
        orders.place(self.req(),payment_method='HELD_TRANSFER',**values);self.assertEqual(self.held_native_calls,1)
        self.error(ErrorCode.CONFLICT,orders.place,self.req(),**values)

    def test_gate_does_not_allow_fake_success_or_precreate_funds(self):
        p=copy.deepcopy(settings.POLICY);p['order_governance']['held_transfer_enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,orders.place,self.req(),payment_method='HELD_TRANSFER',**self.values())
        self.assertFalse(OrderFunds.objects.exists());self.assertEqual(self.create_count,0)


class SettlementLifecycleTests(HeldPlacementFixture,TestCase):
    def setUp(self):
        super().setUp()
        p=copy.deepcopy(settings.POLICY);p['manual_operations']['enabled']=True;p['demo_shipping']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.order_id=orders.place(self.req(),payment_method='HELD_TRANSFER',**self.values())['id']
        self.entitlement=OrderSellerEntitlement.objects.get(placement_id=self.order_id)
        self.operator=User.objects.create_user('settlement_recorder','recorder@example.test',None,role='ADMIN',display_name='Settlement operator')
        self.corrector=User.objects.create_user('settlement_reviewer','reviewer@example.test',None,role='ADMIN',display_name='Settlement operator')
        for user in (self.operator,self.corrector):
            user.user_permissions.add(*Permission.objects.filter(codename__in=['manage_held_order_funds','manage_manual_shipments','manage_order_cancellations','manage_order_complaints']))
        self.action('RECORD_HELD')

    def action(self,action,user=None,**changes):
        row=OrderFunds.objects.get(placement_id=self.order_id)
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),expected_revision=row.revision,action=action,operations_confirmed=True)
        if action not in ('BUYER_COMPLETE','SELLER_COMPLETE'):values.update(amount=row.amount,currency=row.currency,evidence_reference=uuid.uuid4())
        values.update(changes);return g.funds_action(self.req(user or self.operator),**values)

    def deliver(self):
        from apps.commerce import demo_shipping
        from django.utils import timezone
        row=s.refresh(self.req(self.seller),self.entitlement.pk,mode='MANUAL')
        for state in ('ACCEPTED','PACKING','READY_FOR_HANDOVER','HANDED_OVER'):
            values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],expected_snapshot_revision=row['snapshot_revision'],status=state,demo_accepted=True,mode='MANUAL')
            if state=='HANDED_OVER':values.update(carrier='Verified handover carrier',tracking_number='TRACK-EXACT-1',shipping_fee='10000',shipping_currency='VND',evidence_reference=uuid.uuid4())
            row,_=s.advance(self.req(self.seller),**values)
        shipment=row['shipment_id']
        revision=1
        for state in ('IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED'):
            record,_=demo_shipping.update(self.req(self.operator),shipment,uuid.uuid4(),revision,state,occurred_at=timezone.now(),mode='MANUAL',operations_confirmed=True,evidence_reference=uuid.uuid4())
            revision=record['revision']

    def test_full_manual_custody_completion_and_second_operator_payout(self):
        self.deliver()
        self.action('SELLER_COMPLETE',user=self.seller)
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'AUTHORIZE_RELEASE')
        self.action('BUYER_COMPLETE',user=self.user)
        row,_=self.action('AUTHORIZE_RELEASE');self.assertEqual(row['status'],'RELEASE_READY')
        self.error(ErrorCode.AUTH_FORBIDDEN,self.action,'RECORD_PAYOUT')
        row,_=self.action('RECORD_PAYOUT',user=self.corrector);self.assertEqual(row['status'],'PAID_OUT')
        self.assertFalse(row['bank_transfer_performed']);self.assertFalse(row['psp_hold_verified'])
        order=OrderPlacement.objects.get(pk=self.order_id);self.assertFalse(order.snapshot['is_paid'])
        self.assertEqual(self.held_native_calls,1)
        owner=g.funds_history(self.req(),self.order_id)
        staff=g.funds_history(self.req(self.operator),self.order_id,staff=True)
        self.assertTrue(all(e['evidence_reference'] is None for e in owner))
        self.assertTrue(any(e['evidence_reference'] is not None for e in staff))

    def test_mutual_cancellation_native_observation_and_second_operator_refund(self):
        from datetime import timedelta
        from django.core.management import call_command
        from django.utils import timezone
        value=self.native_orders[self.checkout_id]
        request,_=c.open_request(self.req(),self.order_id,uuid.uuid4(),parse_datetime(value['updatedAt']),'CHANGED_MIND')
        request,_=g.decide_cancellation(self.req(self.seller),request['id'],uuid.uuid4(),request['revision'],True)
        request,_=c.review(self.req(self.operator),request['id'],uuid.uuid4(),request['revision'],'AWAITING_NATIVE_CANCELLATION','Mutual cancellation checked.')
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'AUTHORIZE_REFUND')
        value['status']='CANCELED';value['updatedAt']=timezone.now().isoformat()
        c.observe(self.req(self.operator),request['id'],staff=True)
        c.Request.objects.filter(pk=request['id']).update(closed_at=timezone.now()-timedelta(days=10000))
        call_command('prune_order_cancellations',verbosity=0)
        self.assertTrue(c.Request.objects.filter(pk=request['id']).exists())
        row,_=self.action('AUTHORIZE_REFUND');self.assertEqual(row['status'],'REFUND_READY')
        self.error(ErrorCode.AUTH_FORBIDDEN,self.action,'RECORD_REFUND')
        row,_=self.action('RECORD_REFUND',user=self.corrector);self.assertEqual(row['status'],'REFUNDED')

    def test_new_complaint_after_release_authorization_prevents_disposition(self):
        self.deliver();self.action('SELLER_COMPLETE',user=self.seller);self.action('BUYER_COMPLETE',user=self.user)
        self.action('AUTHORIZE_RELEASE')
        complaint,_=g.open_complaint(self.req(),self.entitlement.pk,uuid.uuid4(),'DAMAGED','Corner damage after inspection.',True)
        self.error(ErrorCode.ORDER_GOVERNANCE_STATE,self.action,'RECORD_PAYOUT',user=self.corrector)
        reply,_=g.message_complaint(self.req(self.seller),complaint['id'],uuid.uuid4(),complaint['revision'],'Please send the package photos to support.',True)
        messages=g.complaint_messages(self.req(),complaint['id'])
        self.assertEqual(messages[0]['message'],'Please send the package photos to support.')
        self.assertEqual(messages[0]['actor_kind'],'SELLER');self.assertIsNone(messages[0]['evidence_reference'])
        self.error(ErrorCode.NOT_FOUND,g.complaint_messages,self.req(self.other),complaint['id'])
        self.error(ErrorCode.CONFLICT,g.close_complaint,self.req(self.corrector),complaint['id'],uuid.uuid4(),complaint['revision'],'Resolved.')
        g.close_complaint(self.req(self.corrector),complaint['id'],uuid.uuid4(),reply['revision'],'Resolved with both parties.')
        self.assertEqual(OrderFunds.objects.get().status,'HELD')


class InquirySharingTests(GovernanceFixture,TestCase):
    def test_private_legacy_request_message_is_not_broadcast_to_counterparties(self):
        row=self.cancel(message='Private account discussion for support only.')
        seller=g.cancellation_inbox(self.req(self.seller),self.order_id)[0]
        self.assertEqual(seller['message'],'')
        self.assertEqual(g.cancellation_inbox(self.req(),self.order_id)[0]['message'],'Private account discussion for support only.')

    def test_shared_cancellation_message_requires_explicit_sharing_consent(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.cancel,counterparty_message='Please agree to cancellation.')
        row=self.cancel(counterparty_message='Please agree to cancellation.',share_with_counterparties=True,message='Private account context.')
        seller=g.cancellation_inbox(self.req(self.seller),self.order_id)[0]
        self.assertEqual(seller['message'],'Please agree to cancellation.');self.assertNotIn('Private account context.',str(seller))

    def test_participant_handles_exist_before_preparation_and_are_scoped(self):
        own=g.participants(self.req(),self.order_id)
        self.assertEqual({r['id'] for r in own},{self.entitlement.pk,self.second_entitlement.pk})
        self.assertEqual([r['id'] for r in g.participants(self.req(self.seller),self.order_id)],[self.entitlement.pk])
        self.error(ErrorCode.NOT_FOUND,g.participants,self.req(self.other),self.order_id)

    def test_same_price_variant_replacement_blocks_held_record(self):
        self.create_funds();self.value['lines'][0]['variant']['id']='replacement'
        self.error(ErrorCode.SELLER_ORDER_MAPPING_CHANGED,self.action,'RECORD_HELD')
        self.assertEqual(OrderFunds.objects.get().status,'AWAITING_PAYMENT')
