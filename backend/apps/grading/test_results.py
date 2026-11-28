# SPDX-License-Identifier: AGPL-3.0-only
"""Private manifest-bound demo results, immutable revisions and explicit owner decisions."""
import copy
import json
import os
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import results as r, batches as b, submissions as intake
from .models import Submission, SubmissionEvent, GradingResult, GradingResultDecision, GradingBatch, BatchMember
from . import test_batches as batch_fixture


class GradingResultTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        batch_fixture.BatchTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='record_grading_results'))

    req=batch_fixture.BatchTests.req
    raw=batch_fixture.BatchTests.raw
    confirm_intake=batch_fixture.BatchTests.confirm
    proof=batch_fixture.BatchTests.proof
    dispatch_values=batch_fixture.BatchTests.dispatch_values
    dispatch=batch_fixture.BatchTests.dispatch
    error=batch_fixture.BatchTests.error

    def setUp(self):
        p=copy.deepcopy(settings.POLICY)
        p['grading_submissions'].update(enabled=True,intake_instructions='Actual receiving location.',responsibility_notice='Shipping and custody terms.')
        p['grading_receipts']['enabled']=True;p['grading_batches'].update(enabled=True,minimum_cards=1)
        p['grading_results']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.first=self.confirm_intake(self.owner);self.second=self.confirm_intake(self.other)
        batch,_=b.create(self.req(),'result-test-batch',[self.first['id'],self.second['id']])
        batch=self.dispatch(batch)
        self.batch=b.progress(self.req(),batch['id'],uuid.uuid4(),batch['revision'],'DELIVERED',timezone.now(),'Demo arrival at grader.')[0]
        self.id=self.first['id']

    def input(self,**changes):
        values=dict(received_at=timezone.now(),carrier='Demo Return Carrier',tracking_number='DEMO-RETURN',public_message='Demo results received.',
            cards=[dict(reference='actual-1',outcome='GRADED',identity_matches=True,grade='9',certificate_number='DEMO-CERT-1',reason='',notes='Unverified demonstration.')])
        values.update(changes);return values

    def record(self,**changes):
        values=dict(submission_id=self.id,client_reference=uuid.uuid4(),expected_revision=Submission.objects.get(pk=self.id).revision,
            input=self.input(),demo_accepted=True,internal_note='Private result review note.')
        values.update(changes)
        return r.record(self.req(),**values)

    def decide(self,result,**changes):
        values=dict(submission_id=self.id,result_id=result['id'],client_reference=uuid.uuid4(),expected_revision=result['submission_revision'],
            decision='CONFIRM',demo_accepted=True,requested_action='HOLD',message='')
        values.update(changes)
        return r.decide(self.req(self.owner),**values)

    def test_full_demo_return_acknowledgment_and_followup_intent(self):
        result,changed=self.record();self.assertTrue(changed)
        self.assertEqual(result['source'],'OPERATOR_DEMO');self.assertTrue(result['is_demo']);self.assertFalse(result['certificate_verified'])
        self.assertEqual(result['cards'][0]['name'],self.owner.username+' card')
        self.assertTrue(result['can_confirm']);self.assertEqual(result['submission_status'],'RESULT_REVIEW')
        decision,changed=self.decide(result);self.assertTrue(changed);self.assertEqual(decision['requested_action'],'HOLD')
        self.assertFalse(decision['action_executed']);self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_CONFIRMED')
        self.assertEqual(GradingBatch.objects.get().status,'DELIVERED');self.assertEqual(BatchMember.objects.filter(active=True).count(),2)
        event=intake.history(self.req(self.owner),self.id)['items'][0]
        self.assertTrue(event['result_is_demo']);self.assertTrue(intake.detail(self.req(self.owner),self.id)['result_is_demo']);self.assertEqual(event['result_id'],result['id']);self.assertEqual(event['reason'],'RESULTS_CONFIRMED')

    def test_owner_projection_hides_internal_notes_and_other_member(self):
        self.record()
        value=r.history(self.req(self.owner),self.id)[0]
        self.assertNotIn('internal_note',value);self.assertNotIn('recorded_by_id',value)
        self.assertNotIn(self.other.username,str(value));self.assertNotIn('Private result review note.',str(value))
        self.error(ErrorCode.NOT_FOUND,r.history,self.req(self.other),self.id)
        self.assertEqual(r.history(self.req(self.operator),self.id,staff=True)[0]['internal_note'],'Private result review note.')
        self.assertEqual(r.history(self.req(self.other),self.second['id']),[])

    def test_result_permission_is_independent_from_receipt_batch_or_role(self):
        self.error(ErrorCode.AUTH_FORBIDDEN,r.history,self.req(self.warehouse),self.id,staff=True)
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='record_grading_results'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)
        self.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='record_grading_results'))
        self.operator.role='CUSTOMER';self.operator.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)

    def test_no_self_record_or_self_staff_access(self):
        self.owner.role='ADMIN';self.owner.save()
        self.owner.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='record_grading_results'))
        self.error(ErrorCode.AUTH_FORBIDDEN,r.history,self.req(self.owner),self.id,staff=True)
        self.error(ErrorCode.AUTH_FORBIDDEN,r.record,self.req(self.owner),self.id,uuid.uuid4(),1,self.input(),True)

    def test_report_and_owner_uuid_retries_are_immutable(self):
        ref=uuid.uuid4();values=self.input();first,_=self.record(client_reference=ref,input=values)
        same,changed=self.record(client_reference=ref,input=values,expected_revision=1)
        self.assertFalse(changed);self.assertEqual(same['id'],first['id']);self.assertEqual(GradingResult.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.record,client_reference=ref,input=values,internal_note='Changed')
        nonce=uuid.uuid4();decision,_=self.decide(first,client_reference=nonce)
        same,changed=self.decide(first,client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(decision,same)
        self.error(ErrorCode.CONFLICT,self.decide,first,client_reference=nonce,requested_action='LIST_FOR_SALE')
        self.assertEqual(GradingResultDecision.objects.count(),1)

    def test_stale_revisions_and_superseded_report_are_rejected(self):
        first,_=self.record()
        self.error(ErrorCode.CONFLICT,self.record,expected_revision=1)
        second,_=self.record()
        self.error(ErrorCode.CONFLICT,self.decide,first,expected_revision=second['submission_revision'])
        reports=r.history(self.req(self.owner),self.id)
        self.assertEqual([x['version'] for x in reports],[2,1]);self.assertFalse(reports[1]['is_latest']);self.assertFalse(reports[1]['can_confirm'])

    def test_dispute_requires_new_report_before_confirmation(self):
        first,_=self.record()
        self.decide(first,decision='DISPUTE',requested_action='',message='The certificate label differs from my card.')
        self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_DISPUTED')
        self.error(ErrorCode.GRADING_RESULT_STATE,self.decide,first,expected_revision=Submission.objects.get(pk=self.id).revision)
        second,_=self.record();self.assertEqual(second['version'],2)
        self.decide(second,requested_action='RETURN_DOMESTIC')
        self.assertEqual(GradingResultDecision.objects.count(),2)
        self.error(ErrorCode.GRADING_RESULT_STATE,self.record)

    def test_missing_and_mismatched_cards_block_confirmation(self):
        values=self.input();values['cards'][0].update(outcome='NOT_RETURNED',grade='',certificate_number='',identity_matches=False,reason='Missing from demo parcel.')
        result,_=self.record(input=values)
        self.assertEqual({x['code'] for x in result['unresolved_issues']},{'CARD_NOT_RETURNED','IDENTITY_MISMATCH'})
        self.assertFalse(result['can_confirm']);self.error(ErrorCode.GRADING_RESULT_UNRESOLVED,self.decide,result)
        fixed,_=self.record();self.assertEqual(fixed['unresolved_issues'],[]);self.decide(fixed)
        self.assertTrue(GradingResult.objects.get(pk=result['id']).unresolved_issues)

    def test_ungraded_physical_card_can_be_acknowledged_without_fake_grade(self):
        values=self.input();values['cards'][0].update(outcome='UNGRADED',grade='',certificate_number='',reason='Demo grader declined this service.')
        result,_=self.record(input=values);self.assertTrue(result['cards'][0]['received']);self.assertTrue(result['can_confirm'])
        self.decide(result,requested_action='LIST_FOR_SALE')

    def test_manifest_exact_coverage_and_invalid_grade_data(self):
        baseline=self.input();invalid=[]
        row=copy.deepcopy(baseline);row['cards']=[];invalid.append(row)
        row=copy.deepcopy(baseline);row['cards']*=2;invalid.append(row)
        row=copy.deepcopy(baseline);row['cards'][0]['reference']='foreign-card';invalid.append(row)
        for field,value in (('grade',''),('certificate_number',''),('outcome','APPROVED'),('identity_matches',1),('notes',None),('grade','x'*41)):
            row=copy.deepcopy(baseline);row['cards'][0][field]=value;invalid.append(row)
        row=copy.deepcopy(baseline);row['cards'][0]['outcome']='UNGRADED';invalid.append(row)
        row=copy.deepcopy(baseline);row['cards'][0]['extra']='unknown';invalid.append(row)
        for values in invalid:self.error(ErrorCode.VALIDATION_INVALID,self.record,input=values)
        self.assertFalse(GradingResult.objects.exists());self.assertEqual(Submission.objects.get(pk=self.id).status,'AT_GRADER')

    def test_timestamp_validation_and_feature_gates(self):
        for date in (timezone.now()+timedelta(days=1),timezone.now()-timedelta(days=2),timezone.now().replace(tzinfo=None),None):
            self.error(ErrorCode.VALIDATION_INVALID,self.record,input=self.input(received_at=date))
        p=copy.deepcopy(settings.POLICY);p['grading_results']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.record)
        self.error(ErrorCode.GRADING_RESULT_ACK_REQUIRED,self.record,demo_accepted=False)

    def test_result_access_does_not_depend_on_other_grading_feature_switches(self):
        self.record();p=copy.deepcopy(settings.POLICY)
        for key in ('grading_submissions','grading_receipts','grading_batches','grading_cases','grading_guide'):p[key]['enabled']=False
        with self.settings(POLICY=p):self.assertEqual(len(r.history(self.req(self.owner),self.id)),1)

    def test_inactive_identity_and_revoked_permissions_checked_on_retry(self):
        ref=uuid.uuid4();values=self.input();self.record(client_reference=ref,input=values)
        self.operator.user_permissions.clear()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record,client_reference=ref,input=values)
        self.owner.is_active=False;self.owner.save()
        self.error(ErrorCode.AUTH_REQUIRED,r.history,self.req(self.owner),self.id)
        self.error(ErrorCode.AUTH_REQUIRED,r.history,self.req(AnonymousUser()),self.id)

    def test_not_delivered_or_unallocated_submission_cannot_be_received(self):
        GradingBatch.objects.filter(pk=self.batch['id']).update(status='IN_TRANSIT')
        self.error(ErrorCode.GRADING_RESULT_STATE,self.record)
        BatchMember.objects.filter(submission_id=self.id).update(active=False)
        self.error(ErrorCode.GRADING_RESULT_STATE,self.record)

    def test_confirmation_requires_explicit_demo_and_valid_choice(self):
        result,_=self.record()
        self.error(ErrorCode.GRADING_RESULT_ACK_REQUIRED,self.decide,result,demo_accepted=False)
        for changes in (dict(requested_action=''),dict(requested_action=None),dict(requested_action='SHIP_NOW'),dict(decision='DISPUTE',requested_action='',message='')):
            self.error(ErrorCode.VALIDATION_INVALID,self.decide,result,**changes)
        self.error(ErrorCode.NOT_FOUND,r.decide,self.req(self.other),self.id,result['id'],uuid.uuid4(),result['submission_revision'],'CONFIRM',True,'HOLD')

    def test_version_limit_and_failed_event_rollback(self):
        result,_=self.record();p=copy.deepcopy(settings.POLICY);p['grading_results']['max_versions']=1
        with self.settings(POLICY=p):self.error(ErrorCode.GRADING_RESULT_LIMIT,self.record)
        before=Submission.objects.get(pk=self.id).revision
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.record()
            with self.assertRaises(RuntimeError):self.decide(result)
        self.assertEqual(GradingResult.objects.count(),1);self.assertFalse(GradingResultDecision.objects.exists())
        self.assertEqual(Submission.objects.get(pk=self.id).revision,before)

    def test_new_report_cannot_backdate_the_previous_return_observation(self):
        values=self.input();self.record(input=values)
        values['received_at']-=timedelta(microseconds=1)
        self.error(ErrorCode.VALIDATION_INVALID,self.record,input=values)

    def test_multiple_manifest_cards_require_distinct_certificate_references(self):
        member=BatchMember.objects.get(submission_id=self.id)
        member.cards.append({**member.cards[0],'reference':'actual-2','name':'Second demo card'});member.save()
        values=self.input();values['cards'].append({**values['cards'][0],'reference':'actual-2'})
        self.error(ErrorCode.VALIDATION_INVALID,self.record,input=values)
        values['cards'][1]['certificate_number']='DEMO-CERT-2'
        result,_=self.record(input=values);self.assertEqual(len(result['cards']),2)
        self.decide(result)

    def test_case_access_and_submission_filters_continue_after_result_recording(self):
        from . import cases
        result,_=self.record()
        self.assertEqual(intake.listing(self.req(self.owner),status='RESULT_REVIEW')['items'][0]['id'],self.id)
        p=copy.deepcopy(settings.POLICY);p['grading_cases']['enabled']=True
        with self.settings(POLICY=p):
            case,_=cases.open_case(self.req(self.owner),self.id,uuid.uuid4(),'MISSING','Please investigate the demo return contents.')
        self.assertEqual(case['submission_id'],self.id)
        self.assertEqual(GradingResult.objects.get().pk,result['id'])

    def test_policy_limits_and_db_uniqueness(self):
        with patch.dict(os.environ,{'POLICY_GRADING_RESULTS_MAX_VERSIONS':'21'}),self.assertRaises(ImproperlyConfigured):load_policy()
        result,_=self.record();row=GradingResult.objects.get(pk=result['id']);row.pk=None
        with self.assertRaises(IntegrityError),transaction.atomic():row.save(force_insert=True)

    def test_graphql_owner_workflow_and_csrf(self):
        self.client.force_login(self.operator)
        query='mutation($s:ID!,$r:UUID!,$v:Int!,$i:GradingResultInput!){adminRecordDemoGradingResult(submissionId:$s,clientReference:$r,expectedRevision:$v,input:$i,demoAccepted:true){ok changed result{id version submissionRevision source isDemo canConfirm} errors{code}}}'
        values=self.input();variables={'s':self.id,'r':str(uuid.uuid4()),'v':Submission.objects.get(pk=self.id).revision,
            'i':{'receivedAt':values['received_at'].isoformat(),'cards':[{'reference':'actual-1','outcome':'GRADED','identityMatches':True,'grade':'9','certificateNumber':'DEMO-CERT-1'}]}}
        response=self.client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').json()
        self.assertNotIn('errors',response);self.assertTrue(response['data']['adminRecordDemoGradingResult']['ok'])
        report=response['data']['adminRecordDemoGradingResult']['result']
        self.client.force_login(self.owner)
        query='mutation($s:ID!,$id:ID!,$r:UUID!,$v:Int!){decideMyDemoGradingResult(submissionId:$s,resultId:$id,clientReference:$r,expectedRevision:$v,decision:"CONFIRM",requestedAction:"HOLD",demoAccepted:true){ok decision{requestedAction actionExecuted isDemo} errors{code}}}'
        variables={'s':self.id,'id':report['id'],'r':str(uuid.uuid4()),'v':report['submissionRevision']}
        response=self.client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').json()
        self.assertTrue(response['data']['decideMyDemoGradingResult']['ok'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').status_code,403)
        response=self.client.post('/graphql/',json.dumps({'query':'{myGradingResults(submissionId:"%s"){internalNote}}'%self.id}),content_type='application/json').json()
        self.assertIn('errors',response)
