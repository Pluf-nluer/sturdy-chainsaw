# SPDX-License-Identifier: AGPL-3.0-only
"""Private evidence, discrepancy resolution, version binding and warehouse confirmation workflow."""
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
from .models import ServicePackage, Submission, SubmissionEvent, IntakeReceipt, IntakeImage, IntakeImageContent
from . import submissions as intake, receipts as r, receipt_images as images


class ReceiptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner=User.objects.create_user('receipt_owner','owner@example.test',None,display_name='Owner')
        cls.other=User.objects.create_user('receipt_other','other@example.test',None,display_name='Other')
        cls.staff=User.objects.create_user('receipt_staff','staff@example.test',None,display_name='Warehouse',role='ADMIN')
        cls.reviewer=User.objects.create_user('receipt_review','review@example.test',None,display_name='Reviewer',role='ADMIN')
        cls.staff.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='receive_grading_cards'))
        cls.reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_submissions'))
        now=timezone.now()
        cls.package=ServicePackage.objects.create(code='receipt-standard',organization='Example Grader',name='Standard',currency='USD',
            fee_per_card=10,handling_fee=1,business_days_min=10,business_days_max=20,timeline_note='Receipt then grading.',
            included_fees='Grading only.',excluded_fees='Freight and taxes.',source_note='Fictional test fees.',
            valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=10),published=True)

    def setUp(self):
        p=copy.deepcopy(settings.POLICY)
        p['grading_submissions'].update(enabled=True,intake_instructions='Actual receiving instructions.',responsibility_notice='Shipping and custody terms.')
        p['grading_receipts']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.received_at=timezone.now()-timedelta(minutes=1)
        self.row=self.make_ready()

    def req(self,user=None):return SimpleNamespace(user=user or self.staff)

    def make_ready(self,owner=None):
        user=owner or self.owner
        card=dict(reference='declared-1',name='English card',set_name='',number='',language='English',notes='',declared_value='80')
        row,_=intake.submit(self.req(user),uuid.uuid4(),self.package.code,1,[card],'intake-v1',True)
        return intake.review(self.req(self.reviewer),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Approved for shipment.')[0]

    def photo(self,kind='PACKAGE',reference='',row=None,client_reference=None,expected_revision=None,color='red'):
        row=row or self.row
        return images.upload(self.req(),row['id'],client_reference or uuid.uuid4(),expected_revision or row['revision'],kind,self.raw(color),reference)[0]

    def raw(self,color='red',format='PNG'):
        buffer=io.BytesIO();Image.new('RGB',(64,96),color).save(buffer,format=format)
        return base64.b64encode(buffer.getvalue()).decode()

    def values(self,**changes):
        front=self.photo('FRONT','actual-1');back=self.photo('BACK','actual-1');package=self.photo()
        v=dict(handover_method='DIRECT',received_at=self.received_at,package_condition='INTACT',label_note='',packing_list_present=False,
            document_notes='',package_image_id=package['id'],label_image_id=None,packing_list_image_id=None,resolved_issues=[],resolution_note='',
            cards=[dict(reference='actual-1',declared_reference='declared-1',name='English card',set_name='',number='',language='English',notes='',
                condition='AS_DECLARED',identity_matches=True,front_image_id=front['id'],back_image_id=back['id'])])
        v.update(changes);return v

    def record(self,values=None,reference=None,revision=None):
        return r.record(self.req(),self.row['id'],reference or uuid.uuid4(),revision or self.row['revision'],values or self.values())[0]

    def error(self,code,fn,*args,**kwargs):
        with self.assertRaises(DomainError) as caught:fn(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)
        return caught.exception

    def policy(self,**changes):
        p=copy.deepcopy(settings.POLICY);p['grading_receipts'].update(changes)
        return self.settings(POLICY=p)

    def decide(self,receipt,decision='CONFIRM',message='',revision=None):
        return r.decide(self.req(self.owner),self.row['id'],receipt['id'],revision or receipt['submission_revision'],decision,message)

    def test_clean_receipt_owner_confirms_and_history_preserves_events(self):
        receipt=self.record()
        self.assertEqual(receipt['submission_status'],'RECEIPT_REVIEW')
        self.assertEqual(receipt['observed_issues'],[]);self.assertEqual(len(receipt['images']),3)
        confirmed,changed=self.decide(receipt)
        self.assertTrue(changed);self.assertEqual(confirmed['submission_status'],'RECEIPT_CONFIRMED')
        self.assertEqual(intake.detail(self.req(self.owner),self.row['id'])['status'],'RECEIPT_CONFIRMED')
        event=intake.history(self.req(self.owner),self.row['id'])['items'][0]
        self.assertEqual(event['reason'],'OWNER_CONFIRMED')
        self.assertEqual(event['receipt_id'],receipt['id'])
        self.assertFalse(self.decide(confirmed)[1])
        self.error(ErrorCode.CONFLICT,self.decide,receipt)

    def test_warehouse_permission_separate_from_review_and_owner(self):
        for user in (self.owner,self.other,self.reviewer):
            self.error(ErrorCode.AUTH_FORBIDDEN,r.latest,self.req(user),self.row['id'],staff=True)
            self.error(ErrorCode.AUTH_FORBIDDEN,images.upload,self.req(user),self.row['id'],uuid.uuid4(),2,'PACKAGE',self.raw())
        self.other.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='receive_grading_cards'))
        self.error(ErrorCode.AUTH_FORBIDDEN,r.latest,self.req(self.other),self.row['id'],staff=True)
        self.error(ErrorCode.AUTH_REQUIRED,r.latest,self.req(AnonymousUser()),self.row['id'])

    def test_owner_and_foreign_receipt_scope(self):
        self.assertIsNone(r.latest(self.req(self.owner),self.row['id']))
        receipt=self.record()
        self.error(ErrorCode.NOT_FOUND,r.latest,self.req(self.other),self.row['id'])
        self.error(ErrorCode.NOT_FOUND,r.history,self.req(self.other),self.row['id'])
        self.error(ErrorCode.NOT_FOUND,r.decide,self.req(self.other),self.row['id'],receipt['id'],3,'CONFIRM')
        self.assertEqual(r.latest(self.req(self.owner),self.row['id'])['id'],receipt['id'])

    def test_no_self_receipt_even_with_warehouse_permission(self):
        own=self.make_ready(owner=self.staff)
        self.error(ErrorCode.AUTH_FORBIDDEN,r.latest,self.req(),own['id'],staff=True)
        self.error(ErrorCode.AUTH_FORBIDDEN,images.upload,self.req(),own['id'],uuid.uuid4(),2,'PACKAGE',self.raw())

    def test_dispute_corrected_version_and_stale_owner_binding(self):
        v=self.values();first=self.record(v)
        disputed,_=self.decide(first,'DISPUTE','The card number needs to be checked.')
        self.assertEqual(disputed['submission_status'],'RECEIPT_DISPUTED')
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,self.decide,disputed)
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),4,v)
        v['resolution_note']='The number was inspected again and the identification was verified.'
        second=self.record(v,revision=4)
        self.error(ErrorCode.CONFLICT,r.decide,self.req(self.owner),self.row['id'],first['id'],5,'CONFIRM')
        self.decide(second)
        history=r.history(self.req(self.owner),self.row['id'])
        self.assertEqual(len(history['items']),2)
        self.assertEqual(history['items'][1]['payload']['resolution_note'],'')
        self.assertEqual(history['items'][0]['payload']['resolution_note'],v['resolution_note'])

    def test_observed_discrepancy_needs_explicit_resolution_and_owner_confirmation(self):
        v=self.values(package_condition='DAMAGED')
        v['cards'][0]['condition']='DAMAGED'
        v['cards'][0]['name']='Different card'
        first=self.record(v)
        self.assertEqual(set(first['unresolved_issues']),{'PACKAGE_CONDITION','CARD_CONDITION','IDENTITY_MISMATCH'})
        self.error(ErrorCode.GRADING_RECEIPT_UNRESOLVED,self.decide,first)
        v['resolved_issues']=first['observed_issues'];v['resolution_note']='Identification corrected and damage documented for sender acceptance.'
        second=self.record(v,revision=first['submission_revision'])
        self.assertEqual(second['unresolved_issues'],[])
        self.assertEqual(second['observed_issues'],first['observed_issues'])
        self.assertEqual(self.decide(second)[0]['submission_status'],'RECEIPT_CONFIRMED')

    def test_empty_missing_and_unexpected_cards_are_not_silently_accepted(self):
        v=self.values();v['cards']=[]
        first=self.record(v)
        self.assertIn('MISSING_CARDS',first['observed_issues'])
        v['resolved_issues']=['MISSING_CARDS'];v['resolution_note']='No cards were present in the parcel.'
        second=self.record(v,revision=3)
        self.error(ErrorCode.GRADING_RECEIPT_UNRESOLVED,self.decide,second)
        self.row['revision']=4
        v2=self.values();v2['cards'][0]['declared_reference']=None
        v2['resolution_note']='Recorded an unexpected card for investigation.'
        third=self.record(v2,revision=4)
        self.assertEqual(set(third['observed_issues']),{'MISSING_CARDS','UNEXPECTED_CARDS'})

    def test_courier_requires_label_and_records_missing_packing_list(self):
        v=self.values(handover_method='COURIER')
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v.update(label_note='Sender parcel reference and packing declaration checked.',document_notes='No packing list in parcel.')
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v['label_image_id']=self.photo('LABEL')['id']
        receipt=self.record(v)
        self.assertEqual(receipt['unresolved_issues'],['PACKING_LIST_MISSING'])

    def test_packing_list_photo_presence_and_matching(self):
        v=self.values(packing_list_present=True)
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v['packing_list_image_id']=self.photo('PACKING_LIST')['id']
        self.assertEqual(self.record(v)['unresolved_issues'],[])

    def test_evidence_roles_reference_scope_and_capture_time(self):
        v=self.values();v['cards'][0]['front_image_id']=v['package_image_id']
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v=self.values();wrong=self.photo('FRONT','wrong-card')
        v['cards'][0]['front_image_id']=wrong['id']
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v=self.values();foreign=self.make_ready(owner=self.other)
        v['package_image_id']=self.photo(row=foreign)['id']
        self.error(ErrorCode.NOT_FOUND,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)
        v=self.values()
        IntakeImage.objects.filter(pk=v['package_image_id']).update(created_at=self.received_at-timedelta(seconds=1))
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)

    def test_duplicate_and_unknown_card_mappings_rejected(self):
        for change in ('duplicate','unknown'):
            v=self.values()
            if change=='duplicate':v['cards']*=2
            else:v['cards'][0]['declared_reference']='unknown'
            self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)

    def test_image_normalization_strips_metadata_and_rejects_invalid_formats(self):
        source=Image.new('RGB',(80,120),'white');exif=Image.Exif();exif[315]='Private metadata'
        out=io.BytesIO();source.save(out,format='JPEG',exif=exif)
        clean=images.normalize(base64.b64encode(out.getvalue()).decode())
        normalized=Image.open(io.BytesIO(clean));self.assertEqual(normalized.format,'JPEG');self.assertFalse(normalized.getexif())
        for value in ('not base64','data:image/png;base64,AAAA',self.raw(format='GIF'),'☃'):
            self.error(ErrorCode.VALIDATION_INVALID,images.normalize,value)
        with self.policy(image_max_pixels=1):self.error(ErrorCode.VALIDATION_INVALID,images.normalize,self.raw())
        with self.policy(image_input_max_bytes=1):self.error(ErrorCode.VALIDATION_INVALID,images.normalize,self.raw())
        with self.policy(image_max_bytes=1):self.error(ErrorCode.VALIDATION_INVALID,images.normalize,self.raw())

    def test_image_count_size_limits_and_retry(self):
        reference=uuid.uuid4();photo=self.photo(client_reference=reference)
        result,changed=images.upload(self.req(),self.row['id'],reference,2,'PACKAGE',self.raw())
        self.assertEqual(result,photo);self.assertFalse(changed)
        self.error(ErrorCode.CONFLICT,images.upload,self.req(),self.row['id'],reference,2,'PACKAGE',self.raw('blue'))
        with self.policy(max_images=1):self.error(ErrorCode.GRADING_RECEIPT_LIMIT,self.photo)
        with self.policy(submission_max_bytes=photo['size']):self.error(ErrorCode.GRADING_RECEIPT_LIMIT,self.photo)
        self.assertEqual(IntakeImage.objects.count(),1)

    def test_confirmed_receipt_is_frozen_and_upload_replay_is_safe(self):
        photo_ref=uuid.uuid4();photo=self.photo(client_reference=photo_ref)
        receipt_ref=uuid.uuid4();v=self.values();first=self.record(v,reference=receipt_ref)
        confirmed,_=self.decide(first)
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,r.record,self.req(),self.row['id'],uuid.uuid4(),confirmed['submission_revision'],v)
        self.error(ErrorCode.GRADING_SUBMISSION_STATE,self.photo,expected_revision=confirmed['submission_revision'])
        replay,changed=r.record(self.req(),self.row['id'],receipt_ref,2,v)
        self.assertFalse(changed);self.assertEqual(replay['submission_status'],'RECEIPT_CONFIRMED')
        _,changed=images.upload(self.req(),self.row['id'],photo_ref,2,'PACKAGE',self.raw())
        self.assertFalse(changed)
        self.assertEqual(replay['id'],first['id'])

    def test_receipt_replay_conflicts_and_version_budget(self):
        v=self.values();reference=uuid.uuid4();receipt=self.record(v,reference=reference)
        self.assertFalse(r.record(self.req(),self.row['id'],reference,2,v)[1])
        changed=copy.deepcopy(v);changed['document_notes']='Changed'
        self.error(ErrorCode.CONFLICT,r.record,self.req(),self.row['id'],reference,3,changed)
        changed['resolution_note']='Reviewed again.'
        with self.policy(max_versions=1):self.error(ErrorCode.GRADING_RECEIPT_LIMIT,r.record,self.req(),self.row['id'],uuid.uuid4(),3,changed)
        self.assertEqual(IntakeReceipt.objects.count(),1)

    def test_rollback_preserves_blob_metadata_and_receipt_status(self):
        with patch.object(IntakeImageContent.objects,'create',side_effect=RuntimeError('Blob failure')):
            with self.assertRaises(RuntimeError):self.photo()
        self.assertEqual(IntakeImage.objects.count(),0)
        v=self.values()
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('Audit failure')):
            with self.assertRaises(RuntimeError):self.record(v)
        self.assertEqual(IntakeReceipt.objects.count(),0)
        self.assertEqual(Submission.objects.get(pk=self.row['id']).status,'READY_TO_SEND')
        receipt=self.record(v)
        with patch.object(SubmissionEvent.objects,'create',side_effect=RuntimeError('Audit failure')):
            with self.assertRaises(RuntimeError):self.decide(receipt)
        self.assertEqual(Submission.objects.get(pk=self.row['id']).status,'RECEIPT_REVIEW')

    def test_private_http_image_guard_draft_finalized_and_inactive(self):
        v=self.values();url=images.image_url(v['package_image_id'])
        self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.owner);self.assertEqual(self.client.get(url).status_code,404)
        self.record(v)
        response=self.client.get(url);self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'image/jpeg');self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(self.client.head(url).content,b'')
        self.assertEqual(self.client.get(url,HTTP_IF_NONE_MATCH='*').status_code,200)
        self.client.force_login(self.other);self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.reviewer);self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.staff);self.assertEqual(self.client.get(url).status_code,200)
        User.objects.filter(pk=self.staff.pk).update(is_active=False)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get('/api/grading/intake-images/999999999999999999999999/').status_code,404)
        self.assertEqual(self.client.post(url).status_code,405)

    def test_feature_gate_on_data_evidence_and_mutations(self):
        receipt=self.record();url=receipt['images'][0]['url']
        with self.policy(enabled=False):
            self.error(ErrorCode.FEATURE_DISABLED,r.latest,self.req(self.owner),self.row['id'])
            self.error(ErrorCode.FEATURE_DISABLED,self.decide,receipt)
            self.client.force_login(self.staff);self.assertEqual(self.client.get(url).status_code,404)

    def test_received_timestamp_resolution_and_text_validation(self):
        v=self.values()
        for field,value in (('received_at',timezone.now()+timedelta(days=1)),('received_at',self.received_at.replace(tzinfo=None)),
            ('received_at',timezone.now()-timedelta(days=31)),('resolved_issues',['PACKAGE_CONDITION']),('resolution_note','\x00'),('package_condition','UNKNOWN')):
            changed={**v,field:value}
            self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,changed)
        v['package_condition']='DAMAGED';v['resolved_issues']=['PACKAGE_CONDITION']
        self.error(ErrorCode.VALIDATION_INVALID,r.record,self.req(),self.row['id'],uuid.uuid4(),2,v)

    def test_no_activity_or_saleor_and_bounded_history(self):
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected Saleor request')):
            first=self.record();self.decide(first,'DISPUTE','Please inspect again.')
            v=first['payload'];v=copy.deepcopy(v)
            from django.utils.dateparse import parse_datetime
            v['received_at']=parse_datetime(v['received_at']);v['resolution_note']='Rechecked the same evidence.'
            self.record(v,revision=4)
            page=r.history(self.req(self.owner),self.row['id'],first=1)
            self.assertTrue(page['has_next_page'])
            self.assertEqual(len(r.history(self.req(self.owner),self.row['id'],before_id=page['end_id'])['items']),1)
        # This TestCase forbids activity DB access; receipt work must not collect activity.

    def test_constraints_and_policy_bounds(self):
        photo=self.photo();row=IntakeImage.objects.get(pk=photo['id'])
        with self.assertRaises(IntegrityError),transaction.atomic():IntakeImage.objects.filter(pk=row.pk).update(kind='OTHER')
        for key,value in (('ENABLED','maybe'),('MAX_CARDS','101'),('MAX_IMAGES','251'),('MAX_VERSIONS','26'),('TEXT_MAX_LENGTH','2001'),
            ('RECEIPT_LOOKBACK_DAYS','366'),('IMAGE_INPUT_MAX_BYTES','1048577'),('IMAGE_MAX_PIXELS','16000001'),('IMAGE_MAX_SIDE','63'),
            ('IMAGE_MAX_BYTES','524289'),('SUBMISSION_MAX_BYTES','33554433')):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_GRADING_RECEIPTS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_full_receipt_workflow_and_input_defaults(self):
        self.client.force_login(self.staff)
        upload='mutation($id:ID!,$ref:UUID!,$data:String!){uploadGradingIntakeImage(id:$id,clientReference:$ref,expectedRevision:2,kind:"PACKAGE",imageBase64:$data){ok image{id url} errors{code}}}'
        response=self.api(upload,{'id':str(self.row['id']),'ref':str(uuid.uuid4()),'data':self.raw()})
        self.assertTrue(response['data']['uploadGradingIntakeImage']['ok'])
        v=self.values();data={intake.guide.field_name(k):(value.isoformat() if hasattr(value,'isoformat') else value) for k,value in v.items()}
        data['cards']=[{intake.guide.field_name(k):str(value) if k.endswith('_image_id') else value for k,value in card.items()} for card in v['cards']]
        for key in ('labelNote','labelImageId','packingListImageId','documentNotes','resolutionNote','resolvedIssues'):data.pop(key)
        mutation='mutation($id:ID!,$ref:UUID!,$input:IntakeReceiptInput!){recordGradingReceipt(id:$id,clientReference:$ref,expectedRevision:2,input:$input){ok receipt{id submissionRevision unresolvedIssues} errors{code field}}}'
        response=self.api(mutation,{'id':str(self.row['id']),'ref':str(uuid.uuid4()),'input':data})
        self.assertNotIn('errors',response);payload=response['data']['recordGradingReceipt'];self.assertTrue(payload['ok'],payload)
        receipt=payload['receipt'];self.client.force_login(self.owner)
        response=self.api('mutation($id:ID!,$receipt:ID!){decideMyGradingReceipt(id:$id,receiptId:$receipt,expectedRevision:3,decision:"CONFIRM"){ok receipt{submissionStatus} errors{code}}}',{'id':str(self.row['id']),'receipt':receipt['id']})
        self.assertEqual(response['data']['decideMyGradingReceipt']['receipt']['submissionStatus'],'RECEIPT_CONFIRMED')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.staff)
        self.assertEqual(csrf.post('/graphql/',{'query':upload},content_type='application/json').status_code,403)
