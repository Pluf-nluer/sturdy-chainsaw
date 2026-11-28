# SPDX-License-Identifier: AGPL-3.0-only
"""Actual international return parcels: manifest privacy, immutable tracking, audit and terminal retention."""
import copy
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.core.errors import ErrorCode
from apps.core.schema import schema
from . import return_batches as s, test_results as fixture, results
from .models import GradingReturnBatch as Batch, GradingReturnBatchEvent as Event, Submission, GradingBatch, GradingResult


class ReturnBatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.GradingResultTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='manage_grading_return_batches'))

    req = fixture.GradingResultTests.req
    raw = fixture.GradingResultTests.raw
    confirm_intake = fixture.GradingResultTests.confirm_intake
    proof = fixture.GradingResultTests.proof
    dispatch_values = fixture.GradingResultTests.dispatch_values
    dispatch = fixture.GradingResultTests.dispatch
    error = fixture.GradingResultTests.error
    input = fixture.GradingResultTests.input

    def setUp(self):
        fixture.GradingResultTests.setUp(self)
        settings.POLICY['grading_return_batches']['enabled'] = True
        settings.POLICY['manual_operations']['enabled'] = True

    def create(self, user=None, **changes):
        values = dict(outbound_batch_id=self.batch['id'],client_reference=uuid.uuid4(),carrier='Operator Return Carrier',
            tracking_number='ACTUAL-RETURN-001',dispatched_at=timezone.now(),operations_confirmed=True,
            evidence_reference=uuid.uuid4(),public_message='The grader handed over the return parcel.',internal_note='Private dispatch record.')
        values.update(changes)
        return s.dispatch(self.req(user),**values)

    def update(self, row, **changes):
        values = dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],status='IN_TRANSIT',
            observed_at=timezone.now(),operations_confirmed=True,evidence_reference=uuid.uuid4(),
            public_message='The return parcel is in transit.',internal_note='Private tracking record.',location='Transit facility')
        values.update(changes)
        return s.progress(self.req(),**values)

    def api(self, user, query, variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/',dict(query=query,variables=variables or {}),content_type='application/json').json()

    def test_whole_manifest_dispatch_and_received_do_not_change_grades_submissions_or_outbound(self):
        before = list(Submission.objects.order_by('id').values()); outbound = GradingBatch.objects.values().get(pk=self.batch['id'])
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            row,changed = self.create(); self.assertTrue(changed); self.assertFalse(row['is_demo'])
            self.assertEqual(row['submission_count'],2); self.assertEqual(row['card_count'],2)
            row,_ = self.update(row); row,_ = self.update(row,status='DELAYED'); row,_ = self.update(row,status='RECEIVED')
        self.assertEqual(row['status'],'RECEIVED'); self.assertIsNotNone(row['private_expires_at'])
        self.assertEqual(Event.objects.count(),4); self.assertEqual(list(Submission.objects.order_by('id').values()),before)
        self.assertEqual(GradingBatch.objects.values().get(pk=self.batch['id']),outbound); self.assertFalse(GradingResult.objects.exists())

    def test_owner_detail_count_and_list_are_filtered_to_own_manifest_slice(self):
        row,_ = self.create()
        for user,submission in ((self.owner,self.first),(self.other,self.second)):
            own = s.detail(self.req(user),row['id'])
            self.assertEqual(own['submission_count'],1); self.assertEqual(own['card_count'],1)
            self.assertEqual(own['members'],[dict(submission_id=submission['id'],card_references=['actual-1'])])
            self.assertNotIn('owner_id',str(own)); self.assertNotIn('member_id',str(own))
            self.assertEqual(s.listing(self.req(user))['items'][0]['card_count'],1)
        self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.foreign),row['id'])
        self.error(ErrorCode.NOT_FOUND,s.history,self.req(self.foreign),row['id'])
        self.assertEqual(s.listing(self.req(self.foreign))['items'],[])

    def test_private_evidence_and_internal_notes_are_admin_only(self):
        row,_ = self.create(); owner = s.history(self.req(self.owner),row['id'])
        self.assertNotIn('Private dispatch record.',str(owner)); self.assertNotIn('evidence_reference',str(owner)); self.assertNotIn('actor_id',str(owner))
        staff = s.history(self.req(),row['id'],staff=True)
        self.assertEqual(staff['items'][0]['internal_note'],'Private dispatch record.'); self.assertIsNotNone(staff['items'][0]['evidence_reference'])

    def test_dedicated_permission_and_true_acknowledgment_are_required(self):
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create,user=self.owner)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create,user=self.warehouse)
        for ack in (False,None,1): self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.create,operations_confirmed=ack)
        self.error(ErrorCode.VALIDATION_INVALID,self.create,evidence_reference='invalid')
        self.assertFalse(Batch.objects.exists()); self.assertFalse(Event.objects.exists())

    def test_operator_cannot_process_a_batch_containing_own_submission(self):
        Submission.objects.filter(pk=self.first['id']).update(owner=self.operator)
        self.error(ErrorCode.GRADING_RETURN_BATCH_INELIGIBLE,self.create)

    def test_source_must_be_delivered_full_active_manifest_with_no_results(self):
        GradingBatch.objects.filter(pk=self.batch['id']).update(status='IN_TRANSIT')
        self.error(ErrorCode.GRADING_RETURN_BATCH_INELIGIBLE,self.create)
        GradingBatch.objects.filter(pk=self.batch['id']).update(status='DELIVERED')
        fixture.GradingResultTests.record(self)
        Submission.objects.filter(pk=self.first['id']).update(status='AT_GRADER')
        self.error(ErrorCode.GRADING_RETURN_BATCH_INELIGIBLE,self.create)
        self.assertFalse(Batch.objects.exists())

    def test_actual_return_ledger_blocks_demo_reports_and_requires_parcel_receipt_for_manual_results(self):
        row,_ = self.create()
        self.error(ErrorCode.GRADING_RESULT_MODE,fixture.GradingResultTests.record,self)
        self.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='record_manual_grading_results'))
        settings.POLICY['grading_results']['manual_enabled'] = True
        def manual():
            return results.record_manual(self.req(),self.id,uuid.uuid4(),Submission.objects.get(pk=self.id).revision,
                self.input(carrier='Actual Return Carrier',tracking_number='ACTUAL-RETURN-001'),True,uuid.uuid4())
        self.error(ErrorCode.GRADING_RETURN_BATCH_STATE,manual)
        self.update(row,status='RECEIVED')
        actual,changed = manual(); self.assertTrue(changed); self.assertFalse(actual['is_demo'])

    def test_creation_nonce_replays_current_state_without_duplicate_manifest(self):
        now = timezone.now(); nonce = uuid.uuid4(); evidence = uuid.uuid4()
        row,_ = self.create(client_reference=nonce,evidence_reference=evidence,dispatched_at=now)
        self.update(row,status='RECEIVED')
        row,changed = self.create(client_reference=nonce,evidence_reference=evidence,dispatched_at=now)
        self.assertFalse(changed); self.assertEqual(row['status'],'RECEIVED'); self.assertEqual(Batch.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.create,client_reference=nonce,evidence_reference=evidence,dispatched_at=now,tracking_number='DIFFERENT')
        self.error(ErrorCode.CONFLICT,self.create)

    def test_progress_nonce_replays_after_later_state_without_reapplying_old_status(self):
        row,_ = self.create(); nonce = uuid.uuid4(); evidence = uuid.uuid4(); now = timezone.now()
        old_revision = row['revision']; next_row,_ = self.update(row,client_reference=nonce,evidence_reference=evidence,observed_at=now)
        self.update(next_row,status='RECEIVED')
        same,changed = self.update(row,client_reference=nonce,evidence_reference=evidence,observed_at=now,expected_revision=old_revision)
        self.assertFalse(changed); self.assertEqual(same['status'],'RECEIVED'); self.assertEqual(Event.objects.count(),3)

    def test_stale_revision_terminal_state_and_time_regression_are_rejected(self):
        row,_ = self.create(); next_row,_ = self.update(row)
        self.error(ErrorCode.CONFLICT,self.update,row)
        self.error(ErrorCode.VALIDATION_INVALID,self.update,next_row,observed_at=row['dispatched_at']-timedelta(seconds=1))
        self.error(ErrorCode.VALIDATION_INVALID,self.update,next_row,observed_at=timezone.now()+timedelta(days=1))
        row,_ = self.update(next_row,status='RECEIVED')
        self.error(ErrorCode.GRADING_RETURN_BATCH_STATE,self.update,row)

    def test_dispatch_time_cannot_precede_arrival_at_grader_or_lie_in_future(self):
        self.error(ErrorCode.VALIDATION_INVALID,self.create,dispatched_at=timezone.now()+timedelta(days=1))
        self.error(ErrorCode.VALIDATION_INVALID,self.create,dispatched_at=GradingBatch.objects.get(pk=self.batch['id']).last_observed_at-timedelta(seconds=1))
        self.assertFalse(Batch.objects.exists())

    def test_progress_cap_reserves_receipt_completion(self):
        settings.POLICY['grading_return_batches']['max_events'] = 1
        row,_ = self.create()
        self.error(ErrorCode.GRADING_RETURN_BATCH_LIMIT,self.update,row)
        row,_ = self.update(row,status='RECEIVED'); self.assertEqual(row['status'],'RECEIVED')
        self.assertEqual(Event.objects.count(),2)

    def test_failed_dispatch_audit_rolls_back_manifest(self):
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): self.create()
        self.assertFalse(Batch.objects.exists())

    def test_failed_progress_audit_rolls_back_revision_and_terminal_expiry(self):
        row,_ = self.create()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): self.update(row,status='RECEIVED')
        actual = Batch.objects.get(); self.assertEqual((actual.status,actual.revision,actual.private_expires_at),('DISPATCHED',1,None))

    def test_intake_disabled_keeps_history_and_completed_retry_but_blocks_new_writes(self):
        now = timezone.now(); nonce = uuid.uuid4(); evidence = uuid.uuid4()
        row,_ = self.create(client_reference=nonce,evidence_reference=evidence,dispatched_at=now)
        settings.POLICY['grading_return_batches']['enabled'] = False
        self.assertFalse(self.create(client_reference=nonce,evidence_reference=evidence,dispatched_at=now)[1])
        self.assertEqual(s.detail(self.req(self.owner),row['id'])['id'],row['id'])
        self.error(ErrorCode.FEATURE_DISABLED,self.update,row)

    def test_fixed_terminal_deadline_and_cleanup_redact_private_data_without_releasing_binding(self):
        row,_ = self.create(); row,_ = self.update(row,status='RECEIVED')
        settings.POLICY['grading_return_batches']['closed_retention_days'] = 3650
        with patch('apps.grading.return_batches.timezone.now',return_value=row['private_expires_at']):
            self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.owner),row['id'])
            self.assertEqual(s.prune(),1)
        actual = Batch.objects.get(); self.assertEqual(actual.carrier,''); self.assertEqual(actual.tracking_number,'')
        self.assertTrue(all(not entry['card_references'] for entry in actual.manifest)); self.assertIsNotNone(actual.redacted_at)
        for event in Event.objects.all():
            self.assertEqual((event.public_message,event.internal_note,event.location,event.evidence_reference),('','','',None))
        self.error(ErrorCode.CONFLICT,self.create); self.assertEqual(Batch.objects.count(),1)
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'AT_GRADER')

    def test_active_parcel_has_no_automatic_expiry(self):
        row,_ = self.create()
        with patch('apps.grading.return_batches.timezone.now',return_value=timezone.now()+timedelta(days=4000)):
            self.assertEqual(s.prune(),0); self.assertEqual(s.detail(self.req(self.owner),row['id'])['status'],'DISPATCHED')

    def test_graphql_privacy_required_proof_and_csrf(self):
        query = 'mutation($id:ID!,$n:UUID!,$e:UUID!,$t:DateTime!){recordGradingReturnDispatch(outboundBatchId:$id,clientReference:$n,evidenceReference:$e,dispatchedAt:$t,carrier:"Return Carrier",trackingNumber:"RETURN-001",operationsConfirmed:true,publicMessage:"Return parcel handed over."){ok batch{id status isDemo} errors{code}}}'
        variables = dict(id=self.batch['id'],n=str(uuid.uuid4()),e=str(uuid.uuid4()),t=timezone.now().isoformat())
        result = self.api(self.operator,query,variables); self.assertNotIn('errors',result)
        self.assertTrue(result['data']['recordGradingReturnDispatch']['ok']); id = result['data']['recordGradingReturnDispatch']['batch']['id']
        result = self.api(self.owner,'{myGradingReturnBatch(id:"%s"){members cardCount submissionCount} myGradingReturnBatchHistory(id:"%s"){items{publicMessage}}}'%(id,id))
        self.assertNotIn(str(self.other.pk)+'@',str(result)); self.assertNotIn('owner_id',str(result))
        self.assertIn('errors',self.api(self.owner,'{myGradingReturnBatchHistory(id:"%s"){items{evidenceReference internalNote actorId}}}'%id))
        self.assertIn('errors',self.api(self.operator,query.replace('evidenceReference:$e,',''),variables))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.operator)
        self.assertEqual(csrf.post('/graphql/',dict(query=query,variables=variables),content_type='application/json').status_code,403)

    def test_history_keyset_and_private_queue_validation(self):
        row,_ = self.create(); self.update(row)
        first = s.history(self.req(self.owner),row['id'],first=1); self.assertTrue(first['has_next_page'])
        tail = s.history(self.req(self.owner),row['id'],first=1,before_id=first['end_id']); self.assertEqual(tail['items'][0]['revision'],1)
        self.error(ErrorCode.VALIDATION_INVALID,s.listing,self.req(self.owner),first=0)
        self.error(ErrorCode.VALIDATION_INVALID,s.listing,self.req(self.owner),status='UNKNOWN')

    def test_database_requires_terminal_expiry_and_unique_outbound_binding(self):
        self.create(); row = Batch.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic(): Batch.objects.filter(pk=row.pk).update(status='RECEIVED')
        values = {field:getattr(row,field) for field in ('outbound','created_by','manifest','carrier','tracking_number','dispatched_at','last_observed_at')}
        with self.assertRaises(IntegrityError),transaction.atomic(): Batch.objects.create(**values,client_reference=uuid.uuid4(),digest='other')

    def test_policy_and_no_native_calls(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        for key,value in (('ENABLED','sometimes'),('MAX_EVENTS','201'),('PAGE_SIZE','101'),('CLOSED_RETENTION_DAYS','3651')):
            with patch.dict(os.environ,{'POLICY_GRADING_RETURN_BATCHES_'+key:value}):
                with self.assertRaises(ImproperlyConfigured): load_policy()
        result = schema.execute('{publicConfig{gradingReturnBatches{enabled pageSize maxEvents}}}')
        self.assertIsNone(result.errors)
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected native call')):
            self.create(); s.listing(self.req(self.owner))
