# SPDX-License-Identifier: AGPL-3.0-only
"""Private pairs, actual filesystem media, retries, CSRF and conserved visibility."""
import copy
import io
import os
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch
from PIL import Image
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection,connections,transaction,IntegrityError
from django.test import TestCase,TransactionTestCase,Client,SimpleTestCase
from django.utils import timezone
from apps.accounts.models import User
from apps.stores.models import Store
from apps.notifications.models import NotificationEvent,NotificationPreference
from apps.core.errors import DomainError,ErrorCode
from . import direct as d,direct_files as files
from .models import DirectConversation as Conversation,DirectMessage as Message,DirectCommand as Command,DirectAttachment as Attachment


def image_bytes(color='red'):
    out=io.BytesIO();Image.new('RGB',(40,25),color).save(out,'PNG');return out.getvalue()


class Fixture:
    def setUp(self):
        super().setUp()
        self.directory=tempfile.TemporaryDirectory(prefix='direct-test-');self.addCleanup(self.directory.cleanup)
        policy=copy.deepcopy(settings.POLICY);policy['direct_messaging'].update(enabled=True,uploads_enabled=True)
        self.enterContext(self.settings(MEDIA_ROOT=Path(self.directory.name),POLICY=policy,FUZCAKE_ENABLED=False))
        self.buyer=User.objects.create_user('alex_morgan','alex@personal.test','isolated-secret',display_name='Alex Morgan')
        self.seller=User.objects.create_user('avery_hayes','avery@personal.test','isolated-secret',display_name='Avery Hayes',role='SELLER')
        self.other=User.objects.create_user('jordan_brooks','jordan@personal.test','isolated-secret',display_name='Jordan Brooks',role='SELLER')
        self.admin=User.objects.create_superuser('taylor_evans','taylor@personal.test','isolated-secret',display_name='Taylor Evans')
        self.store=Store.objects.create(owner=self.seller,name='Avery Collectibles',slug='avery-collectibles')
        self.other_store=Store.objects.create(owner=self.other,name='Jordan Collectibles',slug='jordan-collectibles')
        self.request=SimpleNamespace(user=self.buyer)
        self.seller_request=SimpleNamespace(user=self.seller)
        self.row,_=d.open_conversation(self.request,'STORE',str(self.store.pk),uuid.uuid4(),d.scope(self.buyer))
        self.id=self.row['id']
    def send(self,who=None,**values):
        who=who or self.buyer
        return d.send(SimpleNamespace(user=who),id=self.id,body=values.pop('body','Is this item available?'),client_reference=values.pop('client_reference',uuid.uuid4()),account_scope=d.scope(who),**values)
    def upload(self,content=None,reference=None):
        return files.upload(self.request,self.id,reference or uuid.uuid4(),d.scope(self.buyer),SimpleUploadedFile('private-name.png',content or image_bytes(),'image/png'))
    def assert_code(self,code,call,*args,**kwargs):
        with self.assertRaises(DomainError) as raised:call(*args,**kwargs)
        self.assertEqual(raised.exception.code,code)


