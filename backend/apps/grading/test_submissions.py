# SPDX-License-Identifier: AGPL-3.0-only
"""Private registration snapshots, explicit acceptance, retry, review and cancellation."""
import copy
import os
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import submissions as s
from .models import Submission, SubmissionEvent, ServicePackage


class SubmissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner=User.objects.create_user('grading_owner','owner@example.test',None,display_name='Owner')
        cls.other=User.objects.create_user('grading_other','other@example.test',None,display_name='Other')
        cls.admin=User.objects.create_user('grading_reviewer','reviewer@example.test',None,display_name='Reviewer',role='ADMIN')
        cls.admin.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_submissions'))
        cls.guide_admin=User.objects.create_user('grading_guideadmin','guide@example.test',None,display_name='Guide Admin',role='ADMIN',is_staff=True)
        cls.guide_admin.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='manage_service_packages'))
        now=timezone.now()
        cls.package=ServicePackage.objects.create(code='intake-standard',organization='Example Grader',name='Standard',currency='USD',
            fee_per_card='12.30',handling_fee='1.10',minimum_cards=1,maximum_declared_value='100',business_days_min=10,business_days_max=20,
            timeline_note='Receipt, grading and preparation for return.',included_fees='Grading and handling.',excluded_fees='Freight and taxes.',
            source_note='Fictional test service.',valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=10),published=True)

    def setUp(self):
        policy=copy.deepcopy(settings.POLICY)
        policy['grading_submissions'].update(enabled=True,intake_instructions='Wait for approval, then send to the configured receiving location.',
            responsibility_notice='Sender pays outbound shipping; storage and returns require separate agreement.')
        self.enterContext(self.settings(POLICY=policy))

    def req(self,user=None):return SimpleNamespace(user=user or self.owner)

    def cards(self):
        return [dict(reference='card-1',name='English card',set_name='',number='',language='English',notes='',declared_value='80.00')]

    def values(self,**changes):
        v=dict(client_reference=uuid.uuid4(),package_code=self.package.code,expected_package_revision=1,cards=self.cards(),terms_version='intake-v1',accepted_terms=True)
        v.update(changes);return v

    def submit(self,**changes):return s.submit(self.req(),**self.values(**changes))[0]

    def error(self,code,operation,*args,**values):
        with self.assertRaises(DomainError) as caught:operation(*args,**values)
        self.assertEqual(caught.exception.code,code)
        return caught.exception

    def policy(self,**changes):
        policy=copy.deepcopy(settings.POLICY);policy['grading_submissions'].update(changes)
        return self.settings(POLICY=policy)

    def review(self,row,status='READY_TO_SEND',reason='INTAKE_APPROVED',message='Approved for shipment. This is not physical receipt.',revision=None):
        return s.review(self.req(self.admin),row['id'],revision or row['revision'],status,reason,message)

    def test_creation_records_explicit_snapshots_and_initial_history(self):
        row=self.submit()
        self.assertEqual(row['status'],'SUBMITTED');self.assertEqual(row['revision'],1)
        self.assertEqual(row['fee_total']['amount'],Decimal('13.40'));self.assertTrue(row['can_cancel'])
        self.assertEqual(row['package_snapshot']['revision'],1)
        self.assertEqual(row['cards'][0]['declared_value'],'80.00')
        self.assertEqual(row['policy_snapshot']['terms_version'],'intake-v1')
        self.assertIn('accepted_at',row['policy_snapshot'])
        self.assertNotIn('owner_id',row)
        self.assertEqual(SubmissionEvent.objects.get().reason,'USER_SUBMITTED')

    def test_exact_retry_and_canonical_decimal_dont_duplicate_or_spend_quota(self):
        v=self.values();first,_=s.submit(self.req(),**v)
        v['cards'][0]['declared_value']='80'
        second,changed=s.submit(self.req(),**v)
        self.assertEqual(first,second);self.assertFalse(changed)
        self.assertEqual(Submission.objects.count(),1);self.assertEqual(SubmissionEvent.objects.count(),1)
        self.assertEqual(RateBucket.objects.get().count,1)

    def test_retry_returns_cancelled_state_after_package_and_policy_change(self):
        v=self.values();row,_=s.submit(self.req(),**v)
        s.cancel(self.req(),row['id'],1)
        ServicePackage.objects.filter(pk=self.package.pk).update(published=False,currency='VND',revision=2)
        with self.policy(terms_version='intake-v2'):
            result,changed=s.submit(self.req(),**v)
        self.assertEqual(result['status'],'CANCELLED');self.assertFalse(changed)
        self.assertEqual(result['currency'] if 'currency' in result else result['fee_total']['currency'],'USD')
        self.assertEqual(Submission.objects.count(),1)

    def test_changed_reference_payload_conflicts(self):
        v=self.values();s.submit(self.req(),**v)
        v['cards'][0]['notes']='Different declared condition'
        self.error(ErrorCode.CONFLICT,s.submit,self.req(),**v)
        self.assertEqual(RateBucket.objects.get().count,1)

    def test_private_owner_scope_on_detail_list_history_and_cancel(self):
        row=self.submit()
        for operation in (s.detail,s.history):self.error(ErrorCode.NOT_FOUND,operation,self.req(self.other),row['id'])
        self.error(ErrorCode.NOT_FOUND,s.cancel,self.req(self.other),row['id'],1)
        self.assertEqual(s.listing(self.req(self.other))['items'],[])
        self.assertEqual(s.detail(self.req(),row['id'])['id'],row['id'])
        self.assertEqual(s.history(self.req(),row['id'])['items'][0]['status'],'SUBMITTED')

    def test_review_permission_is_separate_from_guide_management(self):
        row=self.submit()
        for user in (self.other,self.guide_admin):
            self.error(ErrorCode.AUTH_FORBIDDEN,s.listing,self.req(user),review=True)
            self.error(ErrorCode.AUTH_FORBIDDEN,s.review,self.req(user),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Approved')
        self.other.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_submissions'))
        self.error(ErrorCode.AUTH_FORBIDDEN,s.listing,self.req(self.other),review=True)
        self.assertEqual(s.detail(self.req(self.admin),row['id'],review=True)['owner_id'],self.owner.pk)

    def test_anonymous_disabled_and_stale_inactive_sessions(self):
        self.error(ErrorCode.AUTH_REQUIRED,s.listing,self.req(AnonymousUser()))
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,s.submit,self.req(),**self.values())
        User.objects.filter(pk=self.owner.pk).update(is_active=True)
        with self.policy(enabled=False):
            self.error(ErrorCode.FEATURE_DISABLED,s.submit,self.req(),**self.values())
            self.error(ErrorCode.FEATURE_DISABLED,s.listing,self.req())

    def test_terms_current_version_and_positive_acceptance_required(self):
        for changes,field in (({'accepted_terms':False},'acceptedTerms'),({'terms_version':'old'},'termsVersion')):
            err=self.error(ErrorCode.GRADING_TERMS_REQUIRED,s.submit,self.req(),**self.values(**changes))
            self.assertEqual(err.field,field)
        self.assertEqual(Submission.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)

    def test_package_visibility_revision_and_eligibility(self):
        self.error(ErrorCode.GRADING_PACKAGE_CHANGED,s.submit,self.req(),**self.values(expected_package_revision=2))
        self.error(ErrorCode.NOT_FOUND,s.submit,self.req(),**self.values(package_code='unknown'))
        for changes in (dict(published=False),dict(valid_until=timezone.now()),dict(valid_from=timezone.now()+timedelta(days=1))):
            with self.subTest(changes=changes):
                baseline=ServicePackage.objects.values().get(pk=self.package.pk)
                ServicePackage.objects.filter(pk=self.package.pk).update(**changes)
                self.error(ErrorCode.NOT_FOUND,s.submit,self.req(),**self.values())
                ServicePackage.objects.filter(pk=self.package.pk).update(**{k:baseline[k] for k in changes})
        ServicePackage.objects.filter(pk=self.package.pk).update(minimum_cards=2)
        self.error(ErrorCode.GRADING_PACKAGE_INELIGIBLE,s.submit,self.req(),**self.values())
        ServicePackage.objects.filter(pk=self.package.pk).update(minimum_cards=1)
        cards=self.cards();cards[0]['declared_value']='101'
        self.error(ErrorCode.GRADING_PACKAGE_INELIGIBLE,s.submit,self.req(),**self.values(cards=cards))

    def test_snapshots_survive_price_and_policy_updates(self):
        row=self.submit()
        ServicePackage.objects.filter(pk=self.package.pk).update(fee_per_card=99,revision=2,published=False)
        with self.policy(intake_instructions='New receiving location',responsibility_notice='New responsibilities'):
            result=s.detail(self.req(),row['id'])
            self.assertEqual(result['policy_snapshot'],row['policy_snapshot'])
            self.assertEqual(result['package_snapshot'],row['package_snapshot'])
            self.assertEqual(result['fee_total']['amount'],Decimal('13.40'))
            self.error(ErrorCode.GRADING_PACKAGE_CHANGED,self.review,result)
        ServicePackage.objects.filter(pk=self.package.pk).update(fee_per_card='12.30',revision=1,published=True)
        with self.policy(intake_instructions='New receiving location'):
            self.error(ErrorCode.GRADING_INTAKE_POLICY_CHANGED,self.review,result)
        reviewed,_=self.review(result)
        self.assertEqual(reviewed['status'],'READY_TO_SEND')
        self.assertEqual(reviewed['package_snapshot'],row['package_snapshot'])

    def test_cancel_before_review_or_while_under_review(self):
        for reviewed in (False,True):
            row=self.submit()
            if reviewed:row,_=self.review(row,'IN_REVIEW','REVIEW_STARTED','')
            cancelled,changed=s.cancel(self.req(),row['id'],row['revision'])
            self.assertTrue(changed);self.assertFalse(cancelled['can_cancel'])
            self.assertFalse(s.cancel(self.req(),row['id'],cancelled['revision'])[1])
            self.error(ErrorCode.CONFLICT,s.cancel,self.req(),row['id'],row['revision'])
            self.error(ErrorCode.GRADING_SUBMISSION_STATE,s.review,self.req(self.admin),row['id'],cancelled['revision'],'IN_REVIEW','REVIEW_STARTED')

    def test_cutoff_prevents_cancel_or_further_review_after_authorization(self):
        row=self.submit();approved,_=self.review(row)
        self.assertFalse(approved['can_cancel'])
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,s.cancel,self.req(),row['id'],approved['revision'])
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,s.review,self.req(self.admin),row['id'],approved['revision'],'REJECTED','OTHER','Changed my mind')
        self.error(ErrorCode.CONFLICT,s.review,self.req(self.admin),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Approved')
        self.assertEqual(SubmissionEvent.objects.count(),2)

    def test_rejection_and_review_message_validation(self):
        row=self.submit()
        for status,reason,message in (('REJECTED','INVALID_DETAILS',''),('READY_TO_SEND','OTHER','Approved'),('RECEIVED','INTAKE_APPROVED','Received'),('IN_REVIEW','REVIEW_STARTED','\x00')):
            self.error(ErrorCode.VALIDATION_INVALID,s.review,self.req(self.admin),row['id'],1,status,reason,message)
        rejected,_=self.review(row,'REJECTED','INVALID_DETAILS','Please verify the card identification before creating a corrected request.')
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,s.cancel,self.req(),row['id'],rejected['revision'])
        events=s.history(self.req(),row['id'])['items']
        self.assertEqual(events[0]['message'],'Please verify the card identification before creating a corrected request.')
        self.assertNotIn('actor_id',events[0])

    def test_self_review_forbidden(self):
        row,_=s.submit(self.req(self.admin),**self.values())
        self.error(ErrorCode.AUTH_FORBIDDEN,s.review,self.req(self.admin),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Approved')

    def test_card_input_bounds_and_missing_required_fields(self):
        bad=[[],self.cards()*2,[dict(self.cards()[0],name='')],[dict(self.cards()[0],notes='\ud800')],
            [dict(self.cards()[0],reference='x'*65)],[dict(self.cards()[0],declared_value='NaN')],
            [dict(self.cards()[0],declared_value='-1')],[dict(self.cards()[0],declared_value='0.001')]]
        missing=self.cards()[0];missing.pop('name');bad.append([missing])
        for cards in bad:self.error(ErrorCode.VALIDATION_INVALID,s.submit,self.req(),**self.values(cards=cards))
        with self.policy(max_cards=1):
            cards=self.cards()+[dict(self.cards()[0],reference='second')]
            self.error(ErrorCode.VALIDATION_INVALID,s.submit,self.req(),**self.values(cards=cards))
        self.error(ErrorCode.VALIDATION_INVALID,s.submit,self.req(),**self.values(client_reference='bad'))
        self.error(ErrorCode.VALIDATION_INVALID,s.submit,self.req(),**self.values(expected_package_revision=0))
        self.assertEqual(Submission.objects.count(),0)

    def test_open_limit_and_rate_window(self):
        with self.policy(max_open_submissions=1,submissions_per_window=1):
            v=self.values();row,_=s.submit(self.req(),**v)
            self.assertFalse(s.submit(self.req(),**v)[1])
            self.error(ErrorCode.GRADING_SUBMISSION_LIMIT,s.submit,self.req(),**self.values())
            s.cancel(self.req(),row['id'],1)
            self.error(ErrorCode.RATE_LIMITED,s.submit,self.req(),**self.values())
            RateBucket.objects.update(resets_at=timezone.now())
            self.submit()
        self.assertEqual(Submission.objects.count(),2)

    def test_rollback_when_initial_or_decision_audit_fails(self):
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):self.submit()
        self.assertEqual(Submission.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)
        row=self.submit()
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):self.review(row)
            with self.assertRaises(RuntimeError):s.cancel(self.req(),row['id'],1)
        saved=Submission.objects.get();self.assertEqual(saved.status,'SUBMITTED');self.assertEqual(saved.revision,1)
        self.assertEqual(SubmissionEvent.objects.count(),1)

    def test_pagination_filters_and_constraints(self):
        rows=[self.submit() for _ in range(3)]
        page=s.listing(self.req(),first=2);self.assertTrue(page['has_next_page'])
        self.assertEqual(s.listing(self.req(),before_id=page['end_id'])['items'][0]['id'],rows[0]['id'])
        self.error(ErrorCode.VALIDATION_INVALID,s.listing,self.req(),first=21)
        self.error(ErrorCode.VALIDATION_INVALID,s.listing,self.req(),status='RECEIVED')
        self.error(ErrorCode.VALIDATION_INVALID,s.detail,self.req(),'9'*20)
        saved=Submission.objects.first()
        with self.assertRaises(IntegrityError),transaction.atomic():Submission.objects.filter(pk=saved.pk).update(status='RECEIVED')
        with self.assertRaises(IntegrityError),transaction.atomic():SubmissionEvent.objects.create(submission=saved,actor=self.owner,status='SUBMITTED',reason='OTHER',revision=1)
        with self.assertRaises(IntegrityError),transaction.atomic():Submission.objects.filter(pk=rows[1]['id']).update(client_reference=saved.client_reference)

    def test_no_activity_or_saleor_access_and_guide_independent_history(self):
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected Saleor access')):
            row=self.submit();self.review(row);s.history(self.req(),row['id']);s.listing(self.req())
        policy=copy.deepcopy(settings.POLICY);policy['grading_guide']['enabled']=False
        with self.settings(POLICY=policy):
            self.assertEqual(s.detail(self.req(),row['id'])['status'],'READY_TO_SEND')
            self.error(ErrorCode.FEATURE_DISABLED,s.submit,self.req(),**self.values())
        # No activity alias is allowed by this TestCase: hidden collection would fail.

    def test_policy_guards(self):
        for key,value in (('ENABLED','true'),('TERMS_VERSION','bad version'),('MAX_CARDS','101'),('MAX_OPEN_SUBMISSIONS','101'),('SUBMISSIONS_PER_WINDOW','101'),('WINDOW_SECONDS','86401'),('PAGE_SIZE','101'),('MESSAGE_MAX_LENGTH','2001'),('INTAKE_INSTRUCTIONS','x'*3001)):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_GRADING_SUBMISSIONS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
        with patch.dict(os.environ,{'POLICY_GRADING_SUBMISSIONS_ENABLED':'true','POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS':'Real receiving instructions.','POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE':'Real custody and shipping terms.'}):
            self.assertTrue(load_policy()['grading_submissions']['enabled'])

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_owner_and_admin_workflow(self):
        self.client.force_login(self.owner)
        query='mutation($ref:UUID!,$cards:[SubmissionCardInput!]!){submitMyGradingSubmission(clientReference:$ref,packageCode:"intake-standard",expectedPackageRevision:1,cards:$cards,termsVersion:"intake-v1",acceptedTerms:true){ok changed submission{id status revision cards{reference name declaredValue} policySnapshot feeTotal{amount currency}} errors{code field}}}'
        v={'ref':str(uuid.uuid4()),'cards':[dict(reference='card-a',name='Example card',declaredValue='80')]}
        response=self.api(query,v);self.assertNotIn('errors',response)
        payload=response['data']['submitMyGradingSubmission'];self.assertTrue(payload['ok'],payload)
        row=payload['submission'];self.assertEqual(row['feeTotal']['amount'],'13.40')
        self.assertFalse(self.api(query,v)['data']['submitMyGradingSubmission']['changed'])
        self.client.force_login(self.other)
        result=self.api('query($id:ID!){myGradingSubmission(id:$id){id cards{name}}}',{'id':row['id']})
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        self.client.force_login(self.admin)
        result=self.api('mutation($id:ID!){reviewGradingSubmission(id:$id,expectedRevision:1,status:"IN_REVIEW",reason:"REVIEW_STARTED"){ok submission{ownerId status revision} errors{code}}}',{'id':row['id']})
        self.assertEqual(result['data']['reviewGradingSubmission']['submission']['status'],'IN_REVIEW')
        self.client.force_login(self.owner)
        result=self.api('mutation($id:ID!){cancelMyGradingSubmission(id:$id,expectedRevision:2){ok submission{status revision} errors{code}}}',{'id':row['id']})
        self.assertEqual(result['data']['cancelMyGradingSubmission']['submission']['status'],'CANCELLED')
        result=self.api('{myGradingSubmissions{items{id status cardCount}} publicConfig{gradingSubmissions{enabled termsVersion}}}')
        self.assertEqual(result['data']['myGradingSubmissions']['items'][0]['status'],'CANCELLED')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',{'query':query,'variables':v},content_type='application/json').status_code,403)
