# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only local grading overview, source-gate coverage, explicit demo provenance and read-only composition."""
import copy
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.warehouse.models import Holding
from apps.stores.models import Store
from . import progress as s, test_cases as fixture
from .models import (GradingResult, GradingResultDecision, BatchMember, GradingReturnBatch,
                     GradingReturnRequest, GradingListingRequest, GradingCase)


class GradingProgressTests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.GradingCaseTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))
        for key in ('grading_submissions','grading_receipts','grading_batches','grading_results','grading_returns','warehouse','grading_listings','grading_cases'):
            settings.POLICY[key]['enabled'] = True

    def req(self,user=None):return SimpleNamespace(user=user or self.owner)
    def overview(self):return s.overview(self.req(),self.submission.pk)
    def sections(self):return {value['key']:value for value in self.overview()['components']}
    def error(self,code,fn,*args,**values):
        with self.assertRaises(DomainError) as caught:fn(*args,**values)
        self.assertEqual(caught.exception.code,code)

    def report(self, mode='MANUAL'):
        version = GradingResult.objects.filter(submission=self.submission).count()+1
        return GradingResult.objects.create(submission=self.submission,member=BatchMember.objects.get(submission=self.submission),
            client_reference=uuid.uuid4(),digest='result',version=version,submission_revision=100+version,
            payload={'cards':[{'certificate_number':'PRIVATE-CERTIFICATE','notes':'PRIVATE-RESULT-NOTE'}]},unresolved_issues=[],
            recorded_by=self.operator,mode=mode,records_checked=mode=='MANUAL',evidence_reference=uuid.uuid4() if mode=='MANUAL' else None,
            internal_note='PRIVATE-RESULT-STAFF-NOTE')

    def domestic(self, **changes):
        report = self.report()
        decision = GradingResultDecision.objects.create(result=report,owner=self.owner,client_reference=uuid.uuid4(),digest='decision',
            decision='CONFIRM',requested_action='RETURN_DOMESTIC',submission_revision=200)
        values = dict(submission=self.submission,decision=decision,owner=self.owner,client_reference=uuid.uuid4(),digest='return',
            address_id_snapshot=12,address_snapshot={'street_line1':'PRIVATE-ADDRESS','phone_number':'PRIVATE-PHONE'},card_references=['actual-1'],
            status='IN_TRANSIT',revision=3,carrier='Carrier',tracking_number='PRIVATE-TRACKING',last_observed_at=timezone.now(),mode='MANUAL')
        values.update(changes);return GradingReturnRequest.objects.create(**values)

    def test_sections_distinguish_present_data_from_workflows_not_started(self):
        sections = self.sections(); self.assertEqual(len(sections),8)
        self.assertEqual(sections['INTAKE_RECEIPT']['availability'],'AVAILABLE')
        self.assertEqual(sections['OUTBOUND_TO_GRADER']['latest']['id'],self.batch.pk)
        self.assertEqual(sections['OUTBOUND_TO_GRADER']['status_counts'],[dict(status='DELIVERED',count=1)])
        for key in ('RETURN_TO_PLATFORM','GRADING_RESULT','RETURN_TO_OWNER','STORAGE','LISTING','SUPPORT'):
            self.assertEqual(sections[key]['availability'],'NOT_STARTED');self.assertEqual(sections[key]['total_count'],0)
            self.assertIsNone(sections[key]['latest'])

    def test_owner_boundary_has_no_reviewer_or_superuser_bypass(self):
        self.error(ErrorCode.NOT_FOUND,s.overview,self.req(self.other),self.submission.pk)
        self.reviewer.is_superuser=True; self.reviewer.save()
        self.error(ErrorCode.NOT_FOUND,s.overview,self.req(self.reviewer),self.submission.pk)
        self.error(ErrorCode.VALIDATION_INVALID,s.overview,self.req(),'https://example.test/submission')
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.overview)

    def test_disabled_source_is_unavailable_with_null_count_even_when_data_exists(self):
        self.report(); settings.POLICY['grading_receipts']['enabled']=False; settings.POLICY['grading_results']['enabled']=False
        sections = self.sections()
        for key in ('INTAKE_RECEIPT','GRADING_RESULT'):
            self.assertEqual(sections[key]['availability'],'FEATURE_DISABLED');self.assertIsNone(sections[key]['total_count'])
            self.assertIsNone(sections[key]['latest']); self.assertIsNone(sections[key]['status_counts'])
        self.assertEqual(sections['OUTBOUND_TO_GRADER']['availability'],'AVAILABLE')

    def test_root_submission_gate_applies_to_entire_overview(self):
        settings.POLICY['grading_submissions']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.overview)

    def test_latest_demo_and_manual_result_provenance_comes_from_stored_mode(self):
        result = self.report('DEMO'); data = self.sections()['GRADING_RESULT']
        self.assertTrue(data['latest']['is_demo']); self.assertEqual(data['latest']['source'],'OPERATOR_DEMO')
        self.assertEqual(data['latest']['version'],result.version); self.assertIsNone(data['latest']['revision'])
        self.assertEqual(data['latest']['status'],'AWAITING_OWNER_REVIEW')
        self.assertNotIn('PRIVATE-CERTIFICATE',str(data)); self.assertNotIn('PRIVATE-RESULT-STAFF-NOTE',str(data))

    def test_result_choice_is_an_intention_without_creating_downstream_records(self):
        result = self.report()
        GradingResultDecision.objects.create(result=result,owner=self.owner,client_reference=uuid.uuid4(),digest='choice',
            decision='CONFIRM',requested_action='HOLD',submission_revision=201)
        sections = self.sections(); latest = sections['GRADING_RESULT']['latest']
        self.assertEqual((latest['status'],latest['requested_action']),('CONFIRM','HOLD'));self.assertFalse(latest['is_demo'])
        self.assertEqual(sections['STORAGE']['availability'],'NOT_STARTED'); self.assertFalse(Holding.objects.exists())

    def test_domestic_summary_has_no_address_tracking_proof_or_certificate(self):
        self.domestic(); output = self.overview()
        latest = {row['key']:row for row in output['components']}['RETURN_TO_OWNER']['latest']
        self.assertEqual((latest['status'],latest['source'],latest['is_demo']),('IN_TRANSIT','GRADING_RETURN_MANUAL',False))
        for value in ('PRIVATE-ADDRESS','PRIVATE-PHONE','PRIVATE-TRACKING','PRIVATE-CERTIFICATE','PRIVATE-RESULT-NOTE'):
            self.assertNotIn(value,str(output))

    def test_expired_domestic_source_returns_expired_not_fake_empty_or_old_payload(self):
        self.domestic(status='OWNER_CONFIRMED',closed_at=timezone.now()-timedelta(days=2),private_expires_at=timezone.now()-timedelta(days=1))
        section = self.sections()['RETURN_TO_OWNER']
        self.assertEqual(section['availability'],'EXPIRED'); self.assertIsNone(section['latest']); self.assertIsNone(section['total_count'])

    def test_international_return_remains_readable_with_intake_disabled_and_expires_by_fixed_deadline(self):
        now=timezone.now()
        parcel=GradingReturnBatch.objects.create(outbound=self.batch,created_by=self.operator,client_reference=uuid.uuid4(),digest='parcel',
            manifest=[dict(submission_id=self.submission.pk,owner_id=self.owner.pk,card_references=['actual-1'])],
            carrier='Carrier',tracking_number='PRIVATE-INTERNATIONAL-TRACK',dispatched_at=now,last_observed_at=now)
        settings.POLICY['grading_return_batches']['enabled']=False
        self.assertEqual(self.sections()['RETURN_TO_PLATFORM']['availability'],'AVAILABLE')
        GradingReturnBatch.objects.filter(pk=parcel.pk).update(status='RECEIVED',private_expires_at=now-timedelta(seconds=1))
        self.assertEqual(self.sections()['RETURN_TO_PLATFORM']['availability'],'EXPIRED')

    def test_storage_and_listing_sources_use_gates_and_retained_counts(self):
        result=self.report()
        holding=Holding.objects.create(submission=self.submission,result=result,owner=self.owner,client_reference=uuid.uuid4(),digest='holding',
            contract={},cards=[],currency='USD',total_days=30)
        section=self.sections()['STORAGE'];self.assertEqual(section['status_counts'],[dict(status='REQUESTED',count=1)])
        self.assertEqual(section['latest']['source'],'MANUAL_WAREHOUSE')
        settings.POLICY['warehouse']['enabled']=False; self.assertEqual(self.sections()['STORAGE']['availability'],'FEATURE_DISABLED')
        self.assertIsNone(self.sections()['STORAGE']['total_count']);self.assertTrue(Holding.objects.filter(pk=holding.pk).exists())

    def test_support_counts_include_active_cases_and_exclude_expired_terminal_cases(self):
        GradingCase.objects.create(owner=self.owner,submission=self.submission,client_reference=uuid.uuid4(),digest='active',kind='DELAYED',details='PRIVATE-CASE-DETAILS',context={})
        GradingCase.objects.create(owner=self.owner,submission=self.submission,client_reference=uuid.uuid4(),digest='closed',kind='MISSING',details='Old case.',context={},status='RESOLVED',closed_at=timezone.now()-timedelta(days=4000))
        section=self.sections()['SUPPORT'];self.assertEqual(section['total_count'],1)
        self.assertEqual(section['status_counts'],[dict(status='OPEN',count=1)]);self.assertIsNone(section['latest']['is_demo'])
        self.assertNotIn('PRIVATE-CASE-DETAILS',str(section))

    def test_listing_counts_cover_all_retained_cards_and_latest_uses_creation_time_not_uuid_order(self):
        result=self.report(); store=Store.objects.create(owner=self.owner,name='Cards',slug='progress-cards')
        def create(reference,key,**changes):
            values=dict(reference=reference,owner=self.owner,submission=self.submission,result=result,store=store,
                source_revision=1,card_key=key,card_snapshot={'name':'PRIVATE-CARD'},terms_snapshot={},client_reference=uuid.uuid4(),
                digest='listing',title='PRIVATE-LISTING-TITLE',price=10,currency='USD',condition='NEAR_MINT',language='ENGLISH')
            values.update(changes);return GradingListingRequest.objects.create(**values)
        older=create(uuid.UUID(int=2**128-1),'older',status='REJECTED',revision=2,closed_at=timezone.now(),private_expires_at=timezone.now()+timedelta(days=2))
        GradingListingRequest.objects.filter(pk=older.pk).update(created_at=timezone.now()-timedelta(days=1))
        newer=create(uuid.UUID(int=1),'newer')
        section=self.sections()['LISTING'];self.assertEqual(section['latest']['id'],newer.pk);self.assertEqual(section['total_count'],2)
        self.assertEqual(section['status_counts'],[dict(status='PENDING',count=1),dict(status='REJECTED',count=1)])
        self.assertNotIn('PRIVATE-LISTING-TITLE',str(section));self.assertNotIn('PRIVATE-CARD',str(section))
        self.client.force_login(self.owner)
        query='{myGradingSubmissionProgress(submissionId:"%s"){components{key latest{id}}}}'%self.submission.pk
        response=self.client.post('/graphql/',{'query':query},content_type='application/json').json()
        self.assertNotIn('errors',response)

    def test_entire_overview_is_select_only_without_native_activity_or_sensitive_blob_queries(self):
        self.domestic()
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected native request')):
            with CaptureQueriesContext(connection) as queries:
                self.overview()
        self.assertTrue(all(query['sql'].lstrip().upper().startswith('SELECT') for query in queries))
        text=' '.join(query['sql'] for query in queries)
        for field in ('"address_snapshot"','"payload"','"internal_note"','"evidence_reference"'):
            self.assertNotIn(field,text)

    def test_graphql_typed_overview_and_no_user_selector_or_private_detail_fields(self):
        self.client.force_login(self.owner)
        query='{myGradingSubmissionProgress(submissionId:"%s"){submissionId status revision observedAt components{key availability coverage totalCount latest{id status source isDemo revision version requestedAction} statusCounts{status count}}}}'%self.submission.pk
        result=self.client.post('/graphql/',{'query':query},content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertEqual(len(result['data']['myGradingSubmissionProgress']['components']),8)
        self.assertNotIn(self.other.email,str(result))
        invalid='{myGradingSubmissionProgress(submissionId:"%s",userId:"%s"){status}}'%(self.submission.pk,self.other.pk)
        self.assertIn('errors',self.client.post('/graphql/',{'query':invalid},content_type='application/json').json())
        invalid='{myGradingSubmissionProgress(submissionId:"%s"){components{latest{trackingNumber address}}}}'%self.submission.pk
        self.assertIn('errors',self.client.post('/graphql/',{'query':invalid},content_type='application/json').json())