class DirectTests(Fixture,TestCase):
    def test_private_pair_replay_uses_sources_not_user_directory(self):
        ref=uuid.uuid4();first,_=d.open_conversation(self.request,'STORE',str(self.store.pk),ref,d.scope(self.buyer))
        second,recorded=d.open_conversation(self.request,'STORE',str(self.store.pk),ref,d.scope(self.buyer))
        self.assertFalse(recorded);self.assertEqual(first['id'],second['id']);self.assertEqual(Conversation.objects.count(),1)
        self.assert_code(ErrorCode.CONFLICT,d.open_conversation,self.request,'STORE',str(self.other_store.pk),ref,d.scope(self.buyer))
        for request in (SimpleNamespace(user=self.other),SimpleNamespace(user=self.admin)):
            self.assert_code(ErrorCode.NOT_FOUND,d.detail,request,self.id)
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.open_conversation,self.request,'USER',str(self.seller.pk),uuid.uuid4(),d.scope(self.buyer))
        self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,d.open_conversation,self.seller_request,'STORE',str(self.store.pk),uuid.uuid4(),d.scope(self.seller))

    def test_send_quote_edit_and_terminal_removal(self):
        first,_=self.send();reply,_=self.send(self.seller,body='Yes, it is available.',reply_to_id=first['id'])
        self.assertEqual(reply['quote']['body'],'Is this item available?')
        edit,changed=d.change_message(self.request,first['id'],1,uuid.uuid4(),d.scope(self.buyer),'EDIT','Could you confirm its condition?')
        self.assertTrue(changed);self.assertIsNotNone(edit['edited_at'])
        reply=d.messages(self.seller_request,self.id)['items'][0];self.assertEqual(reply['quote']['body'],edit['body'])
        self.assert_code(ErrorCode.NOT_FOUND,d.change_message,self.seller_request,first['id'],2,uuid.uuid4(),d.scope(self.seller),'EDIT','No')
        deleted,_=d.change_message(self.request,first['id'],2,uuid.uuid4(),d.scope(self.buyer),'DELETE')
        self.assertIsNone(deleted['body']);self.assertIsNone(d.messages(self.seller_request,self.id)['items'][0]['quote']['body'])
        self.assert_code(ErrorCode.DIRECT_MESSAGE_REMOVED,d.change_message,self.request,first['id'],3,uuid.uuid4(),d.scope(self.buyer),'EDIT','Restore')

    def test_nonce_replay_after_edit_does_not_restore_previous_body(self):
        ref=uuid.uuid4();first,_=self.send(client_reference=ref)
        d.change_message(self.request,first['id'],1,uuid.uuid4(),d.scope(self.buyer),'EDIT','Updated question')
        repeated,recorded=self.send(client_reference=ref)
        self.assertFalse(recorded);self.assertEqual(repeated['body'],'Updated question');self.assertEqual(Message.objects.count(),1)
        self.assert_code(ErrorCode.CONFLICT,self.send,body='Different',client_reference=ref)

    def test_read_is_explicit_monotonic_and_query_has_no_side_effects(self):
        first,_=self.send();second,_=self.send();before=Command.objects.count()
        self.assertEqual(d.detail(self.seller_request,self.id)['unread_count'],2)
        d.messages(self.seller_request,self.id);d.inbox(self.seller_request,unread_only=True)
        self.assertEqual(Command.objects.count(),before)
        d.state(self.seller_request,self.id,'READ',uuid.uuid4(),d.scope(self.seller),through_message_id=second['id'])
        d.state(self.seller_request,self.id,'READ',uuid.uuid4(),d.scope(self.seller),through_message_id=first['id'])
        self.assertEqual(d.detail(self.seller_request,self.id)['unread_count'],0)
        self.assertEqual(d.inbox(self.seller_request,unread_only=True)['items'],[])

    def test_block_stops_both_directions_but_preserves_history_and_owner_removal(self):
        first,_=self.send();current=d.detail(self.seller_request,self.id)
        d.state(self.seller_request,self.id,'BLOCK',uuid.uuid4(),d.scope(self.seller),expected_revision=current['revision'])
        self.assertFalse(d.detail(self.request,self.id)['can_send'])
        self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,self.send)
        self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,self.send,self.seller)
        self.assertEqual(len(d.messages(self.request,self.id)['items']),1)
        d.change_message(self.request,first['id'],1,uuid.uuid4(),d.scope(self.buyer),'DELETE')
        current=d.detail(self.seller_request,self.id)
        d.state(self.seller_request,self.id,'UNBLOCK',uuid.uuid4(),d.scope(self.seller),expected_revision=current['revision'])
        self.send()

    def test_revoked_password_session_inactive_and_cross_account_form(self):
        self.assert_code(ErrorCode.CONFLICT,d.send,self.seller_request,self.id,'Hello',uuid.uuid4(),d.scope(self.buyer))
        User.objects.filter(pk=self.buyer.pk).update(session_version=self.buyer.session_version+1)
        self.assert_code(ErrorCode.AUTH_REQUIRED,d.messages,self.request,self.id)
        self.buyer.refresh_from_db();self.send()
        User.objects.filter(pk=self.seller.pk).update(is_active=False)
        self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,self.send)

    def test_text_bounds_reply_scope_and_rate_budget(self):
        for body in ('','\x00bad',None,'x'*5001):
            with self.assertRaises(DomainError):self.send(body=body)
        self.assert_code(ErrorCode.NOT_FOUND,self.send,reply_to_id=99999)
        self.send(body='  Cafe\u0301\r\nHello  ')
        self.assertEqual(Message.objects.get().body,'Café\nHello')
        with patch.dict(settings.POLICY['direct_messaging'],{'messages_per_hour':1}):self.assert_code(ErrorCode.RATE_LIMITED,self.send)

    def test_inbox_latest_first_scoped_cursor_count_search_and_pages(self):
        other,_=d.open_conversation(self.request,'STORE',self.other_store.pk,uuid.uuid4(),d.scope(self.buyer))
        self.send();page=d.inbox(self.request,first=1)
        self.assertEqual(page['items'][0]['id'],self.id);self.assertEqual(page['total_count'],2);self.assertTrue(page['has_next_page'])
        next_page=d.inbox(self.request,first=1,before_id=page['end_id'])
        self.assertEqual(next_page['items'][0]['id'],other['id'])
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.inbox,self.request,first=1,before_id=page['end_id'],search='Avery')
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.inbox,self.seller_request,first=1,before_id=page['end_id'])
        self.assertEqual(d.inbox(self.request,search='Avery')['total_count'],1)

    def test_disabled_new_work_preserves_history_read_delete_block(self):
        sent,_=self.send()
        with patch.dict(settings.POLICY['direct_messaging'],{'enabled':False}):
            self.assert_code(ErrorCode.FEATURE_DISABLED,self.send)
            self.assertEqual(len(d.messages(self.request,self.id)['items']),1)
            d.change_message(self.request,sent['id'],1,uuid.uuid4(),d.scope(self.buyer),'DELETE')
            current=d.detail(self.request,self.id)
            d.state(self.request,self.id,'BLOCK',uuid.uuid4(),d.scope(self.buyer),expected_revision=current['revision'])

    def test_notification_contains_no_message_body_and_rolls_back_with_send(self):
        self.send(body='Private item details, never a notification preview')
        event=NotificationEvent.objects.get(kind='DIRECT_MESSAGE')
        self.assertNotIn('Private item details',event.body);self.assertEqual(event.audience['users'],[self.seller.pk])
        with patch('apps.notifications.services.emit',side_effect=RuntimeError('isolated-outbox-fault')):
            with self.assertRaises(RuntimeError):self.send(body='Do not persist')
        self.assertEqual(Message.objects.count(),1)

    def test_schema_private_projection_and_graphql_csrf(self):
        from apps.core.schema import schema
        self.send();query='query($id:UUID!){myConversationMessages(id:$id){items{id body displayName role quote{id body} attachments{id url}}} myMessagingAccess{accountScope enabled}}'
        result=schema.execute(query,variable_values={'id':str(self.id)},context_value=self.request)
        self.assertIsNone(result.errors,result.errors);self.assertEqual(result.data['myConversationMessages']['items'][0]['displayName'],'Alex Morgan')
        self.assertNotIn('email',str(result.data));self.assertEqual(len(result.data['myMessagingAccess']['accountScope']),64)
        denied=schema.execute(query,variable_values={'id':str(self.id)},context_value=SimpleNamespace(user=self.admin));self.assertTrue(denied.errors)
        client=Client(enforce_csrf_checks=True);client.force_login(self.buyer)
        response=client.post('/graphql/',data={'query':'mutation{sendMyDirectMessage(id:"'+str(self.id)+'",body:"Hi",clientReference:"'+str(uuid.uuid4())+'",accountScope:"'+d.scope(self.buyer)+'"){ok}}'},content_type='application/json')
        self.assertEqual(response.status_code,403)


