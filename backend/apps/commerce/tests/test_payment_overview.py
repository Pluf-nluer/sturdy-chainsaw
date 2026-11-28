# SPDX-License-Identifier: AGPL-3.0-only
"""Private source-separated payment facts, stale observations and explicit read-only refresh."""
import copy
import json
import os
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, Client
from django.utils import timezone
from apps.core.policy import load_policy
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.commerce import payment_overview as p, orders
from apps.commerce.models import OrderPlacement, OrderReceiptConfirmation, CodCollection, CodCollectionEvent, SandboxPayment
from .test_orders import OrderFixture


class PaymentOverviewTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        policy=copy.deepcopy(settings.POLICY);policy['payment_overview']['enabled']=True
        policy['cod_collections']['enabled']=True;policy['vnpay_sandbox']['enabled']=True
        self.enterContext(self.settings(POLICY=policy,VNPAY_SANDBOX_TMN_CODE='TESTCODE',VNPAY_SANDBOX_HASH_SECRET='local-overview-sandbox-secret'))
        self.id=self.place()['id'];self.value=self.native_orders[self.checkout_id]

    def view(self,user=None):return p.get(self.req(user),self.id)

    def cash(self,status='RECORDED',**changes):
        order=OrderPlacement.objects.get(pk=self.id)
        receipt=OrderReceiptConfirmation.objects.create(placement=order,confirmed_by=self.user,client_reference=uuid.uuid4(),delivery_revision=1,delivery_digest='0'*64,snapshot={})
        values=dict(placement=order,receipt=receipt,status=status,revision=1,amount=order.expected_total,currency=order.currency,
            collected_at=timezone.now(),recorded_by=self.other,evidence_reference=uuid.uuid4(),native_updated_at=timezone.now(),
            message='Private cash message.',voided_at=timezone.now() if status=='VOIDED' else None)
        return CodCollection.objects.create(**{**values,**changes})

    def attempt(self,status='PENDING',**changes):
        values=dict(placement_id=self.id,user=self.user,client_reference=uuid.uuid4(),digest='0'*64,reference=uuid.uuid4().hex,
            merchant_code='TESTCODE',amount=Decimal('200'),expires_at=timezone.now()+timedelta(minutes=10),
            status=status,payment_url='https://private.invalid/signed-secret',bank_code='PRIVATEBANK',transaction_number='12345678')
        return SandboxPayment.objects.create(**{**values,**changes})

    def change_snapshot(self,**changes):
        order=OrderPlacement.objects.get(pk=self.id);snapshot=copy.deepcopy(order.snapshot);snapshot.update(changes)
        OrderPlacement.objects.filter(pk=self.id).update(snapshot=snapshot)

    def test_unpaid_native_and_missing_cash_are_distinct_source_facts(self):
        before=len(self.calls);view=self.view()
        self.assertEqual(view['native']['availability'],'AVAILABLE');self.assertFalse(view['native']['is_paid'])
        self.assertEqual(view['native']['charge_status'],'NONE');self.assertEqual(view['cod_cash']['status'],'NOT_RECORDED')
        self.assertEqual(view['vnpay_sandbox']['attempt_count'],0);self.assertTrue(view['vnpay_sandbox']['is_demo'])
        self.assertFalse(view['requires_review']);self.assertFalse(view['refresh_recommended']);self.assertEqual(len(self.calls),before)

    def test_sandbox_success_never_becomes_native_paid_or_combined_balance(self):
        self.attempt('SUCCEEDED');view=self.view()
        self.assertEqual(view['vnpay_sandbox']['succeeded_count'],1);self.assertFalse(view['native']['is_paid'])
        self.assertEqual(view['native']['total_charged']['amount'],'0');self.assertEqual(view['cod_cash']['status'],'NOT_RECORDED')
        for invented in ('balance_due','total_paid','effective_paid','is_paid'):
            self.assertNotIn(invented,view)
        self.assertFalse(view['requires_review']);self.assertEqual(CodCollection.objects.count(),0)

    def test_cash_record_is_visible_without_overwriting_native_unpaid(self):
        row=self.cash();view=self.view()
        self.assertEqual(view['cod_cash']['id'],row.pk);self.assertEqual(view['cod_cash']['status'],'RECORDED')
        self.assertFalse(view['native']['is_paid']);self.assertFalse(view['cod_cash']['is_demo'])
        self.assertFalse(view['requires_review']);self.assertEqual(CodCollectionEvent.objects.count(),0)

    def test_cash_and_native_observations_flag_review_without_claiming_double_charge(self):
        self.cash();self.change_snapshot(is_paid=True,charge_status='FULL',total_charged={'amount':'200','currency':'VND'})
        view=self.view();self.assertTrue(view['requires_review']);self.assertIn('CASH_AND_NATIVE_PAYMENT_OBSERVED',view['review_reasons'])
        self.assertEqual(CodCollection.objects.get().status,'RECORDED');self.assertEqual(CodCollectionEvent.objects.count(),0)

    def test_cash_correction_is_not_refund_or_native_payment(self):
        self.cash('VOIDED');view=self.view()
        self.assertEqual(view['cod_cash']['status'],'VOIDED');self.assertIsNotNone(view['cod_cash']['voided_at'])
        self.assertFalse(view['native']['is_paid']);self.assertFalse(view['requires_review'])

    def test_closed_or_returned_order_with_cash_needs_review(self):
        self.cash()
        for state in ('CANCELED','RETURNED','PARTIALLY_RETURNED','EXPIRED'):
            with self.subTest(state=state):
                self.change_snapshot(status=state)
                self.assertIn('CASH_RECORD_FOR_CLOSED_OR_RETURNED_ORDER',self.view()['review_reasons'])

    def test_changed_native_total_is_not_a_new_balance(self):
        order=OrderPlacement.objects.get(pk=self.id);total=copy.deepcopy(order.snapshot['total'])
        total['gross']['amount']=str(order.expected_total+1);self.change_snapshot(total=total)
        view=self.view();self.assertIn('ORDER_TOTAL_CHANGED',view['review_reasons'])
        self.assertEqual(Decimal(view['original_total']['amount']),order.expected_total)

    def test_cash_amount_disagreement_is_flagged(self):
        self.cash(amount=1);self.assertIn('CASH_AMOUNT_REQUIRES_REVIEW',self.view()['review_reasons'])

    def test_placement_review_state_remains_visible(self):
        OrderPlacement.objects.filter(pk=self.id).update(state='CREATED_REVIEW_REQUIRED')
        self.assertIn('ORDER_PLACEMENT_REQUIRES_REVIEW',self.view()['review_reasons'])

    def test_stale_uses_observation_time_not_upstream_modification_time(self):
        OrderPlacement.objects.filter(pk=self.id).update(observed_at=timezone.now()-timedelta(days=1))
        view=self.view();self.assertEqual(view['native']['availability'],'STALE');self.assertTrue(view['refresh_recommended'])
        self.assertIn('NATIVE_SNAPSHOT_STALE',view['attention_reasons'])
        self.assertFalse(view['native']['is_paid'])

    def test_invalid_native_component_does_not_erase_valid_cash_or_sandbox(self):
        self.cash();self.attempt('FAILED');self.change_snapshot(total_charged={'amount':'1e999999999','currency':'VND'})
        view=self.view();self.assertEqual(view['native']['availability'],'INVALID_DATA');self.assertNotIn('is_paid',view['native'])
        self.assertEqual(view['cod_cash']['status'],'RECORDED');self.assertEqual(view['vnpay_sandbox']['failed_count'],1)
        self.assertTrue(view['refresh_recommended']);self.assertIn('NATIVE_DATA_UNAVAILABLE',view['attention_reasons'])

    def test_unknown_native_charge_status_and_future_observation_fail_closed(self):
        self.change_snapshot(charge_status='UNSUPPORTED')
        self.assertEqual(self.view()['native']['availability'],'INVALID_DATA')
        self.change_snapshot(charge_status='NONE');OrderPlacement.objects.filter(pk=self.id).update(observed_at=timezone.now()+timedelta(days=1))
        self.assertEqual(self.view()['native']['availability'],'INVALID_DATA')

    def test_disabled_sources_are_not_reported_as_empty_or_unpaid(self):
        self.cash();self.attempt('SUCCEEDED');policy=copy.deepcopy(settings.POLICY)
        policy['cod_collections']['enabled']=False;policy['vnpay_sandbox']['enabled']=False
        with self.settings(POLICY=policy):view=self.view()
        self.assertEqual(view['cod_cash']['availability'],'DISABLED');self.assertNotIn('status',view['cod_cash'])
        self.assertEqual(view['vnpay_sandbox']['availability'],'DISABLED');self.assertNotIn('attempt_count',view['vnpay_sandbox'])

    def test_sandbox_missing_credentials_does_not_claim_no_attempts(self):
        self.attempt('SUCCEEDED')
        with self.settings(VNPAY_SANDBOX_HASH_SECRET=''):
            view=self.view();self.assertEqual(view['vnpay_sandbox']['availability'],'UNCONFIGURED')
        self.assertNotIn('attempt_count',view['vnpay_sandbox']);self.assertEqual(view['native']['availability'],'AVAILABLE')

    def test_expired_pending_and_latest_are_metadata_not_mutations(self):
        row=self.attempt('PENDING');SandboxPayment.objects.filter(pk=row.pk).update(created_at=timezone.now()-timedelta(hours=2),expires_at=timezone.now()-timedelta(hours=1))
        self.attempt('FAILED');self.attempt('REVIEW_REQUIRED')
        view=self.view()['vnpay_sandbox']
        self.assertEqual(view['attempt_count'],3);self.assertEqual(view['expired_pending_count'],1)
        self.assertEqual(view['latest_status'],'REVIEW_REQUIRED');self.assertEqual(SandboxPayment.objects.get(pk=row.pk).status,'PENDING')

    def test_scan_limit_does_not_return_partial_financial_counts(self):
        self.attempt('SUCCEEDED');self.attempt('FAILED');policy=copy.deepcopy(settings.POLICY);policy['payment_overview']['max_sandbox_attempts']=1
        with self.settings(POLICY=policy):view=self.view()
        self.assertEqual(view['vnpay_sandbox']['availability'],'SCAN_LIMIT');self.assertNotIn('attempt_count',view['vnpay_sandbox'])
        self.assertEqual(view['native']['availability'],'AVAILABLE')

    def test_private_source_evidence_urls_contacts_and_native_ids_never_appear(self):
        row=self.cash();self.attempt('SUCCEEDED');view=str(self.view())
        for secret in (str(row.evidence_reference),'Private cash message.','PRIVATEBANK','12345678','signed-secret',self.user.email,self.checkout_id,self.value['id'],'payment_url','recorded_by_id','receipt_id'):
            self.assertNotIn(secret,view)

    def test_wrong_owner_admin_and_seller_are_not_given_implicit_access(self):
        before=len(self.calls)
        for role in ('CUSTOMER','SELLER','ADMIN'):
            self.other.role=role;self.other.save(update_fields=['role'])
            self.error(ErrorCode.NOT_FOUND,self.view,self.other)
            self.error(ErrorCode.NOT_FOUND,p.refresh,self.req(self.other),self.id)
        self.assertEqual(len(self.calls),before)

    def test_anonymous_inactive_pending_and_disabled_gates(self):
        self.error(ErrorCode.AUTH_REQUIRED,p.get,self.req(AnonymousUser()),self.id)
        self.user.is_active=False;self.user.save(update_fields=['is_active'])
        self.error(ErrorCode.AUTH_REQUIRED,self.view)
        self.user.is_active=True;self.user.save(update_fields=['is_active'])
        policy=copy.deepcopy(settings.POLICY);policy['payment_overview']['enabled']=False
        with self.settings(POLICY=policy):self.error(ErrorCode.FEATURE_DISABLED,self.view)
        policy['payment_overview']['enabled']=True;policy['orders']['history_enabled']=False
        with self.settings(POLICY=policy):self.error(ErrorCode.FEATURE_DISABLED,self.view)
        OrderPlacement.objects.filter(pk=self.id).update(state='UNKNOWN')
        self.error(ErrorCode.NOT_FOUND,self.view)

    def test_explicit_refresh_is_native_read_only_and_does_not_change_other_sources(self):
        row=self.cash();attempt=self.attempt('SUCCEEDED');before=len(self.calls)
        OrderPlacement.objects.filter(pk=self.id).update(observed_at=timezone.now()-timedelta(days=1))
        self.value.update(isPaid=True,chargeStatus='FULL',totalCharged={'amount':self.values()['expected_total'],'currency':'VND'},updatedAt=timezone.now().isoformat())
        view=p.refresh(self.req(),self.id)
        self.assertTrue(view['native']['is_paid']);self.assertEqual(self.calls[before:][0][0],orders.READ)
        self.assertEqual(view['native']['availability'],'AVAILABLE');self.assertFalse(view['refresh_recommended'])
        self.assertEqual(len(self.calls)-before,1);self.assertEqual(CodCollection.objects.get(pk=row.pk).status,'RECORDED')
        self.assertEqual(SandboxPayment.objects.get(pk=attempt.pk).status,'SUCCEEDED');self.assertEqual(CodCollectionEvent.objects.count(),0)

    def test_refresh_failure_and_wrong_binding_preserve_last_observation(self):
        old=OrderPlacement.objects.get(pk=self.id).snapshot
        with patch('apps.commerce.order_client.query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,p.refresh,self.req(),self.id)
        self.value['checkoutId']='foreign-checkout';self.error(ErrorCode.PROVIDER_UNAVAILABLE,p.refresh,self.req(),self.id)
        self.assertEqual(OrderPlacement.objects.get(pk=self.id).snapshot,old)

    def test_refresh_rechecks_gate_before_caching(self):
        original=self.provider.side_effect
        def changed(document,variables):
            result=original(document,variables)
            settings.POLICY['payment_overview']['enabled']=False
            return result
        self.provider.side_effect=changed
        old=OrderPlacement.objects.get(pk=self.id).observed_at
        self.error(ErrorCode.FEATURE_DISABLED,p.refresh,self.req(),self.id)
        self.assertEqual(OrderPlacement.objects.get(pk=self.id).observed_at,old)

    def test_graphql_query_and_refresh_contract(self):
        result=schema.execute('{myOrderPaymentOverview(orderId:"'+str(self.id)+'"){source native{availability isPaid} codCash{availability status} vnpaySandbox{isDemo attemptCount}}}',context_value=self.req())
        self.assertIsNone(result.errors);self.assertFalse(result.data['myOrderPaymentOverview']['native']['isPaid'])
        result=schema.execute('mutation{refreshMyOrderPaymentOverview(orderId:"'+str(self.id)+'"){ok overview{orderId} errors{code}}}',context_value=self.req())
        self.assertIsNone(result.errors);self.assertTrue(result.data['refreshMyOrderPaymentOverview']['ok'])

    def test_owner_graphql_type_has_no_staff_fields(self):
        result=schema.execute('{myOrderPaymentOverview(orderId:"'+str(self.id)+'"){codCash{evidenceReference}}}',context_value=self.req())
        self.assertTrue(result.errors);self.assertIn('Cannot query field',str(result.errors[0]))

    def test_http_refresh_requires_csrf(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        response=client.post('/graphql/',data=json.dumps({'query':'mutation{refreshMyOrderPaymentOverview(orderId:"'+str(self.id)+'"){ok}}'}),content_type='application/json')
        self.assertEqual(response.status_code,403)

    def test_policy_bounds(self):
        for key,value in dict(POLICY_PAYMENT_OVERVIEW_MAX_SNAPSHOT_AGE_SECONDS='0',POLICY_PAYMENT_OVERVIEW_MAX_SANDBOX_ATTEMPTS='101').items():
            with patch.dict(os.environ,{key:value}),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_invalid_cash_currency_does_not_fabricate_a_cash_balance(self):
        self.cash(currency='USD');view=self.view()
        self.assertEqual(view['cod_cash']['availability'],'INVALID_DATA');self.assertNotIn('amount',view['cod_cash'])
        self.assertIn('CASH_DATA_UNAVAILABLE',view['attention_reasons']);self.assertEqual(view['native']['availability'],'AVAILABLE')

    def test_invalid_sandbox_timestamps_do_not_return_partial_counts(self):
        row=self.attempt('SUCCEEDED')
        SandboxPayment.objects.filter(pk=row.pk).update(expires_at=timezone.now()-timedelta(days=1))
        view=self.view();self.assertEqual(view['vnpay_sandbox']['availability'],'INVALID_DATA')
        self.assertNotIn('succeeded_count',view['vnpay_sandbox']);self.assertIn('SANDBOX_DATA_UNAVAILABLE',view['attention_reasons'])

    def test_sandbox_scan_bound_counts_lifetime_attempts_not_active_only(self):
        for state in ('FAILED','FAILED','SUCCEEDED'):self.attempt(state)
        policy=copy.deepcopy(settings.POLICY);policy['payment_overview']['max_sandbox_attempts']=2
        with self.settings(POLICY=policy):self.assertEqual(self.view()['vnpay_sandbox']['availability'],'SCAN_LIMIT')

    def test_manual_write_gate_does_not_hide_actual_cash_history(self):
        self.cash();policy=copy.deepcopy(settings.POLICY);policy['manual_operations']['enabled']=False
        with self.settings(POLICY=policy):self.assertEqual(self.view()['cod_cash']['status'],'RECORDED')
