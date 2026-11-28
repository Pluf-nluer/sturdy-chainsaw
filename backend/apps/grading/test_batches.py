# SPDX-License-Identifier: AGPL-3.0-only
"""Outbound allocation, immutable manifests, proof privacy and manual shipment transitions."""
import base64
import copy
import io
import os
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import submissions as intake, receipts, receipt_images, batches as b, batch_proofs
from .models import ServicePackage, Submission, SubmissionEvent, GradingBatch, BatchMember, BatchEvent, BatchProof, BatchProofContent


class BatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(name,role='CUSTOMER'):
            return User.objects.create_user(name,name+'@example.test',None,display_name='Test User',role=role)
        cls.owner=user('batch_owner');cls.other=user('batch_other');cls.foreign=user('batch_foreign')
        cls.operator=user('batch_operator','ADMIN');cls.warehouse=user('batch_warehouse','ADMIN')
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='manage_grading_batches'))
        cls.warehouse.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename__in=['review_grading_submissions','receive_grading_cards']))
        now=timezone.now()
        cls.package=ServicePackage.objects.create(code='batch-standard',organization='Example Grader',name='Standard',currency='USD',
            fee_per_card=10,handling_fee=1,business_days_min=10,business_days_max=20,timeline_note='Receipt and grading.',
            included_fees='Grading.',excluded_fees='Freight.',source_note='Fictional test fees.',
            valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=10),published=True)

    def setUp(self):
        p=copy.deepcopy(settings.POLICY)
        p['grading_submissions'].update(enabled=True,intake_instructions='Actual receiving location.',responsibility_notice='Shipping and custody terms.')
        p['grading_receipts']['enabled']=True;p['grading_batches']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.first=self.confirm(self.owner);self.second=self.confirm(self.other)

    def req(self,user=None):return SimpleNamespace(user=user or self.operator)

    def raw(self,color='white'):
        out=io.BytesIO();Image.new('RGB',(32,48),color).save(out,format='PNG')
        return base64.b64encode(out.getvalue()).decode()

    def confirm(self,owner):
        card=dict(reference='declared-1',name=owner.username+' card',set_name='',number='',language='English',notes='',declared_value='80')
        row,_=intake.submit(self.req(owner),uuid.uuid4(),self.package.code,ServicePackage.objects.get(pk=self.package.pk).revision,[card],'intake-v1',True)
        row,_=intake.review(self.req(self.warehouse),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Approved for shipment.')
        date=timezone.now()
        def image(kind,reference=''):
            return receipt_images.upload(self.req(self.warehouse),row['id'],uuid.uuid4(),2,kind,self.raw(),reference)[0]['id']
        v=dict(handover_method='DIRECT',received_at=date,package_condition='INTACT',label_note='',packing_list_present=False,document_notes='',
            package_image_id=image('PACKAGE'),label_image_id=None,packing_list_image_id=None,resolved_issues=[],resolution_note='',
            cards=[dict(reference='actual-1',declared_reference='declared-1',name=card['name'],set_name='',number='',language='English',notes='',
                condition='AS_DECLARED',identity_matches=True,front_image_id=image('FRONT','actual-1'),back_image_id=image('BACK','actual-1'))])
        receipt,_=receipts.record(self.req(self.warehouse),row['id'],uuid.uuid4(),2,v)
        receipts.decide(self.req(owner),row['id'],receipt['id'],3,'CONFIRM')
        return intake.detail(self.req(owner),row['id'])

    def create(self,code='example-batch',ids=None):
        return b.create(self.req(),code,ids or [self.first['id'],self.second['id']])[0]

    def proof(self,batch,visible=False,ref=None,revision=None):
        return batch_proofs.upload(self.req(),batch['id'],ref or uuid.uuid4(),revision or batch['revision'],self.raw(),visible)[0]

    def dispatch_values(self,batch,visible=False,ref=None):
        date=timezone.now();proof=self.proof(batch,visible)
        return dict(id=batch['id'],client_reference=ref or uuid.uuid4(),expected_revision=batch['revision'],carrier='Example Carrier',tracking_number='TRACK-EXAMPLE',
            destination='Private grading receiving address',handover_note='Private internal handover details',proof_id=proof['id'],dispatched_at=date,
            service_confirmed=True,public_message='The parcel was handed over to the carrier.')

    def dispatch(self,batch,visible=False):
        return b.dispatch(self.req(),**self.dispatch_values(batch,visible))[0]

    def error(self,code,fn,*args,**kwargs):
        with self.assertRaises(DomainError) as caught:fn(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)

    def policy(self,**changes):
        p=copy.deepcopy(settings.POLICY);p['grading_batches'].update(changes)
        return self.settings(POLICY=p)

    def test_manifest_allocation_and_code_retry_preserve_original_snapshot(self):
        batch=self.create()
        self.assertEqual(batch['card_count'],2);self.assertEqual(len(batch['members']),2)
        self.assertEqual(batch['status'],'DRAFT')
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'BATCHED')
        self.assertEqual(SubmissionEvent.objects.filter(batch_id=batch['id']).count(),2)
        self.assertFalse(b.create(self.req(),batch['code'],[self.second['id'],self.first['id']])[1])
        self.assertEqual(BatchEvent.objects.count(),1)
        self.error(ErrorCode.CONFLICT,b.create,self.req(),batch['code'],[self.first['id']])
        ServicePackage.objects.filter(pk=self.package.pk).update(name='New name',revision=2,published=False)
        self.assertEqual(b.detail(self.req(),batch['id'],staff=True)['service_name'],'Standard')

    def test_duplicate_allocation_and_bad_ids_fail_without_partial_writes(self):
        self.create()
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,b.create,self.req(),'another',[self.first['id']])
        self.error(ErrorCode.VALIDATION_INVALID,b.create,self.req(),'duplicates',[self.first['id'],str(self.first['id'])])
        self.error(ErrorCode.NOT_FOUND,b.create,self.req(),'unknown',[999999])
        self.error(ErrorCode.VALIDATION_INVALID,b.create,self.req(),'invalid',['9'*20])
        self.assertEqual(GradingBatch.objects.count(),1);self.assertEqual(BatchMember.objects.count(),2)

    def test_unconfirmed_or_disputed_submission_cannot_be_allocated(self):
        Submission.objects.filter(pk=self.first['id']).update(status='RECEIPT_DISPUTED')
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)
        self.assertEqual(GradingBatch.objects.count(),0)
        Submission.objects.filter(pk=self.first['id']).update(status='RECEIPT_CONFIRMED')
        SubmissionEvent.objects.filter(submission_id=self.first['id'],reason='OWNER_CONFIRMED').delete()
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)

    def test_package_revision_currency_and_owner_activity_compatibility(self):
        second=Submission.objects.get(pk=self.second['id']);snapshot=dict(second.package_snapshot);snapshot['revision']=2
        Submission.objects.filter(pk=second.pk).update(package_snapshot=snapshot)
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)
        snapshot['revision']=1;Submission.objects.filter(pk=second.pk).update(package_snapshot=snapshot,currency='VND')
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)
        Submission.objects.filter(pk=second.pk).update(currency='USD');User.objects.filter(pk=self.other.pk).update(is_active=False)
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)

    def test_card_thresholds_and_submission_limits(self):
        with self.policy(minimum_cards=3):self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)
        with self.policy(max_cards=1):self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,self.create)
        with self.policy(max_submissions=1):self.error(ErrorCode.VALIDATION_INVALID,self.create)
        self.assertEqual(BatchMember.objects.count(),0)

    def test_permissions_are_separate_and_self_processing_is_forbidden(self):
        for user in (self.owner,self.other,self.warehouse):
            self.error(ErrorCode.AUTH_FORBIDDEN,b.create,self.req(user),'invalid',[self.first['id']])
        self.error(ErrorCode.AUTH_REQUIRED,b.listing,self.req(AnonymousUser()))
        own=self.confirm(self.operator)
        self.error(ErrorCode.AUTH_FORBIDDEN,b.create,self.req(),'self',[own['id']])
        self.assertNotIn(own['id'],[c['id'] for c in b.candidates(self.req())['items']])

    def test_owner_projection_and_private_lookup_cannot_reveal_other_members(self):
        batch=self.create();private=b.detail(self.req(self.owner),batch['id'])
        self.assertEqual(len(private['members']),1)
        self.assertEqual(private['members'][0]['cards'][0]['name'],self.owner.username+' card')
        for key in ('card_count','destination','handover_note','package_snapshot'):self.assertNotIn(key,private)
        self.assertNotIn('owner_id',private['members'][0])
        self.assertNotIn(self.other.username,str(private))
        self.error(ErrorCode.NOT_FOUND,b.detail,self.req(self.foreign),batch['id'])
        self.error(ErrorCode.NOT_FOUND,b.history,self.req(self.foreign),batch['id'])
        self.assertEqual(b.listing(self.req(self.foreign))['items'],[])

    def test_draft_cancel_releases_allocations_and_retry_does_not_reallocate(self):
        batch=self.create();ref=uuid.uuid4()
        cancelled,changed=b.cancel(self.req(),batch['id'],ref,1,'Regrouping the parcel before shipment.')
        self.assertTrue(changed);self.assertEqual(cancelled['status'],'CANCELLED')
        self.assertFalse(BatchMember.objects.filter(active=True).exists())
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'RECEIPT_CONFIRMED')
        self.assertFalse(b.cancel(self.req(),batch['id'],ref,1,'Regrouping the parcel before shipment.')[1])
        regroup=self.create('regrouped')
        self.assertEqual(BatchMember.objects.filter(submission_id=self.first['id']).count(),2)
        self.assertFalse(b.create(self.req(),batch['code'],[self.first['id'],self.second['id']])[1])
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'BATCHED')
        self.assertEqual(len(b.listing(self.req(self.owner))['items']),2)
        self.assertNotEqual(batch['id'],regroup['id'])

    def test_dispatch_requires_actual_handover_proof_and_explicit_service_check(self):
        batch=self.create();v=self.dispatch_values(batch)
        for key,value in (('service_confirmed',False),('tracking_number',''),('destination',''),('handover_note',''),('proof_id',999999)):
            expected=ErrorCode.NOT_FOUND if key=='proof_id' else ErrorCode.VALIDATION_INVALID
            self.error(expected,b.dispatch,self.req(),**{**v,key:value})
        sent,changed=b.dispatch(self.req(),**v)
        self.assertTrue(changed);self.assertEqual(sent['status'],'DISPATCHED')
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'SENT_TO_GRADER')
        self.assertFalse(b.dispatch(self.req(),**v)[1]);self.assertEqual(BatchEvent.objects.count(),2)
        self.error(ErrorCode.CONFLICT,b.dispatch,self.req(),**{**v,'tracking_number':'DIFFERENT'})
        self.error(ErrorCode.GRADING_BATCH_STATE,b.cancel,self.req(),batch['id'],uuid.uuid4(),2,'Cannot recall a parcel through this API.')

    def test_dispatch_rechecks_owner_activity_receipt_and_proof_scope(self):
        batch=self.create();v=self.dispatch_values(batch)
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,b.dispatch,self.req(),**v)
        User.objects.filter(pk=self.other.pk).update(is_active=True)
        own=Submission.objects.get(pk=self.first['id'])
        SubmissionEvent.objects.filter(submission=own,reason='OWNER_CONFIRMED').delete()
        self.error(ErrorCode.GRADING_BATCH_INELIGIBLE,b.dispatch,self.req(),**v)
        self.assertEqual(GradingBatch.objects.get().status,'DRAFT')

    def test_progress_chronology_terminal_delivery_and_public_history(self):
        batch=self.dispatch(self.create());observed=timezone.now()
        delayed,_=b.progress(self.req(),batch['id'],uuid.uuid4(),2,'DELAYED',observed,'Carrier reported a delay.','Private support details')
        self.assertEqual(delayed['status'],'DELAYED')
        self.error(ErrorCode.VALIDATION_INVALID,b.progress,self.req(),batch['id'],uuid.uuid4(),3,'IN_TRANSIT',batch['dispatched_at']-timedelta(seconds=1),'Old report')
        ref=uuid.uuid4();now=timezone.now()
        delivered,_=b.progress(self.req(),batch['id'],ref,3,'DELIVERED',now,'Parcel delivery reported at the grading destination.','Internal document reference')
        self.assertEqual(delivered['source'],'OPERATOR');self.assertEqual(delivered['status'],'DELIVERED')
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'AT_GRADER')
        self.assertFalse(b.progress(self.req(),batch['id'],ref,3,'DELIVERED',now,'Parcel delivery reported at the grading destination.','Internal document reference')[1])
        self.error(ErrorCode.GRADING_BATCH_STATE,b.progress,self.req(),batch['id'],uuid.uuid4(),4,'IN_TRANSIT',timezone.now(),'Cannot reopen delivery')
        private=b.history(self.req(self.owner),batch['id'])
        self.assertNotIn('internal_note',private['items'][0]);self.assertNotIn('actor_id',private['items'][0])
        self.assertNotIn('Internal document reference',str(private))
        self.assertIn('internal_note',b.history(self.req(),batch['id'],staff=True)['items'][0])

    def test_revision_guard_and_future_observations(self):
        batch=self.create();v=self.dispatch_values(batch)
        self.error(ErrorCode.CONFLICT,b.dispatch,self.req(),**{**v,'expected_revision':9})
        self.error(ErrorCode.VALIDATION_INVALID,b.dispatch,self.req(),**{**v,'dispatched_at':timezone.now()+timedelta(days=1)})
        self.error(ErrorCode.VALIDATION_INVALID,b.dispatch,self.req(),**{**v,'dispatched_at':timezone.now().replace(tzinfo=None)})
        b.dispatch(self.req(),**v)
        self.error(ErrorCode.CONFLICT,b.progress,self.req(),batch['id'],uuid.uuid4(),1,'IN_TRANSIT',timezone.now(),'Update')

    def test_private_proof_not_visible_to_members_without_explicit_publication(self):
        batch=self.create();date=timezone.now();proof=self.proof(batch)
        self.client.force_login(self.owner);self.assertEqual(self.client.get(proof['url']).status_code,404)
        self.client.force_login(self.operator);self.assertEqual(self.client.get(proof['url']).status_code,200)
        v=self.dispatch_values(batch);b.dispatch(self.req(),**v)
        self.client.force_login(self.owner);self.assertEqual(self.client.get(proof['url']).status_code,404)
        self.assertIsNone(b.detail(self.req(self.owner),batch['id'])['proof_url'])
        self.assertLessEqual(date,timezone.now())

    def test_shared_proof_requires_membership_and_dispatch_and_is_never_public(self):
        batch=self.create();v=self.dispatch_values(batch,visible=True)
        url=batch_proofs.url(v['proof_id'])
        self.client.force_login(self.owner);self.assertEqual(self.client.get(url).status_code,404)
        sent,_=b.dispatch(self.req(),**v)
        self.assertEqual(b.detail(self.req(self.owner),batch['id'])['proof_url'],url)
        response=self.client.get(url);self.assertEqual(response.status_code,200);self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(self.client.head(url).content,b'');self.assertEqual(self.client.get(url,HTTP_IF_NONE_MATCH='*').status_code,200)
        self.client.force_login(self.foreign);self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.warehouse);self.assertEqual(self.client.get(url).status_code,404)
        self.client.logout();self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get('/api/grading/batch-proofs/999999999999999999999999/').status_code,404)
        self.assertEqual(self.client.post(url).status_code,405)

    def test_proof_replay_quota_and_freeze_after_dispatch(self):
        batch=self.create();ref=uuid.uuid4();proof=self.proof(batch,ref=ref)
        self.assertFalse(batch_proofs.upload(self.req(),batch['id'],ref,1,self.raw())[1])
        self.error(ErrorCode.CONFLICT,batch_proofs.upload,self.req(),batch['id'],ref,1,self.raw(),True)
        with self.policy(max_proofs=1):self.error(ErrorCode.GRADING_BATCH_LIMIT,self.proof,batch)
        with self.policy(proof_total_max_bytes=proof['size']):self.error(ErrorCode.GRADING_BATCH_LIMIT,self.proof,batch)
        sent=self.dispatch(batch)
        self.error(ErrorCode.GRADING_BATCH_STATE,self.proof,sent)
        self.assertFalse(batch_proofs.upload(self.req(),batch['id'],ref,1,self.raw())[1])

    def test_audit_and_blob_failures_roll_back_all_related_records(self):
        with patch.object(BatchEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertEqual(GradingBatch.objects.count(),0);self.assertEqual(BatchMember.objects.count(),0)
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'RECEIPT_CONFIRMED')
        batch=self.create()
        with patch.object(BatchProofContent.objects,'create',side_effect=RuntimeError('Blob failed')):
            with self.assertRaises(RuntimeError):self.proof(batch)
        self.assertEqual(BatchProof.objects.count(),0)
        v=self.dispatch_values(batch)
        with patch.object(BatchEvent.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):b.dispatch(self.req(),**v)
            with self.assertRaises(RuntimeError):b.cancel(self.req(),batch['id'],uuid.uuid4(),1,'Regrouping')
        self.assertEqual(GradingBatch.objects.get().status,'DRAFT')
        self.assertEqual(Submission.objects.get(pk=self.first['id']).status,'BATCHED')
        self.assertEqual(BatchMember.objects.filter(active=True).count(),2)

    def test_candidate_pages_lists_and_no_external_side_effects(self):
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected Saleor request')):
            page=b.candidates(self.req(),first=1)
            self.assertTrue(page['has_next_page'])
            self.assertEqual(len(b.candidates(self.req(),before_id=page['end_id'])['items']),1)
            self.create()
            self.assertEqual(b.candidates(self.req())['items'],[])
            self.assertEqual(len(b.listing(self.req(self.owner))['items']),1)
        self.error(ErrorCode.VALIDATION_INVALID,b.listing,self.req(),first=21)
        self.error(ErrorCode.VALIDATION_INVALID,b.listing,self.req(),status='GRADED')
        # This TestCase forbids activity DB access; no collector is invoked.

    def test_feature_gate_current_permissions_and_inactive_sessions(self):
        batch=self.create()
        with self.policy(enabled=False):
            self.error(ErrorCode.FEATURE_DISABLED,b.detail,self.req(self.owner),batch['id'])
            self.error(ErrorCode.FEATURE_DISABLED,b.cancel,self.req(),batch['id'],uuid.uuid4(),1,'Regrouping')
        User.objects.filter(pk=self.operator.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,b.listing,self.req(),staff=True)

    def test_database_uniqueness_and_safe_race_conflicts(self):
        batch=self.create();member=BatchMember.objects.first()
        with self.assertRaises(IntegrityError),transaction.atomic():
            BatchMember.objects.create(batch_id=batch['id'],submission=member.submission,receipt=member.receipt,cards=member.cards)
        another=GradingBatch.objects.create(code='constraint-only',package_snapshot=batch['package_snapshot'],card_count=1,created_by=self.operator)
        with self.assertRaises(IntegrityError),transaction.atomic():
            BatchMember.objects.create(batch=another,submission=member.submission,receipt=member.receipt,cards=member.cards)
        with self.assertRaises(IntegrityError),transaction.atomic():GradingBatch.objects.update(status='GRADED')
        with self.assertRaises(IntegrityError),transaction.atomic():
            BatchEvent.objects.create(batch_id=batch['id'],client_reference=uuid.uuid4(),digest='x'*64,actor=self.operator,status='DRAFT',observed_at=timezone.now(),revision=1)
        b.cancel(self.req(),batch['id'],uuid.uuid4(),1,'Regrouping')
        with patch.object(GradingBatch.objects,'create',side_effect=IntegrityError('Concurrent code conflict')):
            self.error(ErrorCode.CONFLICT,b.create,self.req(),'new-code',[self.first['id']])

    def test_policy_bounds(self):
        for key,value in (('ENABLED','maybe'),('MINIMUM_CARDS','201'),('MAX_CARDS','1001'),('MAX_SUBMISSIONS','101'),('PAGE_SIZE','101'),
            ('TEXT_MAX_LENGTH','3001'),('LOOKBACK_DAYS','366'),('MAX_PROOFS','26'),('PROOF_TOTAL_MAX_BYTES','16777217'),
            ('IMAGE_INPUT_MAX_BYTES','1048577'),('IMAGE_MAX_PIXELS','16000001'),('IMAGE_MAX_SIDE','63'),('IMAGE_MAX_BYTES','524289')):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_GRADING_BATCHES_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_owner_privacy_and_create_dispatch_progress_workflow(self):
        self.client.force_login(self.operator)
        create='mutation($ids:[ID!]!){createGradingBatch(code:"graphql-batch",submissionIds:$ids){ok batch{id status revision members{submissionId ownerId cards}} errors{code field}}}'
        result=self.api(create,{'ids':[str(self.first['id']),str(self.second['id'])]})
        self.assertNotIn('errors',result);payload=result['data']['createGradingBatch'];self.assertTrue(payload['ok'],payload)
        batch=payload['batch'];when=timezone.now();proof=self.proof(batch,visible=True)
        dispatch='mutation($id:ID!,$ref:UUID!,$at:DateTime!,$proof:ID!){dispatchGradingBatch(id:$id,clientReference:$ref,expectedRevision:1,carrier:"Example Carrier",trackingNumber:"TRACK-EXAMPLE",destination:"Private destination",handoverNote:"Private handover",publicMessage:"Handed to carrier.",proofId:$proof,dispatchedAt:$at,serviceConfirmed:true){ok batch{status revision} errors{code field}}}'
        result=self.api(dispatch,{'id':batch['id'],'ref':str(uuid.uuid4()),'at':when.isoformat(),'proof':str(proof['id'])})
        self.assertTrue(result['data']['dispatchGradingBatch']['ok'],result)
        self.client.force_login(self.owner)
        result=self.api('query($id:ID!){myGradingBatch(id:$id){status members{submissionId cards} proofUrl} myGradingBatchHistory(id:$id){items{status publicMessage source}}}',{'id':batch['id']})
        self.assertNotIn('errors',result);self.assertEqual(len(result['data']['myGradingBatch']['members']),1)
        self.assertNotIn(self.other.username,str(result));self.assertNotIn('Private handover',str(result))
        result=self.api('query($id:ID!){myGradingBatch(id:$id){destination}}',{'id':batch['id']})
        self.assertIn('errors',result)
        self.client.force_login(self.operator)
        query='mutation($id:ID!,$ref:UUID!,$at:DateTime!){reportGradingBatchProgress(id:$id,clientReference:$ref,expectedRevision:2,status:"DELIVERED",observedAt:$at,publicMessage:"Parcel delivery reported."){ok batch{status} errors{code}}}'
        result=self.api(query,{'id':batch['id'],'ref':str(uuid.uuid4()),'at':timezone.now().isoformat()})
        self.assertEqual(result['data']['reportGradingBatchProgress']['batch']['status'],'DELIVERED')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.operator)
        self.assertEqual(csrf.post('/graphql/',{'query':create},content_type='application/json').status_code,403)
