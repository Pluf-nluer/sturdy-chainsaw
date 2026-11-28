# SPDX-License-Identifier: AGPL-3.0-only
"""Public-context account reports and explicit owner-shared certificate allegations."""
import copy
import hashlib
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import TestCase,Client
from django.utils import timezone
from apps.accounts.models import User,RateBucket
from apps.core.errors import DomainError,ErrorCode
from apps.conversations.models import ProductComment
from apps.grading import test_manual_results as grading_fixture
from apps.grading.models import GradingResult,Submission
from . import services as s, tests as fixture
from .models import ViolationReport as Report,ReportDecision


class UserContextReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.ViolationReportTests.setUpTestData.__func__(cls)
    api=fixture.ViolationReportTests.api
    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))
        fixture.ViolationReportTests.setUp(self)
    def info(self,user=None):return SimpleNamespace(context=SimpleNamespace(user=user or self.buyer))
    def error(self,code,fn,*args,**kwargs):
        with self.assertRaises(DomainError) as caught:fn(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)
    def comment_report(self,**changes):
        values=dict(comment_id=self.comment.pk,reason='ABUSE',details='Please review the public interaction.',client_reference=uuid.uuid4());values.update(changes)
        return s.report_comment_author(self.info(),**values)

    def test_comment_author_report_resolves_subject_without_account_selector_or_body_copy(self):
        row,changed=self.comment_report()
        self.assertTrue(changed);self.assertEqual(row.target_kind,'USER');self.assertEqual(row.subject_id,self.seller.pk)
        self.assertEqual(row.target_reference,'COMMENT:'+str(self.comment.pk));self.assertIsNone(row.source_actor_id)
        self.assertEqual(row.source_context,dict(source_kind='COMMENT',source_reference=str(self.comment.pk)))
        self.assertNotIn(self.comment.body,str(row.source_context));self.assertNotIn(self.seller.email,str(row.source_context))

    def test_store_owner_context_never_uses_a_client_account_id(self):
        row,_=s.report_store_owner(self.info(),self.store.pk,'FRAUD','Conduct linked to the public storefront.',uuid.uuid4())
        self.assertEqual(row.subject_id,self.seller.pk);self.assertEqual(row.target_reference,'STORE:'+str(self.store.pk))
        for reference in (str(self.seller.pk),'USER:'+str(self.seller.pk),self.seller.email,'https://example.test/user'):
            self.error(ErrorCode.VALIDATION_INVALID,s.submit,self.info(),'USER',reference,'FRAUD','Please investigate.',uuid.uuid4())

    def test_hidden_comment_native_product_or_inactive_author_cannot_anchor_new_report(self):
        self.comment.status='HIDDEN';self.comment.save()
        self.error(ErrorCode.NOT_FOUND,self.comment_report);self.assertFalse(Report.objects.exists());self.assertEqual(RateBucket.objects.count(),0)
        self.comment.status='PUBLISHED';self.comment.save();self.remote.side_effect=None;self.remote.return_value={'product':None}
        self.error(ErrorCode.COMMENT_PRODUCT_UNAVAILABLE,self.comment_report)
        self.remote.side_effect=lambda query,values:{'product':{'id':values['id'],'name':'Card','slug':'card','variants':[],'media':[]}}
        self.seller.is_active=False;self.seller.save();self.error(ErrorCode.NOT_FOUND,self.comment_report)

    def test_reply_requires_public_root(self):
        reply=ProductComment.objects.create(product=self.product,author=self.other,parent=self.comment,client_reference=uuid.uuid4(),body='Reply',status='PUBLISHED')
        self.comment.status='HIDDEN';self.comment.save();self.error(ErrorCode.NOT_FOUND,self.comment_report,comment_id=reply.pk)

    def test_suspended_store_is_not_reportable_and_does_not_spend_budget(self):
        self.store.is_suspended=True;self.store.save()
        self.error(ErrorCode.NOT_FOUND,s.report_store_owner,self.info(),self.store.pk,'FRAUD','Public storefront concern.',uuid.uuid4())
        self.assertFalse(Report.objects.exists());self.assertFalse(RateBucket.objects.exists())

    def test_self_report_from_public_context_is_rejected(self):
        self.comment.author=self.buyer;self.comment.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.comment_report);self.assertFalse(Report.objects.exists())

    def test_retry_after_source_removal_keeps_original_subject_and_uses_no_provider(self):
        nonce=uuid.uuid4();first,_=self.comment_report(client_reference=nonce)
        self.comment.status='DELETED';self.comment.body='';self.comment.save();self.remote.side_effect=AssertionError('Fresh source read forbidden on retry')
        same,changed=self.comment_report(client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(first.pk,same.pk);self.assertEqual(same.subject_id,self.seller.pk)
        self.error(ErrorCode.CONFLICT,self.comment_report,client_reference=nonce,details='Different allegation.')
        self.assertEqual(RateBucket.objects.get().count,1)

    def test_subject_admin_cannot_read_or_review_own_user_report(self):
        row,_=self.comment_report();self.seller.role='ADMIN';self.seller.save();self.seller.user_permissions.add(self.permission)
        self.assertFalse(s.review_scope(s.reviewer(SimpleNamespace(user=self.seller))).filter(pk=row.pk).exists())
        self.error(ErrorCode.AUTH_FORBIDDEN,s.decide,SimpleNamespace(user=self.seller),row.pk,1,'CONFIRMED','VERIFIED')
        self.assertEqual(Report.objects.get().status,'OPEN')

    def test_rate_is_shared_with_original_resource_reports(self):
        settings.POLICY['moderation']=copy.deepcopy(settings.POLICY['moderation']);settings.POLICY['moderation']['reports_per_window']=1
        self.comment_report();self.error(ErrorCode.RATE_LIMITED,s.report_store_owner,self.info(),self.store.pk,'FRAUD','Another source.',uuid.uuid4())
        self.assertEqual(Report.objects.count(),1)

    def test_case_insert_failure_rolls_back_rate_budget(self):
        with patch.object(Report.objects,'create',side_effect=RuntimeError('database unavailable')):
            with self.assertRaises(RuntimeError):self.comment_report()
        self.assertFalse(RateBucket.objects.exists());self.assertFalse(Report.objects.exists())

    def test_details_reject_surrogate_characters_before_persistence(self):
        self.error(ErrorCode.VALIDATION_INVALID,self.comment_report,details='Invalid \ud800 text')
        self.assertFalse(Report.objects.exists())

    def test_graphql_mutations_and_owner_projection_do_not_expose_subject_ids(self):
        query='mutation($id:ID!,$n:UUID!){reportCommentAuthor(commentId:$id,clientReference:$n,reason:"ABUSE",details:"Please review the public conduct."){ok report{id targetKind targetReference sourceContext privateExpiresAt} errors{code}}}'
        result=self.api(query,dict(id=self.comment.pk,n=str(uuid.uuid4())))
        self.assertNotIn('errors',result);self.assertTrue(result['data']['reportCommentAuthor']['ok'])
        report=result['data']['reportCommentAuthor']['report'];self.assertEqual(report['targetKind'],'USER');self.assertIsNone(report['privateExpiresAt'])
        result=self.api('{myViolationReport(id:"%s"){subjectId sourceActorId}}'%report['id']);self.assertIn('errors',result)
        query='mutation($id:ID!,$n:UUID!){reportStoreOwner(storeId:$id,clientReference:$n,reason:"FRAUD",details:"Storefront conduct concern."){ok report{targetKind} errors{code}}}'
        self.assertTrue(self.api(query,dict(id=self.store.pk,n=str(uuid.uuid4())))['data']['reportStoreOwner']['ok'])


    def test_report_remains_available_after_private_author_block(self):
        from apps.conversations.models import CommentAuthorBlock
        CommentAuthorBlock.objects.create(owner=self.buyer,target=self.seller,source_comment=self.comment,
            source_comment_id_snapshot=self.comment.pk,client_reference=uuid.uuid4())
        row,_=self.comment_report()
        self.assertEqual(row.subject_id,self.seller.pk);self.assertEqual(CommentAuthorBlock.objects.count(),1)



class CertificateReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        grading_fixture.ManualResultTests.setUpTestData.__func__(cls)
        cls.reviewer_admin=User.objects.create_user('certificate_reviewer','reviewer@example.test',None,display_name='Certificate Reviewer',role='ADMIN')
        cls.basic_admin=User.objects.create_user('basic_report_reviewer','basic@example.test',None,display_name='Basic Reviewer',role='ADMIN')
        common=Permission.objects.get(content_type__app_label='moderation',codename='review_violation_reports')
        private=Permission.objects.get(content_type__app_label='moderation',codename='review_certificate_reports')
        cls.reviewer_admin.user_permissions.add(common,private);cls.basic_admin.user_permissions.add(common);cls.operator.user_permissions.add(common,private)
    req=grading_fixture.ManualResultTests.req
    raw=grading_fixture.ManualResultTests.raw
    confirm_intake=grading_fixture.ManualResultTests.confirm_intake
    proof=grading_fixture.ManualResultTests.proof
    dispatch_values=grading_fixture.ManualResultTests.dispatch_values
    dispatch=grading_fixture.ManualResultTests.dispatch
    error=grading_fixture.ManualResultTests.error
    input=grading_fixture.ManualResultTests.input
    record=grading_fixture.ManualResultTests.record
    def setUp(self):
        grading_fixture.ManualResultTests.setUp(self)
        settings.POLICY['moderation'].update(enabled=True,certificate_reports_enabled=True)
        self.result,_=self.record()
    def info(self,user=None):return SimpleNamespace(context=self.req(user or self.owner))
    def submit(self,**changes):
        values=dict(result_id=self.result['id'],card_reference='actual-1',reason='SUSPECTED_FAKE',details='Please investigate the certificate label.',client_reference=uuid.uuid4(),share_certificate_details=True)
        values.update(changes);return s.report_certificate(self.info(),**values)
    def budget_count(self):
        key=hashlib.sha256(f'violation-reports:{self.owner.pk}'.encode()).hexdigest()
        row=RateBucket.objects.filter(key=key).first();return row.count if row else 0
    def api(self,user,query,variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/',json.dumps(dict(query=query,variables=variables or {})),content_type='application/json').json()

    def test_owner_consent_copies_only_selected_certificate_context_and_fixed_expiry(self):
        before=GradingResult.objects.filter(pk=self.result['id']).values().get();row,changed=self.submit()
        self.assertTrue(changed);self.assertEqual(row.target_kind,'CERTIFICATE');self.assertIsNone(row.subject_id)
        self.assertEqual(row.source_actor_id,self.operator.pk);self.assertEqual(row.source_context['certificate_number'],'CERT-0001')
        self.assertFalse(row.source_context['certificate_verified']);self.assertTrue(row.source_context['sharing_consent']);self.assertIsNotNone(row.private_expires_at)
        self.assertNotIn('Private receiving',str(row.source_context));self.assertNotIn(self.other.email,str(row.source_context))
        self.assertEqual(before,GradingResult.objects.filter(pk=self.result['id']).values().get())

    def test_missing_or_false_consent_and_generic_route_cannot_share_certificate(self):
        for consent in (False,None,1,'true'):
            self.error(ErrorCode.REPORT_CONSENT_REQUIRED,self.submit,share_certificate_details=consent)
        reference='RESULT:'+str(self.result['id'])+':actual-1'
        self.error(ErrorCode.REPORT_CONSENT_REQUIRED,s.submit,self.info(),'CERTIFICATE',reference,'SUSPECTED_FAKE','Review request.',uuid.uuid4())
        self.assertFalse(Report.objects.exists());self.assertEqual(self.budget_count(),0)

    def test_foreign_missing_and_demo_result_are_indistinguishable_not_found(self):
        self.error(ErrorCode.NOT_FOUND,s.report_certificate,self.info(self.other),self.result['id'],'actual-1','SUSPECTED_FAKE','Please review.',uuid.uuid4(),True)
        self.error(ErrorCode.NOT_FOUND,self.submit,result_id=999999)
        GradingResult.objects.filter(pk=self.result['id']).update(mode='DEMO',records_checked=False,evidence_reference=None)
        self.error(ErrorCode.NOT_FOUND,self.submit)
        self.assertFalse(Report.objects.exists())

    def test_ungraded_or_unknown_card_has_no_reportable_certificate(self):
        self.error(ErrorCode.NOT_FOUND,self.submit,card_reference='foreign-card')
        result=GradingResult.objects.get(pk=self.result['id']);result.payload['cards'][0].update(outcome='UNGRADED',grade='',certificate_number='');result.save()
        self.error(ErrorCode.NOT_FOUND,self.submit);self.assertEqual(self.budget_count(),0)

    def test_private_certificate_gate_and_grading_access_gate_are_required_for_new_intake(self):
        settings.POLICY['moderation']['certificate_reports_enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.submit)
        settings.POLICY['moderation']['certificate_reports_enabled']=True;settings.POLICY['grading_results']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.submit);self.assertEqual(self.budget_count(),0)

    def test_retry_keeps_snapshot_after_source_changes_and_intake_is_disabled(self):
        nonce=uuid.uuid4();first,_=self.submit(client_reference=nonce)
        source=GradingResult.objects.get(pk=self.result['id']);source.payload['cards'][0]['certificate_number']='CHANGED-REFERENCE';source.save()
        settings.POLICY['moderation'].update(enabled=False,certificate_reports_enabled=False);settings.POLICY['grading_results']['enabled']=False
        same,changed=self.submit(client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(first.pk,same.pk);self.assertEqual(same.source_context['certificate_number'],'CERT-0001')
        self.error(ErrorCode.CONFLICT,self.submit,client_reference=nonce,details='Changed allegation.')
        self.error(ErrorCode.REPORT_CONSENT_REQUIRED,self.submit,client_reference=nonce,share_certificate_details=False)
        self.assertEqual(self.budget_count(),1)

    def test_certificate_permission_filters_queue_detail_and_history(self):
        row,_=self.submit()
        query='{adminViolationReports{reports{id targetKind sourceContext}}}'
        self.assertEqual(self.api(self.basic_admin,query)['data']['adminViolationReports']['reports'],[])
        result=self.api(self.basic_admin,'{adminViolationReports(targetKind:"CERTIFICATE"){reports{id}}}')
        self.assertEqual(result['errors'][0]['extensions']['code'],'AUTH_FORBIDDEN')
        result=self.api(self.basic_admin,'{adminViolationReport(id:"%s"){sourceContext}}'%row.pk)
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        result=self.api(self.basic_admin,'{violationReportHistory(reportId:"%s"){events{id}}}'%row.pk)
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        self.error(ErrorCode.AUTH_FORBIDDEN,s.decide,self.req(self.basic_admin),row.pk,1,'CONFIRMED','VERIFIED')

    def test_recording_operator_is_a_conflict_participant_not_an_accused_subject(self):
        row,_=self.submit();self.assertIsNone(row.subject_id)
        self.assertFalse(s.review_scope(s.reviewer(self.req(self.operator))).filter(pk=row.pk).exists())
        self.error(ErrorCode.AUTH_FORBIDDEN,s.decide,self.req(),row.pk,1,'CONFIRMED','VERIFIED')
        self.assertEqual(Report.objects.get().status,'OPEN')

    def test_independent_reviewer_can_decide_without_source_or_account_mutation(self):
        row,_=self.submit();before=GradingResult.objects.filter(pk=self.result['id']).values().get();status=Submission.objects.get(pk=self.id).status
        reviewed,changed=s.decide(self.req(self.reviewer_admin),row.pk,1,'CONFIRMED','VERIFIED')
        self.assertTrue(changed);self.assertEqual(reviewed.status,'CONFIRMED');self.assertEqual(ReportDecision.objects.count(),1)
        self.assertEqual(before,GradingResult.objects.filter(pk=self.result['id']).values().get());self.assertEqual(Submission.objects.get(pk=self.id).status,status)
        self.assertTrue(User.objects.get(pk=self.operator.pk).is_active)

    def test_fixed_consent_expiry_cannot_be_extended_by_later_policy_change(self):
        row,_=self.submit();settings.POLICY['moderation']['retention_days']=3650
        with patch('apps.moderation.services.timezone.now',return_value=row.private_expires_at):
            self.assertFalse(s.retained().filter(pk=row.pk).exists());self.error(ErrorCode.REPORT_EXPIRED,self.submit,client_reference=row.client_reference)
            self.assertEqual(s.prune(),1)
        self.assertFalse(Report.objects.exists());self.assertTrue(GradingResult.objects.filter(pk=self.result['id']).exists())

    def test_review_audit_failure_rolls_back_case(self):
        row,_=self.submit()
        with patch.object(ReportDecision.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):s.decide(self.req(self.reviewer_admin),row.pk,1,'CONFIRMED','VERIFIED')
        self.assertEqual(Report.objects.get().revision,1);self.assertFalse(ReportDecision.objects.exists())

    def test_case_failure_rolls_back_private_context_and_rate(self):
        with patch.object(Report.objects,'create',side_effect=RuntimeError('case unavailable')):
            with self.assertRaises(RuntimeError):self.submit()
        self.assertFalse(Report.objects.exists());self.assertEqual(self.budget_count(),0)

    def test_read_only_queue_does_not_refetch_source(self):
        row,_=self.submit()
        with patch.object(GradingResult.objects,'filter',side_effect=AssertionError('No source refresh on history')):
            self.assertTrue(s.review_scope(s.reviewer(self.req(self.reviewer_admin))).filter(pk=row.pk).exists())
            result=self.api(self.owner,'{myViolationReport(id:"%s"){sourceContext privateExpiresAt}}'%row.pk)
        self.assertNotIn('errors',result)

    def test_graphql_certificate_consent_owner_privacy_and_csrf(self):
        query='mutation($r:ID!,$n:UUID!){reportMyGradingCertificate(resultId:$r,cardReference:"actual-1",reason:"SUSPECTED_FAKE",details:"The certificate label requires review.",shareCertificateDetails:true,clientReference:$n){ok report{id targetKind sourceContext privateExpiresAt} errors{code}}}'
        variables=dict(r=self.result['id'],n=str(uuid.uuid4()))
        result=self.api(self.owner,query,variables);self.assertNotIn('errors',result);self.assertTrue(result['data']['reportMyGradingCertificate']['ok'])
        row=result['data']['reportMyGradingCertificate']['report'];self.assertIsNotNone(row['privateExpiresAt'])
        result=self.api(self.owner,'{myViolationReport(id:"%s"){sourceActorId subjectId reporterId}}'%row['id']);self.assertIn('errors',result)
        result=self.api(self.reviewer_admin,'{adminViolationReport(id:"%s"){sourceActorId subjectId sourceContext}}'%row['id'])
        self.assertEqual(result['data']['adminViolationReport']['sourceActorId'],str(self.operator.pk));self.assertIsNone(result['data']['adminViolationReport']['subjectId'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',json.dumps(dict(query=query,variables=variables)),content_type='application/json').status_code,403)

    def test_only_the_selected_certificate_is_shared(self):
        result=GradingResult.objects.get(pk=self.result['id'])
        result.payload['cards'].append({**result.payload['cards'][0],'reference':'actual-2','certificate_number':'NOT-SHARED-CERTIFICATE'})
        result.save();row,_=self.submit()
        self.assertNotIn('NOT-SHARED-CERTIFICATE',str(row.source_context));self.assertEqual(row.source_context['card_reference'],'actual-1')

    def test_physical_reference_with_colons_is_kept_intact(self):
        result=GradingResult.objects.get(pk=self.result['id']);result.payload['cards'][0]['reference']='actual:one';result.save()
        row,_=self.submit(card_reference='actual:one')
        self.assertEqual(row.source_context['card_reference'],'actual:one');self.assertTrue(row.target_reference.endswith(':actual:one'))

    def test_database_requires_a_fixed_certificate_deadline(self):
        from django.db import IntegrityError
        row,_=self.submit()
        with self.assertRaises(IntegrityError),transaction.atomic():Report.objects.filter(pk=row.pk).update(private_expires_at=None)

    def test_public_certificate_creation_flag_includes_source_feature_gate(self):
        from apps.core.schema import schema
        query='{publicConfig{reporting{certificateReportsEnabled}}}'
        self.assertTrue(schema.execute(query).data['publicConfig']['reporting']['certificateReportsEnabled'])
        settings.POLICY['grading_results']['enabled']=False
        self.assertFalse(schema.execute(query).data['publicConfig']['reporting']['certificateReportsEnabled'])