class FileTests(Fixture,TestCase):
    def test_normalized_file_has_no_database_bytes_and_expires_from_successful_send(self):
        asset,_=self.upload();row=Attachment.objects.get(pk=asset['id']);path=files.path_for(row.storage_key)
        self.assertTrue(path.is_file());self.assertEqual(row.content_type,'image/jpeg');self.assertEqual(row.state,'READY')
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertFalse(any(f.get_internal_type()=='BinaryField' for f in Attachment._meta.fields))
        Attachment.objects.filter(pk=row.pk).update(created_at=timezone.now()-timedelta(hours=20),expires_at=timezone.now()+timedelta(hours=4))
        sent,_=self.send(body='',attachment_ids=[row.pk]);row.refresh_from_db()
        self.assertEqual(row.state,'ATTACHED');self.assertEqual(row.message_id,sent['id'])
        self.assertAlmostEqual((row.expires_at-Message.objects.get(pk=sent['id']).created_at).total_seconds(),14*86400,delta=1)
        served,handle=files.open_media(self.seller_request,row.pk);self.assertEqual(handle.read(3),b'\xff\xd8\xff');handle.close()
        self.assert_code(ErrorCode.DIRECT_MEDIA_UNAVAILABLE,self.send,attachment_ids=[row.pk])

    def test_staged_upload_is_owner_only_and_foreign_or_cross_conversation_cannot_attach(self):
        asset,_=self.upload()
        self.assert_code(ErrorCode.NOT_FOUND,files.open_media,self.seller_request,asset['id'])
        self.assert_code(ErrorCode.NOT_FOUND,files.open_media,SimpleNamespace(user=self.admin),asset['id'])
        self.assert_code(ErrorCode.DIRECT_MEDIA_UNAVAILABLE,self.send,self.seller,attachment_ids=[asset['id']])
        conversation,_=d.open_conversation(self.request,'STORE',self.other_store.pk,uuid.uuid4(),d.scope(self.buyer))
        self.assert_code(ErrorCode.DIRECT_MEDIA_UNAVAILABLE,d.send,self.request,conversation['id'],'Hi',uuid.uuid4(),d.scope(self.buyer),attachment_ids=[asset['id']])

    def test_upload_nonce_and_body_mismatch_dont_create_second_file(self):
        ref=uuid.uuid4();first,_=self.upload(reference=ref);second,changed=self.upload(reference=ref)
        self.assertFalse(changed);self.assertEqual(first['id'],second['id']);self.assertEqual(Attachment.objects.count(),1)
        self.assert_code(ErrorCode.CONFLICT,self.upload,image_bytes('blue'),ref)
        self.assertEqual(len(list(Path(self.directory.name).rglob('*.bin'))),1)

    def test_failed_database_insert_removes_published_file_and_does_not_leave_audit(self):
        before=Command.objects.count()
        with patch.object(Attachment.objects,'create',side_effect=RuntimeError('isolated-db-fault')):
            with self.assertRaises(RuntimeError):self.upload()
        self.assertEqual(list(Path(self.directory.name).rglob('*.bin')),[])
        self.assertEqual(Command.objects.count(),before)

    def test_bad_formats_spoofed_mime_and_pixel_limit_are_rejected(self):
        for content in (b'GIF89a'+b'0'*40,b'<svg></svg>',b'\x89PNG\r\n\x1a\nBAD',b'not-an-image'):
            self.assert_code(ErrorCode.VALIDATION_INVALID,self.upload,content)
        with patch.dict(settings.POLICY['direct_messaging'],{'image_max_pixels':100}):self.assert_code(ErrorCode.VALIDATION_INVALID,self.upload)
        self.assertEqual(Attachment.objects.count(),0)

    def test_delete_and_expiry_deny_access_before_physical_cleanup_and_retry_purge(self):
        asset,_=self.upload();sent,_=self.send(attachment_ids=[asset['id']]);row=Attachment.objects.get(pk=asset['id']);path=files.path_for(row.storage_key)
        Attachment.objects.filter(pk=row.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assert_code(ErrorCode.NOT_FOUND,files.open_media,self.request,row.pk)
        self.assertIsNone(d.messages(self.request,self.id)['items'][0]['attachments'][0]['url'])
        result=files.prune();self.assertEqual(result['purged'],1);self.assertFalse(path.exists())
        self.assertEqual(Message.objects.get(pk=sent['id']).body,'Is this item available?');self.assertEqual(files.prune()['purged'],0)

    def test_quota_drop_and_disabled_upload_cleanup(self):
        asset,_=self.upload();row=Attachment.objects.get(pk=asset['id']);path=files.path_for(row.storage_key)
        with patch.dict(settings.POLICY['direct_messaging'],{'uploads_per_hour':1}):self.assert_code(ErrorCode.RATE_LIMITED,self.upload)
        with patch.dict(settings.POLICY['direct_messaging'],{'uploads_enabled':False,'enabled':False}):
            d.drop_attachment(self.request,row.pk,uuid.uuid4(),d.scope(self.buyer));files.prune()
        self.assertFalse(path.exists())

    def test_http_upload_csrf_one_file_ranges_and_foreign_access(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.buyer)
        values={'conversationId':str(self.id),'clientReference':str(uuid.uuid4()),'accountScope':d.scope(self.buyer),'file':SimpleUploadedFile('name.png',image_bytes(),'image/png')}
        denied=client.post('/api/messages/uploads/',values);self.assertEqual(denied.status_code,403);self.assertEqual(Attachment.objects.count(),0)
        client.get('/auth/csrf/');token=client.cookies['csrftoken'].value
        values['file']=SimpleUploadedFile('name.png',image_bytes(),'image/png')
        uploaded=client.post('/api/messages/uploads/',values,HTTP_X_CSRFTOKEN=token)
        self.assertEqual(uploaded.status_code,200,uploaded.content);url=uploaded.json()['attachment']['url']
        response=client.get(url,HTTP_RANGE='bytes=0-2');self.assertEqual(response.status_code,206)
        self.assertEqual(b''.join(response.streaming_content),b'\xff\xd8\xff')
        head=client.head(url);self.assertEqual(head.status_code,200);self.assertEqual(head['Cache-Control'],'max-age=0, no-cache, no-store, must-revalidate, private')
        self.assertEqual(client.get(url,HTTP_RANGE='bytes=999999-').status_code,416)
        foreign=Client();foreign.force_login(self.admin);self.assertEqual(foreign.get(url).status_code,404)

    def test_symlink_and_traversal_objects_are_never_served(self):
        asset,_=self.upload();row=Attachment.objects.get(pk=asset['id']);path=files.path_for(row.storage_key)
        secret=Path(self.directory.name)/'not-media';secret.write_bytes(path.read_bytes());path.unlink();path.symlink_to(secret)
        self.assert_code(ErrorCode.NOT_FOUND,files.open_media,self.request,row.pk)
        for key in ('../outside','uploads/direct/../../outside','/tmp/outside'):
            self.assert_code(ErrorCode.DIRECT_MEDIA_UNAVAILABLE,files.path_for,key)
        self.assertTrue(secret.exists())


class RecoveryTests(Fixture,TestCase):
    def test_lost_upload_or_message_response_can_be_read_without_replaying(self):
        upload_ref=uuid.uuid4();asset,_=self.upload(reference=upload_ref)
        status=d.action_status(self.request,upload_ref)
        self.assertEqual(status['kind'],'UPLOAD');self.assertEqual(status['attachment']['id'],asset['id'])
        self.assertIsNone(d.action_status(self.seller_request,upload_ref))
        self.assertEqual(d.pending_uploads(self.request,self.id)['total_count'],1)
        self.assertEqual(d.pending_uploads(self.seller_request,self.id)['total_count'],0)
        ref=uuid.uuid4();message,_=self.send(client_reference=ref,attachment_ids=[asset['id']])
        before=Command.objects.count();status=d.action_status(self.request,ref)
        self.assertEqual(status['message']['id'],message['id']);self.assertEqual(Command.objects.count(),before)
        self.assertEqual(d.pending_uploads(self.request,self.id)['items'],[])

    def test_session_revoked_while_processing_file_cannot_publish(self):
        original=files.normalize
        def revoked(*args,**kwargs):
            result=original(*args,**kwargs)
            User.objects.filter(pk=self.buyer.pk).update(session_version=self.buyer.session_version+1)
            return result
        with patch.object(files,'normalize',side_effect=revoked):self.assert_code(ErrorCode.AUTH_REQUIRED,self.upload)
        self.assertEqual(Attachment.objects.count(),0);self.assertEqual(list(Path(self.directory.name).rglob('*.bin')),[])

    def test_outbox_failure_rolls_back_attachment_claim_and_send_time(self):
        asset,_=self.upload();row=Attachment.objects.get(pk=asset['id']);expiry=row.expires_at
        with patch('apps.notifications.services.emit',side_effect=RuntimeError('isolated-outbox-fault')):
            with self.assertRaises(RuntimeError):self.send(attachment_ids=[asset['id']])
        row.refresh_from_db();self.assertEqual(row.state,'READY');self.assertIsNone(row.message_id);self.assertEqual(row.expires_at,expiry)
        self.assertTrue(files.path_for(row.storage_key).exists());self.assertEqual(Message.objects.count(),0)

    def test_comment_source_visibility_and_existing_bilateral_blocks(self):
        from apps.catalog.models import ManagedProduct
        from .models import ProductComment,CommentAuthorBlock
        product=ManagedProduct.objects.create(store=self.store,saleor_id='public-product',name='Collector card',slug='collector-card',sku='CARD-1',product_type_id='type',price='100',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        comment=ProductComment.objects.create(product=product,author=self.buyer,client_reference=uuid.uuid4(),body='Looking for this item',status='PUBLISHED')
        with patch('apps.conversations.services.visible_product',return_value=product):
            view,_=d.open_conversation(self.seller_request,'COMMENT',comment.pk,uuid.uuid4(),d.scope(self.seller));self.assertEqual(view['id'],self.id)
            ProductComment.objects.filter(pk=comment.pk).update(status='HIDDEN')
            self.assert_code(ErrorCode.NOT_FOUND,d.open_conversation,self.seller_request,'COMMENT',comment.pk,uuid.uuid4(),d.scope(self.seller))
        CommentAuthorBlock.objects.create(owner=self.buyer,target=self.seller,source_comment_id_snapshot=comment.pk,client_reference=uuid.uuid4())
        self.assertFalse(d.detail(self.seller_request,self.id)['can_send']);self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,self.send)

    def test_recipient_notification_preference_is_honored(self):
        from apps.notifications.services import recipients
        NotificationPreference.objects.create(user=self.seller,category='MESSAGES',enabled=False)
        self.send();event=NotificationEvent.objects.get(kind='DIRECT_MESSAGE')
        self.assertFalse(recipients(event).filter(pk=self.seller.pk).exists())

    def test_real_video_is_remuxed_and_duration_codec_and_missing_tool_are_handled(self):
        import subprocess
        video=Path(self.directory.name)/'input.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:s=64x48:d=1','-c:v','libx264','-pix_fmt','yuv420p','-metadata','title=Do not retain this private title','-y',str(video)],check=True,capture_output=True)
        content=video.read_bytes()
        asset,_=files.upload(self.request,self.id,uuid.uuid4(),d.scope(self.buyer),SimpleUploadedFile('personal-title.mp4',content,'video/mp4'))
        row=Attachment.objects.get(pk=asset['id']);self.assertEqual(row.content_type,'video/mp4');self.assertGreater(row.duration,0)
        self.assertNotIn(b'Do not retain this private title',files.path_for(row.storage_key).read_bytes())
        with patch.dict(settings.POLICY['direct_messaging'],{'video_max_seconds':0}):
            self.assert_code(ErrorCode.VALIDATION_INVALID,files.upload,self.request,self.id,uuid.uuid4(),d.scope(self.buyer),SimpleUploadedFile('clip.mp4',content))
        with patch('apps.conversations.direct_files.subprocess.run',side_effect=FileNotFoundError):
            self.assert_code(ErrorCode.PROVIDER_UNAVAILABLE,files.upload,self.request,self.id,uuid.uuid4(),d.scope(self.buyer),SimpleUploadedFile('clip.mp4',content))

    def test_expired_orphan_sweep_ignores_datasets_and_referenced_files(self):
        self.upload();directory=files.folder('uploads/direct');orphan=directory/(uuid.uuid4().hex+'.bin');orphan.write_bytes(b'orphan')
        unrelated=directory/'cardList_en.json';unrelated.write_text('{}')
        old=(timezone.now()-timedelta(days=2)).timestamp();os.utime(orphan,(old,old))
        result=files.prune();self.assertEqual(result['orphans'],1);self.assertTrue(unrelated.exists())
        self.assertEqual(Attachment.objects.count(),1);self.assertEqual(len(list(directory.glob('*.bin'))),1)

    def test_fuzcake_files_use_separate_namespace_and_media_expiry_is_frozen(self):
        with self.settings(FUZCAKE_ENABLED=True):asset,_=self.upload()
        row=Attachment.objects.get(pk=asset['id']);self.assertTrue(row.storage_key.startswith('fuzcake/uploads/direct/'))
        self.send(attachment_ids=[row.pk]);row.refresh_from_db();expiry=row.expires_at
        with self.settings(EXPERIENCE={**settings.EXPERIENCE,'MESSAGE_MEDIA_RETENTION_DAYS':30}):
            d.change_message(self.request,row.message_id,1,uuid.uuid4(),d.scope(self.buyer),'EDIT','Updated text')
        row.refresh_from_db();self.assertEqual(row.expires_at,expiry)


