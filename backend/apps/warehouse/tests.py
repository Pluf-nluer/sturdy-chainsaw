# SPDX-License-Identifier: AGPL-3.0-only
"""Actual custody, frozen fee consent, owner privacy and terminal release protections."""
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
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from apps.grading import test_manual_results as fixture, test_results as legacy
from apps.grading.models import Submission, GradingResult
from . import services as s
from .models import Holding, Extension, StorageEvent


class StorageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.ManualResultTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='warehouse',codename__in=['view_storage','manage_storage']))
    req=fixture.ManualResultTests.req
    raw=fixture.ManualResultTests.raw
    confirm_intake=fixture.ManualResultTests.confirm_intake
    proof=fixture.ManualResultTests.proof
    dispatch_values=fixture.ManualResultTests.dispatch_values
    dispatch=fixture.ManualResultTests.dispatch
    error=fixture.ManualResultTests.error
    input=fixture.ManualResultTests.input
    record=fixture.ManualResultTests.record
    decide=fixture.ManualResultTests.decide

    def setUp(self):
        fixture.ManualResultTests.setUp(self)
        settings.POLICY['manual_operations']['enabled']=True
        settings.POLICY['warehouse'].update(enabled=True,initial_days=30,free_days=5,daily_fee_usd='1.25')
        self.result,_=self.record();self.decide(self.result,requested_action='HOLD')

    def create(self,**changes):
        offer=s.offer(self.req(self.owner),self.id)
        values=dict(submission_id=self.id,client_reference=uuid.uuid4(),expected_submission_revision=offer['submission_revision'],terms_digest=offer['terms_digest'],operations_confirmed=True)
        values.update(changes);return s.create(self.req(self.owner),**values)

    def change(self,row,action,staff=False,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=Holding.objects.get(pk=row['id']).revision,action=action,operations_confirmed=True,staff=staff)
        if staff:values.update(observed_at=timezone.now(),message='Actual custody checked.',internal_note='Private operator note.',evidence_reference=uuid.uuid4())
        if action=='RECEIVE':values['internal_location']='Private vault shelf A1'
        values.update(changes);return s.change(self.req(self.operator if staff else self.owner),**values)

    def stored(self):
        row,_=self.create();return self.change(row,'RECEIVE',True)[0]

    def extend(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=Holding.objects.get(pk=row['id']).revision,days=10,accepted_fee='12.50',operations_confirmed=True)
        values.update(changes);return s.extend(self.req(self.owner),**values)

    def review(self,row,staff=True,**changes):
        pending=Extension.objects.get(holding_id=row['id'],status='PENDING')
        values=dict(id=row['id'],extension_id=pending.pk,client_reference=uuid.uuid4(),expected_revision=Holding.objects.get(pk=row['id']).revision,expected_extension_revision=1,decision='APPROVED' if staff else 'WITHDRAWN',operations_confirmed=True,staff=staff)
        if staff:values.update(message='Extension terms checked.',evidence_reference=uuid.uuid4())
        values.update(changes);return s.review_extension(self.req(self.operator if staff else self.owner),**values)

    def released(self):
        row=self.stored();self.change(row,'REQUEST_WITHDRAWAL');self.change(row,'READY_FOR_RELEASE',True)
        self.change(row,'HAND_OVER',True);return self.change(row,'CONFIRM_RELEASE')[0]

    def test_actual_storage_through_release_with_frozen_agreed_fees(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            row,_=self.create();self.assertEqual(row['agreed_fee_total'],'0.00');self.assertIsNone(row['stored_at'])
            row,_=self.change(row,'RECEIVE',True);self.assertEqual(row['agreed_fee_total'],'31.25')
            self.change(row,'REQUEST_WITHDRAWAL');self.change(row,'READY_FOR_RELEASE',True);row,_=self.change(row,'HAND_OVER',True)
            self.assertEqual(row['status'],'HANDED_OVER');self.assertIsNone(row['closed_at'])
            row,_=self.change(row,'CONFIRM_RELEASE')
        self.assertEqual(row['status'],'RELEASED');self.assertFalse(row['is_demo']);self.assertFalse(row['payment_collected'])
        self.assertFalse(row['automatic_overdue_fee']);self.assertEqual(row['agreed_fee_total'],'31.25');self.assertIsNotNone(row['private_expires_at'])
        self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_CONFIRMED')

    def test_offer_and_private_details_do_not_create_custody(self):
        before=Submission.objects.get(pk=self.id).revision;value=s.offer(self.req(self.owner),self.id)
        self.assertEqual(value['contract']['fee_basis'],'PER_HOLDING_DAY');self.assertEqual(value['contract']['initial_fee'],'31.25');self.assertFalse(Holding.objects.exists())
        self.assertEqual(Submission.objects.get(pk=self.id).revision,before)

    def test_owner_scope_and_staff_permission_are_independent(self):
        row=self.stored()
        self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.other),row['id'])
        self.error(ErrorCode.NOT_FOUND,s.offer,self.req(self.other),self.id)
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(self.warehouse),row['id'],True)
        owner=s.detail(self.req(self.owner),row['id'])
        self.assertNotIn('internal_location',owner);self.assertNotIn('Private vault',str(owner));self.assertNotIn('Private operator',str(owner))
        self.assertTrue(all(e['actor_id'] is None and e['evidence_reference'] is None for e in owner['events']))
        self.assertEqual(s.listing(self.req(self.other))['items'],[])
        self.assertEqual(s.detail(self.req(),row['id'],True)['internal_location'],'Private vault shelf A1')

    def test_self_admin_cannot_receive_or_review_own_holding(self):
        row,_=self.create();self.owner.role='ADMIN';self.owner.save()
        self.owner.user_permissions.add(*Permission.objects.filter(content_type__app_label='warehouse',codename__in=['view_storage','manage_storage']))
        self.error(ErrorCode.AUTH_FORBIDDEN,s.change,self.req(self.owner),row['id'],uuid.uuid4(),1,'RECEIVE',True,True,timezone.now(),'Checked','','Shelf',uuid.uuid4())
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(self.owner),row['id'],True)

    def test_only_actual_latest_confirmed_hold_result_is_eligible(self):
        GradingResult.objects.filter(pk=self.result['id']).update(mode='DEMO',evidence_reference=None,records_checked=False)
        self.error(ErrorCode.STORAGE_STATE,s.offer,self.req(self.owner),self.id)
        self.assertFalse(Holding.objects.exists())

    def test_non_hold_action_missing_card_and_wrong_status_are_rejected(self):
        from apps.grading.models import GradingResultDecision
        GradingResultDecision.objects.filter(result_id=self.result['id']).update(requested_action='RETURN_DOMESTIC')
        self.error(ErrorCode.STORAGE_STATE,s.offer,self.req(self.owner),self.id)
        GradingResultDecision.objects.filter(result_id=self.result['id']).update(requested_action='HOLD')
        result=GradingResult.objects.get(pk=self.result['id']);result.unresolved_issues=[dict(reference='actual-1',code='CARD_NOT_RETURNED')];result.save()
        self.error(ErrorCode.STORAGE_STATE,s.offer,self.req(self.owner),self.id)

    def test_changed_rate_or_terms_invalidates_unaccepted_offer(self):
        offer=s.offer(self.req(self.owner),self.id);settings.POLICY['warehouse']['daily_fee_usd']='2.00'
        self.error(ErrorCode.CONFLICT,self.create,terms_digest=offer['terms_digest'])
        self.assertFalse(Holding.objects.exists())

    def test_holding_contract_and_pending_initial_fee_do_not_follow_policy_changes(self):
        row,_=self.create();settings.POLICY['warehouse'].update(daily_fee_usd='9.00',initial_days=60,free_days=0)
        row,_=self.change(row,'RECEIVE',True)
        self.assertEqual(row['agreed_fee_total'],'31.25');self.assertEqual(row['total_days'],30);self.assertEqual(row['contract']['daily_fee'],'1.25')
        row,_=self.extend(row);self.assertEqual(row['extensions'][0]['fee'],'12.50')

    def test_create_nonce_does_not_reauthorize_or_duplicate(self):
        nonce=uuid.uuid4();first,_=self.create(client_reference=nonce);second,changed=self.create(client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(first['id'],second['id']);self.assertEqual(Holding.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.create,client_reference=nonce,terms_digest='different')
        self.error(ErrorCode.STORAGE_STATE,self.create)

    def test_cancel_before_storage_and_new_request_preserve_history(self):
        row,_=self.create();self.change(row,'CANCEL');new,_=self.create()
        self.assertNotEqual(new['id'],row['id']);self.assertEqual(Holding.objects.count(),2);self.assertEqual(Holding.objects.get(pk=row['id']).status,'CANCELLED')

    def test_explicit_ack_feature_gate_and_active_identity(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.create,operations_confirmed=False)
        settings.POLICY['manual_operations']['enabled']=False;self.error(ErrorCode.FEATURE_DISABLED,self.create)
        settings.POLICY['manual_operations']['enabled']=True;self.owner.is_active=False;self.owner.save()
        self.error(ErrorCode.AUTH_REQUIRED,s.offer,self.req(self.owner),self.id)
        self.error(ErrorCode.AUTH_REQUIRED,s.offer,self.req(AnonymousUser()),self.id)

    def test_stale_submission_and_custody_revisions_are_rejected(self):
        self.error(ErrorCode.CONFLICT,self.create,expected_submission_revision=1)
        row,_=self.create();self.error(ErrorCode.CONFLICT,self.change,row,'RECEIVE',True,expected_revision=100)
        self.assertIsNone(Holding.objects.get().stored_at)

    def test_physical_receipt_requires_proof_location_and_valid_time(self):
        row,_=self.create()
        for values in [dict(evidence_reference=None),dict(internal_location=''),dict(observed_at=timezone.now()+timedelta(days=1)),dict(observed_at=timezone.now().replace(tzinfo=None)),dict(observed_at=row['created_at']-timedelta(seconds=1))]:
            self.error(ErrorCode.VALIDATION_INVALID,self.change,row,'RECEIVE',True,**values)
        self.assertEqual(Holding.objects.get().agreed_fee_total,0)

    def test_receive_rechecks_source_and_inactive_owner(self):
        row,_=self.create();self.owner.is_active=False;self.owner.save()
        self.error(ErrorCode.STORAGE_STATE,self.change,row,'RECEIVE',True)
        self.assertEqual(Holding.objects.get().status,'REQUESTED')

    def test_extension_request_does_not_change_end_or_fees_until_approval(self):
        row=self.stored();end=row['ends_at'];self.extend(row)
        holding=Holding.objects.get();self.assertEqual(holding.ends_at,end);self.assertEqual(holding.agreed_fee_total,31.25)
        approved,_=self.review(row)
        self.assertEqual(approved['ends_at'],end+timedelta(days=10));self.assertEqual(approved['agreed_fee_total'],'43.75');self.assertEqual(approved['total_days'],40)
        self.assertEqual(approved['extensions'][0]['status'],'APPROVED')

    def test_extension_fee_and_day_validation_are_exact(self):
        row=self.stored()
        self.error(ErrorCode.CONFLICT,self.extend,row,accepted_fee='1.25')
        for days in (0,-1,True,366):self.error(ErrorCode.VALIDATION_INVALID,self.extend,row,days=days)
        self.assertFalse(Extension.objects.exists())

    def test_pending_extension_blocks_withdrawal_until_owner_cancels_case(self):
        row=self.stored();self.extend(row)
        self.error(ErrorCode.STORAGE_STATE,self.change,row,'REQUEST_WITHDRAWAL')
        self.review(row,staff=False);self.change(row,'REQUEST_WITHDRAWAL')
        self.assertEqual(Holding.objects.get().status,'WITHDRAWAL_REQUESTED');self.assertEqual(Extension.objects.get().status,'WITHDRAWN')

    def test_reject_extension_preserves_original_fee_period(self):
        row=self.stored();self.extend(row);result,_=self.review(row,decision='REJECTED')
        self.assertEqual(result['ends_at'],row['ends_at']);self.assertEqual(result['agreed_fee_total'],'31.25')
        self.assertEqual(result['extensions'][0]['status'],'REJECTED')

    def test_extension_quota_counts_rejected_and_withdrawn_cases(self):
        row=self.stored();settings.POLICY['warehouse']['max_extensions']=1
        self.extend(row);self.review(row,staff=False);self.error(ErrorCode.STORAGE_LIMIT,self.extend,row)
        self.change(row,'REQUEST_WITHDRAWAL');self.assertEqual(Holding.objects.get().status,'WITHDRAWAL_REQUESTED')

    def test_event_limit_cannot_trap_release_or_pending_case_completion(self):
        row=self.stored();self.extend(row);settings.POLICY['warehouse']['max_events']=1
        self.review(row,staff=False);self.change(row,'REQUEST_WITHDRAWAL')
        self.error(ErrorCode.STORAGE_LIMIT,self.change,row,'CANCEL_WITHDRAWAL')
        self.change(row,'READY_FOR_RELEASE',True);self.change(row,'HAND_OVER',True);row,_=self.change(row,'CONFIRM_RELEASE')
        self.assertEqual(row['status'],'RELEASED')

    def test_no_automatic_overdue_fee_and_release_without_payment_collection(self):
        row=self.stored();end=row['ends_at']
        with patch('apps.warehouse.services.timezone.now',return_value=end+timedelta(days=100)):
            value=s.detail(self.req(self.owner),row['id']);self.assertTrue(value['overdue']);self.assertEqual(value['agreed_fee_total'],'31.25')
            self.error(ErrorCode.STORAGE_STATE,self.extend,row)
            self.change(row,'REQUEST_WITHDRAWAL')
        self.assertEqual(Holding.objects.get().agreed_fee_total,31.25)

    def test_owner_cannot_confirm_before_handover_or_spoof_operator_data(self):
        row=self.stored();self.error(ErrorCode.STORAGE_STATE,self.change,row,'CONFIRM_RELEASE')
        self.error(ErrorCode.VALIDATION_INVALID,self.change,row,'REQUEST_WITHDRAWAL',internal_note='Spoof')
        self.error(ErrorCode.VALIDATION_INVALID,self.change,row,'RECEIVE')

    def test_release_remains_possible_with_creation_gate_disabled(self):
        row=self.stored();settings.POLICY['manual_operations']['enabled']=False
        self.change(row,'REQUEST_WITHDRAWAL');self.change(row,'READY_FOR_RELEASE',True);self.change(row,'HAND_OVER',True);self.change(row,'CONFIRM_RELEASE')
        self.assertEqual(Holding.objects.get().status,'RELEASED')

    def test_audit_failure_rolls_back_receipt_and_extension_approval(self):
        row,_=self.create()
        with patch.object(StorageEvent.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.change(row,'RECEIVE',True)
        self.assertEqual(Holding.objects.get().status,'REQUESTED');self.assertEqual(Holding.objects.get().agreed_fee_total,0)
        row,_=self.change(row,'RECEIVE',True);self.extend(row)
        with patch.object(StorageEvent.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.review(row)
        self.assertEqual(Extension.objects.get().status,'PENDING');self.assertEqual(Holding.objects.get().agreed_fee_total,31.25)

    def test_db_rejects_duplicate_custody_and_invalid_period(self):
        row=self.stored();holding=Holding.objects.get();holding.pk=None;holding.client_reference=uuid.uuid4()
        with self.assertRaises(IntegrityError),transaction.atomic():holding.save(force_insert=True)
        with self.assertRaises(IntegrityError),transaction.atomic():Holding.objects.filter(pk=row['id']).update(ends_at=None)

    def test_nonce_conflict_across_actions_and_idempotent_receipt(self):
        row,_=self.create();nonce=uuid.uuid4();proof=uuid.uuid4();date=timezone.now()
        result,_=self.change(row,'RECEIVE',True,client_reference=nonce,evidence_reference=proof,observed_at=date,expected_revision=1)
        again,changed=self.change(row,'RECEIVE',True,client_reference=nonce,evidence_reference=proof,observed_at=date,expected_revision=1)
        self.assertFalse(changed);self.assertEqual(result['revision'],again['revision'])
        self.error(ErrorCode.CONFLICT,self.change,row,'READY_FOR_RELEASE',True,client_reference=nonce,evidence_reference=proof,observed_at=date)

    def test_extension_review_rechecks_both_revisions_and_nonce(self):
        row=self.stored();self.extend(row);pending=Extension.objects.get();revision=Holding.objects.get().revision
        self.error(ErrorCode.CONFLICT,self.review,row,expected_extension_revision=5)
        nonce=uuid.uuid4();proof=uuid.uuid4();result,_=self.review(row,client_reference=nonce,evidence_reference=proof)
        again,changed=s.review_extension(self.req(),row['id'],pending.pk,nonce,revision,1,'APPROVED',True,True,'Extension terms checked.',proof)
        self.assertFalse(changed);self.assertEqual(result['ends_at'],again['ends_at'])

    def test_read_only_queries_do_not_update_custody_or_revision(self):
        row=self.stored();before=list(StorageEvent.objects.values());revision=Holding.objects.get().revision
        s.detail(self.req(self.owner),row['id']);s.listing(self.req(self.owner));s.listing(self.req(),True)
        self.assertEqual(before,list(StorageEvent.objects.values()));self.assertEqual(Holding.objects.get().revision,revision)

    def test_terminal_cleanup_hides_private_data_and_preserves_custody_tombstone(self):
        row=self.released()
        with patch('apps.warehouse.services.timezone.now',return_value=row['private_expires_at']):
            self.error(ErrorCode.STORAGE_EXPIRED,s.detail,self.req(self.owner),row['id']);self.assertEqual(s.prune(),1)
        holding=Holding.objects.get();self.assertEqual(holding.cards,[]);self.assertEqual(holding.internal_location,'');self.assertEqual(holding.agreed_fee_total,31.25)
        self.assertFalse(StorageEvent.objects.exclude(evidence_reference=None).exists());self.assertFalse(StorageEvent.objects.exclude(internal_note='').exists())
        self.error(ErrorCode.STORAGE_STATE,self.create)

    def test_active_storage_is_not_automatically_pruned_after_deadline(self):
        row=self.stored()
        with patch('apps.warehouse.services.timezone.now',return_value=row['ends_at']+timedelta(days=4000)):
            out=io.StringIO();call_command('prune_storage_private_data',stdout=out);self.assertIn('0',out.getvalue())
        self.assertIsNone(Holding.objects.get().redacted_at);self.assertTrue(Holding.objects.get().cards)

    def test_strict_storage_policy_fee_scale_and_limits(self):
        for values in [dict(POLICY_WAREHOUSE_DAILY_FEE_VND='0.01'),dict(POLICY_WAREHOUSE_DAILY_FEE_USD='NaN'),dict(POLICY_WAREHOUSE_FREE_DAYS='31'),dict(POLICY_WAREHOUSE_MAX_EVENTS='9')]:
            with patch.dict(os.environ,values),self.assertRaises(ImproperlyConfigured):load_policy()
        with patch.dict(os.environ,{'POLICY_WAREHOUSE_FREE_DAYS':'0'}):self.assertEqual(load_policy()['warehouse']['free_days'],0)

    def test_graphql_owner_request_and_admin_receipt_and_csrf(self):
        self.client.force_login(self.owner)
        query='{myStorageOffer(submissionId:"%s"){termsDigest submissionRevision contract{dailyFee initialFee}}}'%self.id
        result=self.client.post('/graphql/',json.dumps(dict(query=query)),content_type='application/json').json()
        self.assertNotIn('errors',result);offer=result['data']['myStorageOffer']
        query='mutation($s:ID!,$n:UUID!,$v:Int!,$t:String!){requestMyStorageHolding(submissionId:$s,clientReference:$n,expectedSubmissionRevision:$v,termsDigest:$t,operationsConfirmed:true){ok holding{id revision isDemo cards{certificateVerified}} errors{code}}}'
        body=dict(query=query,variables=dict(s=self.id,n=str(uuid.uuid4()),v=offer['submissionRevision'],t=offer['termsDigest']))
        result=self.client.post('/graphql/',json.dumps(body),content_type='application/json').json();self.assertTrue(result['data']['requestMyStorageHolding']['ok'])
        row=result['data']['requestMyStorageHolding']['holding'];self.assertFalse(row['isDemo']);self.assertFalse(row['cards'][0]['certificateVerified'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner);self.assertEqual(csrf.post('/graphql/',json.dumps(body),content_type='application/json').status_code,403)
        self.client.force_login(self.operator)
        query='mutation($id:ID!,$n:UUID!,$p:UUID!,$at:DateTime!){adminProcessStorageHolding(id:$id,clientReference:$n,expectedRevision:1,action:"RECEIVE",operationsConfirmed:true,evidenceReference:$p,observedAt:$at,message:"Contents received.",internalLocation:"Shelf A"){ok holding{status agreedFeeTotal internalLocation} errors{code}}}'
        body=dict(query=query,variables=dict(id=row['id'],n=str(uuid.uuid4()),p=str(uuid.uuid4()),at=timezone.now().isoformat()))
        result=self.client.post('/graphql/',json.dumps(body),content_type='application/json').json();self.assertTrue(result['data']['adminProcessStorageHolding']['ok'])

    def test_graphql_owner_type_does_not_allow_staff_fields(self):
        row=self.stored();self.client.force_login(self.owner)
        query='{myStorageHolding(id:"%s"){internalLocation events{evidenceReference}}}'%row['id']
        result=self.client.post('/graphql/',json.dumps(dict(query=query)),content_type='application/json').json();self.assertIn('errors',result)

    def test_late_extension_approval_requires_proposed_end_still_in_future(self):
        row=self.stored();self.extend(row);case=Extension.objects.get()
        with patch('apps.warehouse.services.timezone.now',return_value=case.proposed_ends_at+timedelta(seconds=1)):
            self.error(ErrorCode.STORAGE_STATE,self.review,row)
            self.review(row,staff=False);self.change(row,'REQUEST_WITHDRAWAL')
        self.assertEqual(Holding.objects.get().agreed_fee_total,31.25)

    def test_invalid_nonce_and_case_reference_report_the_correct_field(self):
        from apps.core.errors import DomainError
        with self.assertRaises(DomainError) as caught:self.create(client_reference='bad')
        self.assertEqual(caught.exception.field,'clientReference')
        row=self.stored();self.extend(row)
        with self.assertRaises(DomainError) as caught:self.review(row,extension_id='bad')
        self.assertEqual(caught.exception.field,'extensionId')

    def test_retained_cancelled_requests_consume_quota_until_redacted(self):
        settings.POLICY['warehouse']['max_holdings_per_owner']=1
        row,_=self.create();row,_=self.change(row,'CANCEL')
        self.error(ErrorCode.STORAGE_LIMIT,self.create)
        with patch('apps.warehouse.services.timezone.now',return_value=row['private_expires_at']):self.assertEqual(s.prune(),1)
        self.assertTrue(self.create()[1])

    def test_storage_and_fee_operations_never_call_external_payment_or_native_mutations(self):
        with patch('apps.catalog.admin_client.admin_query',side_effect=AssertionError('Native write forbidden')),patch('apps.commerce.sandbox_payments.start',side_effect=AssertionError('Payment forbidden')):
            row=self.stored();self.extend(row);self.review(row);self.change(row,'REQUEST_WITHDRAWAL')
        self.assertEqual(Holding.objects.get().agreed_fee_total,43.75)

    def test_owner_list_pagination_and_operator_view_role(self):
        row,_=self.create();self.change(row,'CANCEL');self.create()
        settings.POLICY['warehouse']['page_size']=1
        first=s.listing(self.req(self.owner));self.assertTrue(first['has_next_page'])
        second=s.listing(self.req(self.owner),before_id=first['end_id']);self.assertFalse(second['has_next_page'])
        self.assertNotEqual(first['items'][0]['id'],second['items'][0]['id'])
        self.operator.role='CUSTOMER';self.operator.is_staff=True;self.operator.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,s.listing,self.req(),True)
