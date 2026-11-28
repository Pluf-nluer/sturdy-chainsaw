# SPDX-License-Identifier: AGPL-3.0-only
"""Actual manual reports preserve evidence provenance and remain isolated from legacy demonstrations."""
import copy
import json
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from apps.core.errors import ErrorCode
from . import test_results as fixture, results as r, submissions as intake, returns
from .models import GradingResult, GradingResultDecision, Submission, SubmissionEvent


class ManualResultTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.GradingResultTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='record_manual_grading_results'))

    req=fixture.GradingResultTests.req
    raw=fixture.GradingResultTests.raw
    confirm_intake=fixture.GradingResultTests.confirm_intake
    proof=fixture.GradingResultTests.proof
    dispatch_values=fixture.GradingResultTests.dispatch_values
    dispatch=fixture.GradingResultTests.dispatch
    error=fixture.GradingResultTests.error
    demo_record=fixture.GradingResultTests.record
    demo_decide=fixture.GradingResultTests.decide

    def setUp(self):
        fixture.GradingResultTests.setUp(self)
        settings.POLICY['grading_results']['manual_enabled']=True

    def input(self,**changes):
        values=fixture.GradingResultTests.input(self,carrier='Return carrier reported by operator',tracking_number='RETURN-0001',public_message='Returned contents checked against the grading report.')
        values['cards'][0].update(certificate_number='CERT-0001',notes='Certificate authenticity has not been independently verified.')
        values.update(changes);return values

    def record(self,**changes):
        values=dict(submission_id=self.id,client_reference=uuid.uuid4(),expected_revision=Submission.objects.get(pk=self.id).revision,input=self.input(),records_checked=True,evidence_reference=uuid.uuid4(),internal_note='Private receiving document reference.')
        values.update(changes);return r.record_manual(self.req(),**values)

    def decide(self,result,**changes):
        values=dict(submission_id=self.id,result_id=result['id'],client_reference=uuid.uuid4(),expected_revision=Submission.objects.get(pk=self.id).revision,decision='CONFIRM',result_reviewed=True,requested_action='HOLD',message='')
        values.update(changes);return r.decide_manual(self.req(self.owner),**values)

    def test_actual_manual_workflow_works_outside_local_debug(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            result,changed=self.record();decision,_=self.decide(result)
        self.assertTrue(changed);self.assertEqual(result['source'],'OPERATOR_MANUAL');self.assertFalse(result['is_demo'])
        self.assertTrue(result['records_checked']);self.assertFalse(result['certificate_verified'])
        self.assertFalse(result['cards'][0]['certificate_verified']);self.assertFalse(decision['is_demo'])
        self.assertFalse(decision['action_executed']);self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_CONFIRMED')
        self.assertFalse(intake.detail(self.req(self.owner),self.id)['result_is_demo'])
        self.assertFalse(intake.history(self.req(self.owner),self.id)['items'][0]['result_is_demo'])

    def test_dedicated_manual_permission_is_required(self):
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='record_manual_grading_results'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)
        self.assertTrue(self.demo_record()[0]['is_demo'])

    def test_manual_gate_does_not_disable_legacy_demo(self):
        settings.POLICY['grading_results']['manual_enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.record)
        self.assertTrue(self.demo_record()[0]['is_demo'])

    def test_operator_role_and_common_permission_remain_required(self):
        self.operator.role='CUSTOMER';self.operator.is_staff=True;self.operator.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)
        self.operator.role='ADMIN';self.operator.save()
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='record_grading_results'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)

    def test_actual_review_and_evidence_are_explicit(self):
        for value in (False,None,1):self.error(ErrorCode.GRADING_MANUAL_RESULT_ACK_REQUIRED,self.record,records_checked=value)
        for value in (None,'','https://example.test/document',True):self.error(ErrorCode.VALIDATION_INVALID,self.record,evidence_reference=value)
        self.assertEqual(GradingResult.objects.count(),0)
        self.assertEqual(Submission.objects.get(pk=self.id).status,'AT_GRADER')

    def test_owner_cannot_record_own_report_even_with_both_permissions(self):
        self.owner.role='ADMIN';self.owner.save()
        self.owner.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename__in=['record_grading_results','record_manual_grading_results']))
        self.error(ErrorCode.AUTH_FORBIDDEN,r.record_manual,self.req(self.owner),self.id,uuid.uuid4(),Submission.objects.get(pk=self.id).revision,self.input(),True,uuid.uuid4())

    def test_evidence_and_internal_notes_stay_private_to_authorized_staff(self):
        evidence=uuid.uuid4();self.record(evidence_reference=evidence)
        owner=r.history(self.req(self.owner),self.id)[0];staff=r.history(self.req(),self.id,True)[0]
        self.assertNotIn('evidence_reference',owner);self.assertNotIn('internal_note',owner);self.assertNotIn('recorded_by_id',owner)
        self.assertEqual(staff['evidence_reference'],evidence);self.assertNotIn(self.other.username,str(owner))
        self.error(ErrorCode.NOT_FOUND,r.history,self.req(self.other),self.id)
        self.error(ErrorCode.AUTH_FORBIDDEN,r.history,self.req(self.warehouse),self.id,True)

    def test_legacy_result_is_not_promoted_to_manual(self):
        demo,_=self.demo_record()
        self.error(ErrorCode.GRADING_RESULT_MODE,self.record)
        stored=GradingResult.objects.get();self.assertEqual(stored.mode,'DEMO');self.assertIsNone(stored.evidence_reference)
        self.assertFalse(stored.records_checked);self.assertEqual(r.history(self.req(self.owner),self.id)[0]['source'],'OPERATOR_DEMO')

    def test_manual_submission_cannot_switch_to_demo(self):
        self.record();self.error(ErrorCode.GRADING_RESULT_MODE,self.demo_record)
        self.assertEqual(GradingResult.objects.count(),1)

    def test_same_record_nonce_cannot_be_reused_across_modes(self):
        nonce=uuid.uuid4();self.demo_record(client_reference=nonce)
        self.error(ErrorCode.CONFLICT,self.record,client_reference=nonce)

    def test_wrong_owner_decision_route_rejected_both_directions(self):
        manual,_=self.record();self.error(ErrorCode.GRADING_RESULT_MODE,self.demo_decide,manual)
        demo,_=self.demo_record(submission_id=self.second['id'],expected_revision=Submission.objects.get(pk=self.second['id']).revision)
        self.error(ErrorCode.GRADING_RESULT_MODE,r.decide_manual,self.req(self.other),self.second['id'],demo['id'],uuid.uuid4(),demo['submission_revision'],'CONFIRM',True,'HOLD')

    def test_manual_review_requires_explicit_review_flag(self):
        result,_=self.record()
        self.error(ErrorCode.GRADING_MANUAL_RESULT_ACK_REQUIRED,self.decide,result,result_reviewed=False)
        self.assertFalse(GradingResultDecision.objects.exists())

    def test_record_retry_keeps_evidence_and_version_binding(self):
        nonce=uuid.uuid4();evidence=uuid.uuid4();values=self.input()
        first,_=self.record(client_reference=nonce,evidence_reference=evidence,input=values)
        same,changed=self.record(client_reference=nonce,evidence_reference=evidence,input=values,expected_revision=1)
        self.assertFalse(changed);self.assertEqual(same['id'],first['id']);self.assertEqual(same['evidence_reference'],evidence)
        self.error(ErrorCode.CONFLICT,self.record,client_reference=nonce,evidence_reference=uuid.uuid4(),input=values)
        self.assertEqual(GradingResult.objects.count(),1)

    def test_decision_retry_never_crosses_modes_or_changes_intent(self):
        result,_=self.record();nonce=uuid.uuid4();first,_=self.decide(result,client_reference=nonce)
        same,changed=self.decide(result,client_reference=nonce,expected_revision=1)
        self.assertFalse(changed);self.assertEqual(first,same)
        self.error(ErrorCode.GRADING_RESULT_MODE,self.demo_decide,result,client_reference=nonce)
        self.error(ErrorCode.CONFLICT,self.decide,result,client_reference=nonce,requested_action='LIST_FOR_SALE')

    def test_stale_revision_and_superseded_result_cannot_be_confirmed(self):
        first,_=self.record();second,_=self.record()
        self.error(ErrorCode.CONFLICT,self.decide,first)
        self.error(ErrorCode.CONFLICT,self.record,expected_revision=1)
        self.assertTrue(second['can_confirm']);self.assertEqual(second['version'],2)

    def test_dispute_requires_new_manual_report(self):
        first,_=self.record();self.decide(first,decision='DISPUTE',requested_action='',message='The returned label differs.')
        self.error(ErrorCode.GRADING_RESULT_STATE,self.decide,first)
        second,_=self.record();self.decide(second)
        history=r.history(self.req(self.owner),self.id)
        self.assertEqual([x['version'] for x in history],[2,1]);self.assertTrue(all(not x['is_demo'] for x in history))

    def test_missing_and_mismatched_cards_remain_unresolved_actual_reports(self):
        values=self.input();values['cards'][0].update(outcome='NOT_RETURNED',grade='',certificate_number='',identity_matches=False,reason='Not in the returned parcel.')
        result,_=self.record(input=values)
        self.assertFalse(result['can_confirm']);self.assertFalse(result['cards'][0]['received'])
        self.error(ErrorCode.GRADING_RESULT_UNRESOLVED,self.decide,result)
        self.assertEqual(len(result['unresolved_issues']),2)

    def test_ungraded_return_is_recorded_without_fake_score(self):
        values=self.input();values['cards'][0].update(outcome='UNGRADED',grade='',certificate_number='',reason='Service declined by the grading organization.')
        result,_=self.record(input=values);self.assertEqual(result['cards'][0]['grade'],'');self.decide(result)

    def test_audit_failure_rolls_back_actual_report_and_owner_decision(self):
        before=Submission.objects.get(pk=self.id).revision
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.record()
        self.assertFalse(GradingResult.objects.exists());self.assertEqual(Submission.objects.get(pk=self.id).revision,before)
        result,_=self.record();before=Submission.objects.get(pk=self.id).revision
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.decide(result)
        self.assertFalse(GradingResultDecision.objects.exists());self.assertEqual(Submission.objects.get(pk=self.id).revision,before)

    def test_db_rejects_unattested_manual_or_relabeled_demo(self):
        result,_=self.record()
        for values in (dict(records_checked=False),dict(evidence_reference=None),dict(mode='DEMO'),dict(mode='OTHER')):
            with self.assertRaises(IntegrityError),transaction.atomic():GradingResult.objects.filter(pk=result['id']).update(**values)

    def test_permission_revocation_and_inactive_operator_checked_on_retry(self):
        nonce=uuid.uuid4();evidence=uuid.uuid4();values=self.input();self.record(client_reference=nonce,evidence_reference=evidence,input=values)
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='record_manual_grading_results'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record,client_reference=nonce,evidence_reference=evidence,input=values)
        self.operator.is_active=False;self.operator.save();self.error(ErrorCode.AUTH_REQUIRED,self.record)

    def test_history_and_owner_review_continue_when_new_manual_recording_disabled(self):
        result,_=self.record();settings.POLICY['grading_results']['manual_enabled']=False
        self.assertFalse(r.history(self.req(self.owner),self.id)[0]['is_demo']);self.decide(result)
        self.error(ErrorCode.FEATURE_DISABLED,self.record)

    def test_actual_result_cannot_enter_demo_return_workflow(self):
        result,_=self.record();self.decide(result,requested_action='RETURN_DOMESTIC')
        row=Submission.objects.get(pk=self.id);decision=GradingResultDecision.objects.get()
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE,returns.eligible,row,decision)

    def test_summary_and_events_use_stored_provenance(self):
        self.record();demo,_=self.demo_record(submission_id=self.second['id'],expected_revision=Submission.objects.get(pk=self.second['id']).revision)
        actual=intake.listing(self.req(self.owner))['items'][0];legacy=intake.listing(self.req(self.other))['items'][0]
        self.assertFalse(actual['result_is_demo']);self.assertTrue(legacy['result_is_demo'])
        self.assertFalse(intake.history(self.req(self.owner),self.id)['items'][0]['result_is_demo'])
        self.assertTrue(intake.history(self.req(self.other),self.second['id'])['items'][0]['result_is_demo'])

    def test_graphql_actual_record_and_owner_confirmation(self):
        self.client.force_login(self.operator)
        query='mutation($s:ID!,$r:UUID!,$v:Int!,$e:UUID!,$i:GradingResultInput!){adminRecordGradingResult(submissionId:$s,clientReference:$r,expectedRevision:$v,input:$i,recordsChecked:true,evidenceReference:$e){ok result{id source isDemo recordsChecked certificateVerified evidenceReference submissionRevision} errors{code}}}'
        values=self.input();variables=dict(s=self.id,r=str(uuid.uuid4()),v=Submission.objects.get(pk=self.id).revision,e=str(uuid.uuid4()),i=dict(receivedAt=values['received_at'].isoformat(),cards=[dict(reference='actual-1',outcome='GRADED',identityMatches=True,grade='9',certificateNumber='CERT-1')]))
        response=self.client.post('/graphql/',json.dumps(dict(query=query,variables=variables)),content_type='application/json').json()
        self.assertNotIn('errors',response);output=response['data']['adminRecordGradingResult'];self.assertTrue(output['ok'])
        self.assertFalse(output['result']['isDemo']);self.assertEqual(output['result']['source'],'OPERATOR_MANUAL')
        self.client.force_login(self.owner)
        query='mutation($s:ID!,$id:ID!,$r:UUID!,$v:Int!){decideMyGradingResult(submissionId:$s,resultId:$id,clientReference:$r,expectedRevision:$v,decision:"CONFIRM",requestedAction:"HOLD",resultReviewed:true){ok decision{isDemo actionExecuted} errors{code}}}'
        variables=dict(s=self.id,id=output['result']['id'],r=str(uuid.uuid4()),v=output['result']['submissionRevision'])
        response=self.client.post('/graphql/',json.dumps(dict(query=query,variables=variables)),content_type='application/json').json()
        self.assertTrue(response['data']['decideMyGradingResult']['ok']);self.assertFalse(response['data']['decideMyGradingResult']['decision']['isDemo'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',json.dumps(dict(query=query,variables=variables)),content_type='application/json').status_code,403)

    def test_graphql_owner_cannot_select_staff_evidence(self):
        self.record();self.client.force_login(self.owner)
        response=self.client.post('/graphql/',json.dumps(dict(query='{myGradingResults(submissionId:"%s"){evidenceReference}}'%self.id)),content_type='application/json').json()
        self.assertIn('errors',response)

    def test_public_config_exposes_both_sources_and_manual_gate(self):
        from apps.core.schema import schema
        query='{publicConfig{gradingResults{manualRecordingEnabled supportedSources}}}'
        result=schema.execute(query)
        self.assertIsNone(result.errors);self.assertTrue(result.data['publicConfig']['gradingResults']['manualRecordingEnabled'])
        self.assertEqual(result.data['publicConfig']['gradingResults']['supportedSources'],['OPERATOR_DEMO','OPERATOR_MANUAL'])