@skipUnless(connection.vendor=='postgresql','PostgreSQL row locks and schema migrations are required.')
class ConcurrencyTests(Fixture,TransactionTestCase):
    def race(self,*functions):
        import threading
        barrier=threading.Barrier(len(functions))
        def run(function):
            connections.close_all()
            try:
                barrier.wait(timeout=10)
                try:return ('OK',function())
                except DomainError as error:return (error.code,None)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(functions)) as pool:return list(pool.map(run,functions))

    def test_concurrent_same_nonce_send_has_one_message_and_notification(self):
        ref=uuid.uuid4();results=self.race(lambda:self.send(client_reference=ref),lambda:self.send(client_reference=ref))
        self.assertTrue(all(r[0]=='OK' for r in results),results);self.assertEqual(Message.objects.count(),1)
        self.assertEqual(NotificationEvent.objects.filter(kind='DIRECT_MESSAGE').count(),1)
        self.assertEqual(sum(r[1][1] for r in results),1)

    def test_two_editors_with_one_revision_cannot_overwrite_each_other(self):
        message,_=self.send()
        results=self.race(*(lambda body=body:d.change_message(self.request,message['id'],1,uuid.uuid4(),d.scope(self.buyer),'EDIT',body) for body in ('First correction','Second correction')))
        self.assertEqual(sorted(str(r[0]) for r in results),sorted(['OK',str(ErrorCode.CONFLICT)]))
        self.assertEqual(Message.objects.get().revision,2)

    def test_one_upload_cannot_be_claimed_by_two_messages(self):
        asset,_=self.upload();results=self.race(lambda:self.send(body='First',attachment_ids=[asset['id']]),lambda:self.send(body='Second',attachment_ids=[asset['id']]))
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(Message.objects.count(),1)
        row=Attachment.objects.get();self.assertEqual(row.state,'ATTACHED');self.assertEqual(row.message_id,Message.objects.get().pk)

    def test_block_and_send_serialize_and_no_message_is_added_after_block(self):
        revision=d.detail(self.seller_request,self.id)['revision']
        results=self.race(lambda:self.send(),lambda:d.state(self.seller_request,self.id,'BLOCK',uuid.uuid4(),d.scope(self.seller),expected_revision=revision))
        if results[1][0]==ErrorCode.CONFLICT:
            current=d.detail(self.seller_request,self.id)
            d.state(self.seller_request,self.id,'BLOCK',uuid.uuid4(),d.scope(self.seller),expected_revision=current['revision'])
        block=Command.objects.filter(conversation_id=self.id,kind='BLOCK').get()
        self.assertFalse(Command.objects.filter(conversation_id=self.id,kind='SEND',revision__gt=block.revision).exists())
        self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,self.send)

    def test_publication_lease_spans_real_database_commit(self):
        import fcntl
        original=Attachment.objects.create
        seen=[]
        def create(**values):
            asset=original(**values)
            def observe():
                connections.close_all()
                try:
                    fd=os.open(files.root()/'.direct-publication.lock',os.O_RDWR)
                    try:
                        with self.assertRaises(BlockingIOError):fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    finally:os.close(fd)
                    return Attachment.objects.filter(pk=asset.pk).exists()
                finally:connections.close_all()
            with ThreadPoolExecutor(max_workers=1) as pool:seen.append(pool.submit(observe).result(timeout=10))
            return asset
        with patch.object(Attachment.objects,'create',side_effect=create):self.upload()
        self.assertEqual(seen,[False]);self.assertEqual(Attachment.objects.count(),1)
        with files.publication_lock():pass


