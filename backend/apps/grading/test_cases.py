# SPDX-License-Identifier: AGPL-3.0-only
"""Private delay/missing inquiries, bounded discussions, independent gates and closed-case retention."""
import copy
import io
import os
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import cases as c
from .models import ServicePackage, Submission, SubmissionEvent, IntakeReceipt, GradingBatch, BatchMember, GradingCase, GradingCaseEvent


class GradingCaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(name,role='CUSTOMER'):
            return User.objects.create_user(name,name+'@example.test',None,display_name='Test User',role=role)
        cls.owner=user('case_owner');cls.other=user('case_other');cls.reviewer=user('case_reviewer','ADMIN')
        cls.operator=user('case_operator','ADMIN')
        cls.reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_cases'))
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='manage_grading_batches'))
        now=timezone.now()
        cls.package=ServicePackage.objects.create(code='case-standard',organization='Example Grader',name='Standard',currency='USD',
            fee_per_card=10,handling_fee=1,business_days_min=10,business_days_max=20,timeline_note='Receipt and grading.',
            included_fees='Grading.',excluded_fees='Freight.',source_note='Fictional test fees.',
            valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=10),published=True)
        cls.submission=Submission.objects.create(owner=cls.owner,client_reference=uuid.uuid4(),package=cls.package,request_digest='a'*64,
            cards=[{'reference':'declared-1','name':'Example card'}],package_snapshot={'code':'case-standard','organization':'Example Grader'},
            policy_snapshot={},fee_total=11,currency='USD',status='AT_GRADER',revision=10)
        cls.foreign=Submission.objects.create(owner=cls.other,client_reference=uuid.uuid4(),package=cls.package,request_digest='b'*64,cards=[],
            package_snapshot={'code':'case-standard','organization':'Example Grader'},policy_snapshot={},fee_total=0,currency='USD',status='RECEIPT_CONFIRMED')
        cls.receipt=IntakeReceipt.objects.create(submission=cls.submission,client_reference=uuid.uuid4(),digest='c'*64,payload={'cards':[{'reference':'actual-1'}]},
            observed_issues=[],unresolved_issues=[],submission_revision=4,recorded_by=cls.operator)
        cls.batch=GradingBatch.objects.create(code='case-batch',package_snapshot={'code':'case-standard','organization':'Example Grader'},card_count=2,
            status='DELIVERED',carrier='Example Carrier',tracking_number='TRACK-CASE',destination='Private destination',handover_note='Private internal note',created_by=cls.operator)
        BatchMember.objects.create(batch=cls.batch,submission=cls.submission,receipt=cls.receipt,cards=[{'reference':'actual-1','name':'Owner card'}])

    def setUp(self):
        p=copy.deepcopy(settings.POLICY);p['grading_cases']['enabled']=True
        self.enterContext(self.settings(POLICY=p))

    def req(self,user=None):return SimpleNamespace(user=user or self.owner)

    def open(self,ref=None,submission=None,kind='DELAYED',details='Please investigate the delayed grading progress.'):
        return c.open_case(self.req(),submission or self.submission.pk,ref or uuid.uuid4(),kind,details)[0]

    def review(self,row,status='IN_REVIEW',reason='ACKNOWLEDGED',message='We are checking the current location.',**values):
        return c.review(self.req(self.reviewer),row['id'],row['revision'],status,reason,message,**values)[0]

    def error(self,code,fn,*args,**values):
        with self.assertRaises(DomainError) as caught:fn(*args,**values)
        self.assertEqual(caught.exception.code,code)

    def policy(self,**changes):
        p=copy.deepcopy(settings.POLICY);p['grading_cases'].update(changes)
        return self.settings(POLICY=p)

    def test_create_captures_only_owner_safe_original_context(self):
        row=self.open()
        self.assertEqual(row['status'],'OPEN');self.assertEqual(row['revision'],1)
        self.assertEqual(row['context']['shipment']['tracking_number'],'TRACK-CASE')
        self.assertEqual(row['context']['receipt_id'],self.receipt.pk)
        self.assertNotIn('Private destination',str(row));self.assertNotIn('Private internal note',str(row))
        self.assertNotIn('owner_id',row)
        GradingBatch.objects.filter(pk=self.batch.pk).update(tracking_number='CHANGED')
        self.assertEqual(c.detail(self.req(),row['id'])['context']['shipment']['tracking_number'],'TRACK-CASE')
        self.assertEqual(GradingCaseEvent.objects.get().reason,'OWNER_OPENED')

    def test_replay_does_not_reopen_closed_case_or_consume_quota(self):
        ref=uuid.uuid4();row=self.open(ref)
        row=self.review(row,'RESOLVED','PROGRESS_CONFIRMED','The progress was checked and communicated.')
        repeat,changed=c.open_case(self.req(),self.submission.pk,ref,'DELAYED','Please investigate the delayed grading progress.')
        self.assertFalse(changed);self.assertEqual(repeat['status'],'RESOLVED')
        self.assertEqual(RateBucket.objects.get().count,1);self.assertEqual(GradingCase.objects.count(),1)
        self.assertEqual(GradingCaseEvent.objects.count(),2)
        self.error(ErrorCode.CONFLICT,c.open_case,self.req(),self.submission.pk,ref,'MISSING','Different concern')

    def test_active_case_unique_and_replacement_only_after_closure(self):
        row=self.open()
        self.error(ErrorCode.GRADING_CASE_ACTIVE,self.open)
        c.withdraw(self.req(),row['id'],1)
        new=self.open(kind='MISSING')
        self.assertNotEqual(new['id'],row['id'])
        self.assertEqual(GradingCase.objects.count(),2)

    def test_parent_stage_and_owner_boundaries(self):
        self.error(ErrorCode.NOT_FOUND,self.open,submission=self.foreign.pk)
        for status in ('SUBMITTED','IN_REVIEW','READY_TO_SEND','RECEIPT_REVIEW','RECEIPT_DISPUTED','CANCELLED'):
            Submission.objects.filter(pk=self.submission.pk).update(status=status)
            self.error(ErrorCode.GRADING_CASE_INELIGIBLE,self.open)
        self.assertEqual(GradingCase.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)

    def test_case_access_private_and_staff_permission_separate(self):
        row=self.open()
        for fn in (c.detail,c.history):self.error(ErrorCode.NOT_FOUND,fn,self.req(self.other),row['id'])
        self.error(ErrorCode.NOT_FOUND,c.reply,self.req(self.other),row['id'],1,'Foreign reply')
        self.assertEqual(c.listing(self.req(self.other))['items'],[])
        for user in (self.owner,self.operator):
            self.error(ErrorCode.AUTH_FORBIDDEN,c.detail,self.req(user),row['id'],staff=True)
            self.error(ErrorCode.AUTH_FORBIDDEN,c.review,self.req(user),row['id'],1,'IN_REVIEW','ACKNOWLEDGED','Checking')
        self.owner.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_cases'))
        self.error(ErrorCode.AUTH_FORBIDDEN,c.listing,self.req(),staff=True)
        self.assertEqual(c.detail(self.req(self.reviewer),row['id'],staff=True)['owner_id'],self.owner.pk)

    def test_anonymous_inactive_and_feature_disabled(self):
        self.error(ErrorCode.AUTH_REQUIRED,c.listing,self.req(AnonymousUser()))
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.open)
        User.objects.filter(pk=self.owner.pk).update(is_active=True)
        row=self.open()
        with self.policy(enabled=False):
            self.error(ErrorCode.FEATURE_DISABLED,c.detail,self.req(),row['id'])
            self.error(ErrorCode.FEATURE_DISABLED,c.review,self.req(self.reviewer),row['id'],1,'IN_REVIEW','ACKNOWLEDGED','Checking')

    def test_cases_independent_of_guide_intake_receipt_and_batch_switches(self):
        p=copy.deepcopy(settings.POLICY)
        for key in ('grading_guide','grading_submissions','grading_receipts','grading_batches'):p[key]['enabled']=False
        with self.settings(POLICY=p):
            row=self.open();row=self.review(row)
            self.assertEqual(c.detail(self.req(),row['id'])['status'],'IN_REVIEW')

    def test_investigation_reply_followup_and_private_notes(self):
        row=self.open();followup=timezone.now()+timedelta(days=1)
        reviewed=self.review(row,reason='UPDATE_REQUESTED',message='Please clarify when you last received an update.',internal_note='Private carrier contact details',next_update_at=followup)
        self.assertEqual(reviewed['next_update_at'],followup)
        replied,changed=c.reply(self.req(),row['id'],2,'The last update was before the expected service window.')
        self.assertTrue(changed);self.assertEqual(replied['revision'],3)
        self.assertEqual(replied['next_update_at'],followup)
        owner=c.history(self.req(),row['id'])['items']
        self.assertNotIn('internal_note',owner[1]);self.assertNotIn('actor_id',owner[1])
        self.assertNotIn('Private carrier contact details',str(owner))
        admin=c.history(self.req(self.reviewer),row['id'],staff=True)['items']
        self.assertEqual(admin[1]['internal_note'],'Private carrier contact details')
        self.assertEqual(owner[0]['reason'],'OWNER_MESSAGE')

    def test_closed_case_state_and_stale_revision_cannot_append_or_overwrite(self):
        row=self.open();reviewed=self.review(row)
        self.error(ErrorCode.CONFLICT,c.reply,self.req(),row['id'],1,'Stale reply')
        self.error(ErrorCode.CONFLICT,c.withdraw,self.req(),row['id'],1)
        closed=self.review(reviewed,'DISMISSED','NO_ISSUE','The reported progress is within the verified service window.')
        self.assertIsNotNone(closed['closed_at']);self.assertIsNone(closed['next_update_at'])
        self.error(ErrorCode.GRADING_CASE_STATE,c.reply,self.req(),row['id'],3,'Late reply')
        self.error(ErrorCode.GRADING_CASE_STATE,c.review,self.req(self.reviewer),row['id'],3,'IN_REVIEW','STATUS_UPDATE','Cannot reopen')
        self.error(ErrorCode.GRADING_CASE_STATE,c.withdraw,self.req(),row['id'],3)

    def test_withdrawal_only_closes_support_case(self):
        row=self.open();withdrawn,changed=c.withdraw(self.req(),row['id'],1,'No further assistance is needed.')
        self.assertTrue(changed);self.assertEqual(withdrawn['status'],'WITHDRAWN')
        self.assertFalse(c.withdraw(self.req(),row['id'],2)[1])
        self.assertEqual(Submission.objects.get(pk=self.submission.pk).status,'AT_GRADER')
        self.assertEqual(GradingBatch.objects.get(pk=self.batch.pk).status,'DELIVERED')
        self.assertEqual(SubmissionEvent.objects.count(),0)

    def test_no_physical_or_financial_state_changes_or_external_activity(self):
        before_submission=list(Submission.objects.values());before_batch=list(GradingBatch.objects.values());before_members=list(BatchMember.objects.values())
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected Saleor access')):
            row=self.open(kind='MISSING');self.review(row,'RESOLVED','LOCATION_CONFIRMED','The location was checked by the operator.',internal_note='Internal evidence reference')
            c.history(self.req(),row['id'])
        self.assertEqual(list(Submission.objects.values()),before_submission)
        self.assertEqual(list(GradingBatch.objects.values()),before_batch);self.assertEqual(list(BatchMember.objects.values()),before_members)
        # This TestCase forbids activity DB access; support actions must not collect events.

    def test_followup_dates_and_review_reason_validation(self):
        row=self.open()
        for status,reason,at in (('IN_REVIEW','WRONG',None),('RESOLVED','PROGRESS_CONFIRMED',timezone.now()+timedelta(days=1)),
            ('IN_REVIEW','ACKNOWLEDGED',timezone.now()-timedelta(seconds=1)),('IN_REVIEW','ACKNOWLEDGED',timezone.now()+timedelta(days=31)),
            ('IN_REVIEW','ACKNOWLEDGED',timezone.now().replace(tzinfo=None))):
            self.error(ErrorCode.VALIDATION_INVALID,c.review,self.req(self.reviewer),row['id'],1,status,reason,'Checking',next_update_at=at)
        self.error(ErrorCode.VALIDATION_INVALID,c.review,self.req(self.reviewer),row['id'],1,'IN_REVIEW','ACKNOWLEDGED','')

    def test_self_review_forbidden(self):
        Submission.objects.filter(pk=self.submission.pk).update(owner=self.reviewer)
        row=c.open_case(self.req(self.reviewer),self.submission.pk,uuid.uuid4(),'DELAYED','Please check the delay.')[0]
        self.error(ErrorCode.AUTH_FORBIDDEN,c.review,self.req(self.reviewer),row['id'],1,'IN_REVIEW','ACKNOWLEDGED','Checking')

    def test_rate_budgets_replay_and_reply_budget_rollback(self):
        with self.policy(cases_per_window=1,messages_per_window=1):
            ref=uuid.uuid4();row=self.open(ref);self.open(ref)
            c.reply(self.req(),row['id'],1,'First clarification')
            self.error(ErrorCode.RATE_LIMITED,c.reply,self.req(),row['id'],2,'Second clarification')
            c.withdraw(self.req(),row['id'],2)
            self.error(ErrorCode.RATE_LIMITED,self.open)
            RateBucket.objects.update(resets_at=timezone.now())
            self.open()

    def test_active_case_limit_and_update_limit_still_allow_closure(self):
        row=self.open()
        Submission.objects.filter(pk=self.foreign.pk).update(owner=self.owner)
        with self.policy(max_open_cases=1):self.error(ErrorCode.GRADING_CASE_LIMIT,self.open,submission=self.foreign.pk)
        with self.policy(max_updates=1):
            self.error(ErrorCode.GRADING_CASE_UPDATE_LIMIT,c.reply,self.req(),row['id'],1,'More information')
            self.error(ErrorCode.GRADING_CASE_UPDATE_LIMIT,self.review,row)
            closed=self.review(row,'RESOLVED','INVESTIGATION_COMPLETED','The investigation and explanation were completed.')
            self.assertEqual(closed['status'],'RESOLVED')

    def test_validation_unknown_ids_and_normalization(self):
        for details in ('','\x00','\ud800','x'*3001):self.error(ErrorCode.VALIDATION_INVALID,self.open,details=details)
        self.error(ErrorCode.VALIDATION_INVALID,self.open,ref='not-uuid')
        self.error(ErrorCode.VALIDATION_INVALID,self.open,kind='OTHER')
        self.error(ErrorCode.VALIDATION_INVALID,self.open,submission='9'*20)
        row=self.open(details='  Cafe\u0301 delay\r\nPlease check.  ')
        self.assertEqual(row['details'],'Café delay\nPlease check.')
        self.assertEqual(RateBucket.objects.get().count,1)

    def test_pagination_filters_and_summary_does_not_return_details(self):
        row=self.open();c.withdraw(self.req(),row['id'],1);row2=self.open(kind='MISSING')
        first=c.listing(self.req(),first=1)
        self.assertTrue(first['has_next_page']);self.assertNotIn('details',first['items'][0]);self.assertNotIn('context',first['items'][0])
        self.assertEqual(c.listing(self.req(),before_id=first['end_id'])['items'][0]['id'],row['id'])
        self.assertEqual(c.listing(self.req(),kind='MISSING')['items'][0]['id'],row2['id'])
        self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(),first=21)
        self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(),status='CANCELLED')
        self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(),before_id='-1')

    def test_audit_failure_rolls_back_case_budget_reply_and_review(self):
        with patch.object(GradingCaseEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):self.open()
        self.assertEqual(GradingCase.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)
        row=self.open()
        with patch.object(GradingCaseEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):c.reply(self.req(),row['id'],1,'More information')
            with self.assertRaises(RuntimeError):self.review(row)
            with self.assertRaises(RuntimeError):c.withdraw(self.req(),row['id'],1)
        saved=GradingCase.objects.get();self.assertEqual(saved.status,'OPEN');self.assertEqual(saved.revision,1)
        self.assertEqual(GradingCaseEvent.objects.count(),1);self.assertEqual(RateBucket.objects.count(),1)

    def test_retention_hides_closed_cases_but_preserves_open_investigations(self):
        ref=uuid.uuid4();row=self.open(ref);c.withdraw(self.req(),row['id'],1)
        expired=timezone.now()-timedelta(days=366)
        GradingCase.objects.filter(pk=row['id']).update(closed_at=expired,created_at=expired)
        self.error(ErrorCode.NOT_FOUND,c.detail,self.req(),row['id'])
        self.error(ErrorCode.GRADING_CASE_EXPIRED,self.open,ref)
        active=self.open(kind='MISSING');GradingCase.objects.filter(pk=active['id']).update(created_at=expired)
        with self.policy(enabled=False):self.assertEqual(c.prune(),1)
        self.assertTrue(GradingCase.objects.filter(pk=active['id']).exists())
        self.assertEqual(GradingCaseEvent.objects.count(),1)
        self.assertTrue(Submission.objects.filter(pk=self.submission.pk).exists());self.assertTrue(GradingBatch.objects.filter(pk=self.batch.pk).exists())
        buffer=io.StringIO();call_command('prune_grading_cases',stdout=buffer)
        self.assertIn('removed: 0',buffer.getvalue())

    def test_database_constraints_and_policy_bounds(self):
        row=self.open();model=GradingCase.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            GradingCase.objects.create(owner=self.owner,submission=self.submission,client_reference=uuid.uuid4(),digest='x'*64,kind='MISSING',details='Different',context={})
        for changes in ({'kind':'OTHER'},{'status':'RESOLVED'},{'closed_at':timezone.now()}):
            with self.assertRaises(IntegrityError),transaction.atomic():GradingCase.objects.filter(pk=row['id']).update(**changes)
        with self.assertRaises(IntegrityError),transaction.atomic():GradingCaseEvent.objects.create(case=model,actor=self.owner,status='OPEN',reason='OWNER_OPENED',revision=1)
        for key,value in (('ENABLED','maybe'),('DETAILS_MAX_LENGTH','5001'),('MESSAGE_MAX_LENGTH','2001'),('PAGE_SIZE','101'),('MAX_OPEN_CASES','101'),
            ('CASES_PER_WINDOW','101'),('MESSAGES_PER_WINDOW','101'),('MAX_UPDATES','1001'),('WINDOW_SECONDS','86401'),('CLOSED_RETENTION_DAYS','3651'),('MAX_FOLLOWUP_DAYS','91')):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_GRADING_CASES_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_full_case_workflow_and_private_history(self):
        self.client.force_login(self.owner)
        query='mutation($id:ID!,$ref:UUID!){openMyGradingCase(submissionId:$id,clientReference:$ref,kind:"MISSING",details:"Please investigate the missing grading update."){ok changed case{id status revision context} errors{code field}}}'
        v={'id':str(self.submission.pk),'ref':str(uuid.uuid4())};result=self.api(query,v)
        self.assertNotIn('errors',result);payload=result['data']['openMyGradingCase'];self.assertTrue(payload['ok'],payload)
        row=payload['case'];self.assertFalse(self.api(query,v)['data']['openMyGradingCase']['changed'])
        self.client.force_login(self.reviewer)
        result=self.api('mutation($id:ID!){reviewGradingCase(id:$id,expectedRevision:1,status:"IN_REVIEW",reason:"ACKNOWLEDGED",message:"We are checking.",internalNote:"Private operational details"){ok case{status revision ownerId} errors{code}}}',{'id':row['id']})
        self.assertEqual(result['data']['reviewGradingCase']['case']['status'],'IN_REVIEW')
        self.client.force_login(self.owner)
        result=self.api('mutation($id:ID!){addMyGradingCaseMessage(id:$id,expectedRevision:2,message:"The last expected update was not received."){ok case{revision} errors{code}}}',{'id':row['id']})
        self.assertEqual(result['data']['addMyGradingCaseMessage']['case']['revision'],3)
        result=self.api('query($id:ID!){myGradingCaseHistory(id:$id){items{message reason revision}} publicConfig{gradingCases{enabled maxOpenCases}}}',{'id':row['id']})
        self.assertNotIn('Private operational details',str(result))
        self.assertTrue(result['data']['publicConfig']['gradingCases']['enabled'])
        result=self.api('query($id:ID!){myGradingCaseHistory(id:$id){items{internalNote}}}',{'id':row['id']})
        self.assertIn('errors',result)
        self.client.force_login(self.other)
        result=self.api('query($id:ID!){myGradingCase(id:$id){details}}',{'id':row['id']})
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',{'query':query,'variables':v},content_type='application/json').status_code,403)
