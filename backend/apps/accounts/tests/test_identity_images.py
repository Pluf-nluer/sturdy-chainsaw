# SPDX-License-Identifier: AGPL-3.0-only
"""Private identity evidence, immutable version binding, normalized bytes and expiry."""
import base64
import io
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from PIL import Image, PngImagePlugin
from apps.accounts import identity_review as review, identity_images as images
from apps.accounts.models import User, IdentitySubmission as Submission, IdentitySubmissionEvent as Event, IdentityEvidenceImage as Photo, IdentityEvidenceContent as Content
from apps.core.policy import load_policy
from . import test_identity_review as fixture


class IdentityImageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.IdentityReviewTests.setUpTestData.__func__(cls)

    request = fixture.IdentityReviewTests.request
    submit = fixture.IdentityReviewTests.submit
    review = fixture.IdentityReviewTests.review
    assert_code = fixture.IdentityReviewTests.assert_code
    call = fixture.IdentityReviewTests.call

    def setUp(self):
        fixture.IdentityReviewTests.setUp(self)
        settings.POLICY['identity_images']['uploads_enabled'] = True
        self.row,_=self.submit()

    def raw(self,color='white',metadata=False,size=(120,80)):
        output=io.BytesIO();photo=Image.new('RGBA',size,color)
        info=PngImagePlugin.PngInfo()
        if metadata:info.add_text('Private note','Sensitive sample metadata')
        photo.save(output,format='PNG',pnginfo=info)
        return base64.b64encode(output.getvalue()).decode()

    def upload(self,**changes):
        values=dict(id=self.row['id'],client_reference=uuid.uuid4(),expected_revision=Submission.objects.get(pk=self.row['id']).revision,
                    kind='FRONT',image_base64=self.raw(),consent=True)
        values.update(changes)
        return images.upload(self.request(),**values)

    def http_client(self,user=None):
        client=Client();client.force_login(user or self.owner);return client

    def test_front_back_normalization_and_atomic_versions(self):
        before=User.objects.filter(pk=self.owner.pk).values().get()
        front,rev,changed=self.upload(image_base64=self.raw(metadata=True))
        self.assertTrue(changed);self.assertEqual(rev,1);self.assertEqual(front['created_revision'],1)
        back,rev,_=self.upload(kind='BACK')
        self.assertEqual(rev,2);self.assertEqual(Photo.objects.count(),2);self.assertEqual(Content.objects.count(),2)
        payload=review.readable(self.request(),self.row['id'])
        self.assertEqual(len(payload['evidence_images']),2)
        self.assertEqual([len(e['evidence_images']) for e in payload['events']],[0,1,2])
        self.assertEqual([e['action'] for e in payload['events']],['SUBMITTED','EVIDENCE_ADDED','EVIDENCE_ADDED'])
        self.assertFalse(payload['official_identity_verified'])
        self.assertEqual(before,User.objects.filter(pk=self.owner.pk).values().get())
        for content in Content.objects.all():
            raw=bytes(content.content)
            self.assertTrue(raw.startswith(b'\xff\xd8'))
            with Image.open(io.BytesIO(raw)) as value:
                self.assertEqual(value.mode,'RGB');self.assertFalse(value.getexif());self.assertNotIn('Private note',value.info)
            self.assertNotIn(b'Sensitive sample metadata',raw)

    def test_http_owner_private_headers_head_and_no_static_bypass(self):
        image,_,_=self.upload();url=image['url']
        response=self.http_client().get(url)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'image/jpeg')
        self.assertEqual(response['Cache-Control'],'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'],'nosniff')
        self.assertIn('sandbox',response['Content-Security-Policy'])
        self.assertEqual(len(response.content),image['size'])
        head=self.http_client().head(url)
        self.assertEqual(head.status_code,200);self.assertEqual(head.content,b'');self.assertEqual(head['Content-Length'],str(image['size']))
        self.assertEqual(Client().get(url).status_code,404)
        self.assertEqual(self.http_client(self.other).get(url).status_code,404)
        self.assertEqual(self.http_client().post(url).status_code,405)
        self.assertEqual(self.http_client().get('/api/accounts/identity-images/9223372036854775808/').status_code,404)

    def test_view_permission_separate_from_review_and_role_staff(self):
        image,_,_=self.upload();url=image['url']
        self.assertEqual(self.http_client(self.admin).get(url).status_code,200)
        self.admin.user_permissions.remove(Permission.objects.get(codename='view_identity_submissions',content_type__app_label='accounts'))
        self.assertEqual(self.http_client(self.admin).get(url).status_code,404)
        self.admin.user_permissions.add(Permission.objects.get(codename='view_identity_submissions',content_type__app_label='accounts'))
        self.admin.role='CUSTOMER';self.admin.is_staff=True;self.admin.save()
        self.assertEqual(self.http_client(self.admin).get(url).status_code,404)

    def test_no_admin_upload_bypass_or_decode_before_authorization(self):
        with patch('apps.accounts.identity_images.normalize') as normalizer:
            self.assert_code('NOT_FOUND',images.upload,self.request(self.admin),self.row['id'],uuid.uuid4(),0,'FRONT','bad',True)
            self.assert_code('NOT_FOUND',images.upload,self.request(self.other),self.row['id'],uuid.uuid4(),0,'FRONT','bad',True)
            self.assert_code('AUTH_REQUIRED',images.upload,self.request(AnonymousUser()),self.row['id'],uuid.uuid4(),0,'FRONT','bad',True)
            normalizer.assert_not_called()

    def test_needs_info_freezes_reference_and_new_reference_gets_new_images(self):
        old,_,_=self.upload()
        current=review.readable(self.request(),self.row['id'])
        current,_=self.review(current,'NEEDS_INFO')
        self.assert_code('IDENTITY_STATE',self.upload,kind='BACK')
        fields=dict(legal_name='Example Owner',country='VN',evidence_reference=current['evidence_reference'])
        current,_=review.transition(self.request(),self.row['id'],uuid.uuid4(),current['revision'],'RESUBMITTED',fields=fields)
        self.assert_code('IDENTITY_EVIDENCE_FROZEN',self.upload,kind='BACK')
        current,_=self.review(current,'NEEDS_INFO')
        current,_=review.transition(self.request(),self.row['id'],uuid.uuid4(),current['revision'],'RESUBMITTED',fields={**fields,'evidence_reference':uuid.uuid4()})
        new,_,_=self.upload()
        payload=review.readable(self.request(),self.row['id'])
        self.assertEqual([i['id'] for i in payload['evidence_images']],[new['id']])
        self.assertEqual([i['id'] for i in payload['events'][1]['evidence_images']],[old['id']])
        self.assertEqual(self.http_client().get(old['url']).status_code,200)

    def test_same_kind_never_replaced(self):
        image,_,_=self.upload()
        saved=bytes(Content.objects.get().content)
        self.assert_code('IDENTITY_EVIDENCE_FROZEN',self.upload,image_base64=self.raw('red'))
        self.assertEqual(bytes(Content.objects.get().content),saved)
        self.assertEqual(Photo.objects.count(),1)

    def test_upload_retry_does_not_extend_revision_or_retention(self):
        nonce=uuid.uuid4();value=self.raw();front,rev,_=self.upload(client_reference=nonce,image_base64=value,expected_revision=0)
        same,current,changed=self.upload(client_reference=nonce,image_base64=value,expected_revision=0)
        self.assertFalse(changed);self.assertEqual(front,same);self.assertEqual(rev,current)
        self.assertEqual(Event.objects.count(),2)
        self.assert_code('CONFLICT',self.upload,client_reference=nonce,image_base64=self.raw('blue'),expected_revision=0)
        self.assert_code('CONFLICT',self.upload,client_reference=nonce,image_base64=value,expected_revision=0,kind='BACK')
        self.assert_code('CONFLICT',self.upload,client_reference=nonce,image_base64=value,expected_revision=1)

    def test_normalized_equivalent_metadata_retry_is_idempotent(self):
        nonce=uuid.uuid4();first,_,_=self.upload(client_reference=nonce,expected_revision=0,image_base64=self.raw())
        same,_,changed=self.upload(client_reference=nonce,expected_revision=0,image_base64=self.raw(metadata=True))
        self.assertFalse(changed);self.assertEqual(first,same)

    def test_retry_after_approval_and_upload_gate_disabled_is_readonly(self):
        nonce=uuid.uuid4();image,_,_=self.upload(client_reference=nonce,expected_revision=0)
        current=review.readable(self.request(),self.row['id']);self.review(current)
        settings.POLICY['identity_images']['uploads_enabled']=False
        self.assertFalse(self.upload(client_reference=nonce,expected_revision=0)[2])
        self.assertEqual(self.http_client().get(image['url']).status_code,200)
        self.assertEqual(Photo.objects.count(),1)
        self.assertEqual(Submission.objects.get().status,'APPROVED')

    def test_no_upload_after_terminal_and_stale_revision(self):
        self.assert_code('CONFLICT',self.upload,expected_revision=1)
        current,_=self.review(self.row,'REJECTED')
        self.assert_code('IDENTITY_STATE',self.upload)
        self.assertEqual(Photo.objects.count(),0)

    def test_explicit_photo_consent_required_even_for_retry(self):
        self.assert_code('VALIDATION_REQUIRED',self.upload,consent=False)
        nonce=uuid.uuid4();self.upload(client_reference=nonce,expected_revision=0)
        self.assert_code('VALIDATION_REQUIRED',self.upload,client_reference=nonce,expected_revision=0,consent=False)

    def test_namespace_collision_with_other_identity_commands_conflicts(self):
        nonce=Submission.objects.get().client_reference
        self.assert_code('CONFLICT',self.upload,client_reference=nonce)
        photo_nonce=uuid.uuid4();self.upload(client_reference=photo_nonce,expected_revision=0)
        row=review.readable(self.request(),self.row['id'])
        self.assert_code('CONFLICT',self.review,row,client_reference=photo_nonce)
        self.assertEqual(Photo.objects.count(),1)

    def test_count_bytes_and_update_caps_are_atomic(self):
        settings.POLICY['identity_images']['max_images']=1
        image,_,_=self.upload()
        self.assert_code('IDENTITY_EVIDENCE_LIMIT',self.upload,kind='BACK')
        settings.POLICY['identity_images']['max_images']=20
        settings.POLICY['identity_images']['submission_max_bytes']=image['size']
        self.assert_code('IDENTITY_EVIDENCE_LIMIT',self.upload,kind='BACK')
        settings.POLICY['identity_images']['submission_max_bytes']=4194304
        settings.POLICY['identity_review']['max_updates']=1
        self.assert_code('IDENTITY_LIMIT',self.upload,kind='BACK')
        self.assertEqual(Submission.objects.get().revision,1)
        self.assertTrue(review.transition(self.request(),self.row['id'],uuid.uuid4(),1,'WITHDRAWN')[1])

    def test_failed_blob_or_event_write_rolls_back_revision_metadata_and_bytes(self):
        for target in ('apps.accounts.identity_images.Content.objects.create','apps.accounts.identity_images.review.append'):
            with patch(target,side_effect=RuntimeError('Simulated evidence failure')):
                with self.assertRaises(RuntimeError):self.upload()
            self.assertEqual(Photo.objects.count(),0);self.assertEqual(Content.objects.count(),0)
            self.assertEqual(Submission.objects.get().revision,0);self.assertEqual(Event.objects.count(),1)

    def test_invalid_formats_base64_kinds_and_bounded_dimensions(self):
        for value in (None,'not-base64','data:image/png;base64,'+self.raw(),base64.b64encode(b'<svg/>').decode(),'/etc/passwd'):
            self.assert_code('VALIDATION_INVALID',self.upload,image_base64=value)
        for kind in ('SELFIE','front',''):
            self.assert_code('VALIDATION_INVALID',self.upload,kind=kind)
        settings.POLICY['identity_images']['image_input_max_bytes']=10
        self.assert_code('VALIDATION_INVALID',self.upload)
        settings.POLICY['identity_images']['image_input_max_bytes']=1048576
        settings.POLICY['identity_images']['image_max_pixels']=100
        self.assert_code('VALIDATION_INVALID',self.upload)
        self.assertEqual(Photo.objects.count(),0)

    def test_animation_and_oversized_normalized_output_rejected(self):
        output=io.BytesIO();one=Image.new('RGB',(20,20),'red');two=Image.new('RGB',(20,20),'blue')
        one.save(output,format='GIF',save_all=True,append_images=[two],duration=100,loop=0)
        self.assert_code('VALIDATION_INVALID',self.upload,image_base64=base64.b64encode(output.getvalue()).decode())
        settings.POLICY['identity_images']['image_max_bytes']=10
        self.assert_code('VALIDATION_INVALID',self.upload)

    def test_alpha_becomes_white_and_dimensions_bounded(self):
        settings.POLICY['identity_images']['image_max_side']=64
        photo,_,_=self.upload(image_base64=self.raw((255,0,0,0),size=(300,100)))
        with Image.open(io.BytesIO(bytes(Content.objects.get().content))) as value:
            self.assertLessEqual(max(value.size),64)
            self.assertTrue(all(c>240 for c in value.getpixel((0,0))))

    def test_logical_expiry_hides_http_and_upload_before_physical_cleanup(self):
        image,_,_=self.upload()
        Submission.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        for user in (self.owner,self.admin):self.assertEqual(self.http_client(user).get(image['url']).status_code,404)
        self.assert_code('IDENTITY_EXPIRED',self.upload)
        self.assertEqual(Content.objects.count(),1)
        self.assertEqual(review.prune(),1)
        self.assertEqual(Content.objects.count(),0);self.assertEqual(Photo.objects.count(),0);self.assertEqual(Event.objects.count(),0)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_feature_and_active_gates_rechecked_on_each_read(self):
        image,_,_=self.upload()
        settings.POLICY['identity_review']['enabled']=False
        self.assertEqual(self.http_client().get(image['url']).status_code,404)
        settings.POLICY['identity_review']['enabled']=True
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assertEqual(self.http_client().get(image['url']).status_code,404)
        self.assert_code('AUTH_REQUIRED',self.upload)

    def test_photo_follows_fixed_submission_expiry_not_upload_or_decision_time(self):
        deadline=Submission.objects.get().expires_at
        settings.POLICY['identity_review']['retention_days']=1
        self.upload();row=review.readable(self.request(),self.row['id']);self.review(row)
        self.assertEqual(Submission.objects.get().expires_at,deadline)

    def test_metadata_list_redaction_and_legacy_reference_fingerprint_unchanged(self):
        record=Submission.objects.get()
        self.assertEqual(record.request_digest,review.digest(dict(legal_name=record.legal_name,country=record.country,evidence_reference=str(record.evidence_reference))))
        self.upload()
        summary=review.listing(self.request())['submissions'][0]
        self.assertNotIn('evidence_images',summary)
        detail=review.readable(self.request(),self.row['id'])
        image=detail['evidence_images'][0]
        for field in ('digest','content','client_reference','owner_id'):self.assertNotIn(field,image)
        self.assertEqual(len(detail['events'][0]['evidence_images']),0)

    def test_database_unique_kind_nonce_and_valid_kind(self):
        self.upload();old=Photo.objects.get()
        # Keep the unknown kind within the column width to exercise its CHECK,
        # rather than PostgreSQL's earlier varchar-length rejection.
        for kind,nonce in (('FRONT',uuid.uuid4()),('BACK',old.client_reference),('OTHER',uuid.uuid4())):
            with self.assertRaises(IntegrityError),transaction.atomic():
                Photo.objects.create(submission=old.submission,evidence_reference=old.evidence_reference,client_reference=nonce,
                    kind=kind,digest='x'*64,size=1,created_revision=1)

    def test_graphql_upload_revision_metadata_and_guarded_url(self):
        query='mutation($id:UUID!,$r:UUID!,$b:String!){uploadMyIdentityEvidence(id:$id,clientReference:$r,expectedRevision:0,kind:"FRONT",imageBase64:$b,consent:true){ok changed submissionRevision image{id kind url createdRevision} errors{code field}}}'
        result=self.call(query,dict(id=str(self.row['id']),r=str(uuid.uuid4()),b=self.raw()))['data']['uploadMyIdentityEvidence']
        self.assertTrue(result['ok']);self.assertEqual(result['submissionRevision'],1)
        self.assertEqual(self.http_client().get(result['image']['url']).status_code,200)
        listing=self.call('{myIdentitySubmissions{submissions{evidenceImages{id url}}}}')['data']['myIdentitySubmissions']['submissions']
        self.assertEqual(listing,[dict(evidenceImages=None)])
        detail=self.call('query($id:UUID!){myIdentitySubmission(id:$id){evidenceImages{id} events{evidenceImages{id}}}}',dict(id=str(self.row['id'])))['data']['myIdentitySubmission']
        self.assertEqual(len(detail['evidenceImages']),1)
        self.assertEqual(detail['events'][0]['evidenceImages'],[])

    def test_graphql_error_csrf_and_public_policy(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.owner)
        response=client.post('/graphql/',{'query':'mutation{logout{ok}}'},content_type='application/json')
        self.assertEqual(response.status_code,403)
        result=self.call('{publicConfig{identityImages{uploadsEnabled maxImages imageMaxBytes}}}')
        self.assertEqual(result['data']['publicConfig']['identityImages'],dict(uploadsEnabled=True,maxImages=20,imageMaxBytes=524288))
        query='mutation($id:UUID!,$r:UUID!){uploadMyIdentityEvidence(id:$id,clientReference:$r,expectedRevision:0,kind:"FRONT",imageBase64:"invalid",consent:true){ok image{id} submissionRevision errors{code field}}}'
        result=self.call(query,dict(id=str(self.row['id']),r=str(uuid.uuid4())))['data']['uploadMyIdentityEvidence']
        self.assertFalse(result['ok']);self.assertIsNone(result['submissionRevision']);self.assertEqual(result['errors'][0]['field'],'imageBase64')

    def test_policy_validation(self):
        import os
        for key,value in [('MAX_IMAGES','101'),('INPUT_MAX_BYTES','1048577'),('MAX_SIDE','63'),('MAX_PIXELS','0'),('SUBMISSION_MAX_BYTES','10')]:
            with patch.dict(os.environ,{'POLICY_IDENTITY_IMAGES_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