@skipUnless(connection.vendor=='postgresql','PostgreSQL migration preservation is required.')
class MigrationTests(TransactionTestCase):
    def test_upgrade_keeps_legacy_comments_and_reverse_guard_keeps_private_history(self):
        from django.db.migrations.executor import MigrationExecutor
        from apps.catalog.models import ManagedProduct
        before=[('conversations','0002_commentauthorblock')]
        after=[('conversations','0003_directconversation_directmessage_directcommand_and_more')]
        executor=MigrationExecutor(connection)
        try:
            executor.migrate(before)
            user=User.objects.create_user('legacy_alex','alex@legacy.test','isolated',display_name='Alex Morgan')
            seller=User.objects.create_user('legacy_avery','avery@legacy.test','isolated',display_name='Avery Hayes',role='SELLER')
            store=Store.objects.create(owner=seller,name='Legacy Collectibles',slug='legacy-collectibles')
            product=ManagedProduct.objects.create(store=store,name='Collector card',slug='legacy-card',sku='LEGACY-CARD',product_type_id='type',price='100',created_by=seller,updated_by=seller)
            old=executor.loader.project_state(before).apps.get_model('conversations','ProductComment')
            comment=old.objects.create(product_id=product.pk,author_id=user.pk,client_reference=uuid.uuid4(),body='Keep the existing comment.',status='PUBLISHED')
            executor=MigrationExecutor(connection);executor.migrate(after)
            from .models import ProductComment
            self.assertEqual(ProductComment.objects.get(pk=comment.pk).body,'Keep the existing comment.')
            self.assertEqual(Conversation.objects.count(),0);self.assertEqual(Attachment.objects.count(),0)
            Conversation.objects.create(low_id=min(user.pk,seller.pk),high_id=max(user.pk,seller.pk))
            with self.assertRaisesRegex(RuntimeError,'Private conversation history'):
                MigrationExecutor(connection).migrate(before)
            self.assertEqual(Conversation.objects.count(),1)
        finally:MigrationExecutor(connection).migrate(after)


class PolicyTests(SimpleTestCase):
    def test_direct_policy_rejects_unknown_invalid_and_excessive_limits(self):
        from apps.core.policy import load_policy
        for key,value in [('PAGE_SIZE','101'),('BODY_MAX_LENGTH','10001'),('STAGING_HOURS','169'),('VIDEO_MAX_SECONDS','3601'),('ENABLED','wrong'),('MAX_ATTACHMENTS','0')]:
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_DIRECT_MESSAGING_'+key:value}):
                from django.core.exceptions import ImproperlyConfigured
                with self.assertRaises(ImproperlyConfigured):load_policy()


class MaintenanceTests(Fixture,TestCase):
    def test_sweep_rotates_past_referenced_objects_without_starving_orphans(self):
        asset,_=self.upload();directory=files.folder('uploads/direct')
        orphan=directory/('f'*32+'.bin');orphan.write_bytes(b'old orphan')
        old=(timezone.now()-timedelta(days=2)).timestamp();os.utime(orphan,(old,old))
        with patch.dict(settings.POLICY['direct_messaging'],{'cleanup_batch_size':1}):
            for _ in range(5):files.prune()
        self.assertFalse(orphan.exists());self.assertTrue(files.path_for(Attachment.objects.get(pk=asset['id']).storage_key).exists())

    def test_expired_processing_directory_is_removed_only_when_lease_is_free(self):
        import fcntl
        directory=files.folder('uploads/direct');stage=directory/'.incoming-orphan';stage.mkdir();(stage/'source').write_bytes(b'private source')
        lease=stage/'lease';lease.write_bytes(b'');old=(timezone.now()-timedelta(days=2)).timestamp();os.utime(stage,(old,old))
        with lease.open('rb') as handle:
            fcntl.flock(handle.fileno(),fcntl.LOCK_EX)
            files.prune();self.assertTrue(stage.exists())
        for _ in range(3):files.prune()
        self.assertFalse(stage.exists())

    def test_failed_unlink_keeps_retryable_metadata_and_does_not_claim_purge(self):
        asset,_=self.upload();row=Attachment.objects.get(pk=asset['id']);path=files.path_for(row.storage_key)
        Attachment.objects.filter(pk=row.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        real=Path.unlink
        def fail(p,*args,**kwargs):
            if p==path:raise PermissionError('isolated-delete-failure')
            return real(p,*args,**kwargs)
        with patch.object(Path,'unlink',fail):result=files.prune()
        self.assertEqual(result['purged'],0);self.assertEqual(result['failed'],1);row.refresh_from_db();self.assertIsNone(row.purged_at)
        self.assert_code(ErrorCode.NOT_FOUND,files.open_media,self.request,row.pk)
        self.assertEqual(files.prune()['purged'],1)

    def test_http_stream_limit_multiple_files_and_unknown_fields_are_rejected(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.buyer);client.get('/auth/csrf/');token=client.cookies['csrftoken'].value
        base={'conversationId':str(self.id),'clientReference':str(uuid.uuid4()),'accountScope':d.scope(self.buyer)}
        for extra in ({'file':[SimpleUploadedFile('one.png',image_bytes()),SimpleUploadedFile('two.png',image_bytes())]}, {'file':SimpleUploadedFile('one.png',image_bytes()),'ownerId':self.admin.pk}):
            response=client.post('/api/messages/uploads/',{**base,**extra},HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code,400,response.content)
        with self.settings(EXPERIENCE={**settings.EXPERIENCE,'MEDIA_MAX_FILE_SIZE_MB':1}):
            response=client.post('/api/messages/uploads/',{**base,'file':SimpleUploadedFile('too-large.png',b'x'*(1024*1024+1))},HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code,400,response.content)
        self.assertEqual(Attachment.objects.count(),0)

    def test_uploaded_webm_is_supported_with_actual_tools(self):
        import subprocess
        path=Path(self.directory.name)/'clip.webm'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:s=64x48:d=1','-c:v','libvpx','-deadline','realtime','-y',str(path)],check=True,capture_output=True)
        asset,_=files.upload(self.request,self.id,uuid.uuid4(),d.scope(self.buyer),SimpleUploadedFile('clip.webm',path.read_bytes(),'video/webm'))
        self.assertEqual(asset['content_type'],'video/webm');self.assertGreater(asset['duration'],0)


class FinalBoundaryTests(Fixture,TestCase):
    def test_contact_role_changed_during_source_read_is_checked_again(self):
        original=d.contact
        def changed(*args,**kwargs):
            result=original(*args,**kwargs)
            User.objects.filter(pk=self.other.pk).update(role='CUSTOMER')
            return result
        with patch.object(d,'contact',side_effect=changed):
            self.assert_code(ErrorCode.DIRECT_CONTACT_UNAVAILABLE,d.open_conversation,self.request,'STORE',self.other_store.pk,uuid.uuid4(),d.scope(self.buyer))
        self.assertEqual(Conversation.objects.count(),1)

    def test_cursor_treats_null_omitted_and_empty_search_consistently(self):
        d.open_conversation(self.request,'STORE',self.other_store.pk,uuid.uuid4(),d.scope(self.buyer));self.send()
        page=d.inbox(self.request,first=1)
        next_page=d.inbox(self.request,first=1,before_id=page['end_id'],search='',unread_only=None)
        self.assertEqual(len(next_page['items']),1)

    def test_action_specific_inputs_are_not_silently_ignored(self):
        sent,_=self.send()
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.change_message,self.request,sent['id'],1,uuid.uuid4(),d.scope(self.buyer),'DELETE','ignored body')
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.state,self.request,self.id,'READ',uuid.uuid4(),d.scope(self.buyer),through_message_id=sent['id'],expected_revision=1)
        self.assert_code(ErrorCode.VALIDATION_INVALID,d.state,self.request,self.id,'BLOCK',uuid.uuid4(),d.scope(self.buyer),through_message_id=sent['id'],expected_revision=1)
