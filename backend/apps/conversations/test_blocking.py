# SPDX-License-Identifier: AGPL-3.0-only
"""Private preferences, bilateral interaction guards and retained retry lifecycle."""
import copy
import io
import os
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import RateBucket, User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import services, blocking as b, tests as fixture
from .models import ProductComment, CommentAuthorBlock as Block, CommentModerationEvent


class CommentBlockingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.ProductCommentTests.setUpTestData.__func__(cls)

    def setUp(self):
        policy=copy.deepcopy(settings.POLICY)
        policy['comments'].update(enabled=True,moderation_required=False)
        policy['comment_blocking']['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.remote=self.enterContext(patch('apps.catalog.schema.saleor_query',side_effect=lambda query,values: {
            'product':{'id':values['id'],'name':'Card','slug':'card','variants':[],'media':[]}}))

    def info(self,user=None):
        return SimpleNamespace(context=SimpleNamespace(user=user or self.buyer))

    def root(self,author=None,product=None,**changes):
        values=dict(author=author or self.other,product=product or self.product,body='Public product question.',
            status='PUBLISHED',client_reference=uuid.uuid4())
        values.update(changes)
        return ProductComment.objects.create(**values)

    def block(self,source,user=None,nonce=None):
        return b.block(self.info(user),source.pk,nonce or uuid.uuid4())

    def post(self,user=None,parent=None,product=None,nonce=None):
        return services.post(self.info(user),(product or self.product).saleor_id,'A new product discussion post.',nonce or uuid.uuid4(),parent.pk if parent else None)

    def error(self,code,fn,*args,**kwargs):
        with self.assertRaises(DomainError) as caught:fn(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)

    def api(self,query,variables=None,user=None,anonymous=False,csrf=False):
        client=Client(enforce_csrf_checks=csrf)
        if not anonymous:client.force_login(user or self.buyer)
        return client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json')

    def public(self,user=None,parent=None,first=20,after=None,anonymous=False):
        query='query($p:ID,$n:Int,$a:ID){productComments(productId:"saleor-product",parentId:$p,first:$n,afterId:$a){comments{id body authorLabel} hasNextPage endId}}'
        return self.api(query,dict(p=str(parent.pk) if parent else None,n=first,a=str(after) if after else None),user,anonymous).json()

    def test_explicit_block_private_projection_does_not_moderate_or_suspend(self):
        source=self.root();before=ProductComment.objects.values().get()
        row,changed=self.block(source)
        self.assertTrue(changed);self.assertEqual(row['status'],'ACTIVE');self.assertEqual(row['revision'],1)
        self.assertEqual(row['scope'],'PRODUCT_COMMENTS');self.assertFalse(row['is_account_suspension'])
        for key in ('owner_id','target_id','email','phone_number','client_reference','body'):
            self.assertNotIn(key,row)
        self.assertEqual(before,ProductComment.objects.values().get())
        self.assertTrue(User.objects.get(pk=self.other.pk).is_active)
        self.assertEqual(CommentModerationEvent.objects.count(),0)

    def test_outbound_blocks_hide_target_comments_across_products(self):
        source=self.root();second=self.root(product=self.second)
        own=self.root(author=self.buyer);self.block(source)
        result=self.public()['data']['productComments']['comments']
        self.assertEqual([r['id'] for r in result],[str(own.pk)])
        rows=b.visible_to(self.info().context,ProductComment.objects.all())
        self.assertFalse(rows.filter(pk=second.pk).exists())

    def test_incoming_blocks_do_not_change_peer_or_anonymous_public_view(self):
        source=self.root();own=self.root(author=self.buyer);self.block(source)
        for user,anonymous in ((self.other,False),(None,True)):
            values=self.public(user=user,anonymous=anonymous)['data']['productComments']['comments']
            self.assertEqual({r['id'] for r in values},{str(source.pk),str(own.pk)})
        self.assertEqual(b.listing(self.info(self.other).context)['items'],[])

    def test_hidden_parent_cannot_be_used_to_read_orphan_replies(self):
        root=self.root();self.root(author=self.seller,parent=root);self.block(root)
        out=self.public(parent=root)
        self.assertEqual(out['errors'][0]['extensions']['code'],'NOT_FOUND')
        self.assertEqual(len(self.public(parent=root,anonymous=True)['data']['productComments']['comments']),1)

    def test_blocking_seller_hides_replies_but_preserves_own_root(self):
        root=self.root(author=self.buyer);reply=self.root(author=self.seller,parent=root)
        self.block(reply)
        self.assertEqual(self.public(parent=root)['data']['productComments']['comments'],[])
        self.assertEqual(self.public()['data']['productComments']['comments'][0]['id'],str(root.pk))
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post)

    def test_seller_block_prevents_new_buyer_root_on_their_products(self):
        source=self.root(author=self.buyer);self.block(source,user=self.seller)
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post)
        self.assertTrue(self.post(product=self.second)[1])

    def test_reply_guard_is_bilateral_even_if_incoming_root_still_visible(self):
        root=self.root(author=self.buyer);seller_source=self.root(author=self.seller)
        self.block(seller_source)
        self.assertTrue(self.public(user=self.seller)['data']['productComments']['comments'])
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post,user=self.seller,parent=root)
        blocked=Block.objects.get();b.withdraw(self.info().context,blocked.pk,1)
        self.block(root,user=self.seller)
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post,user=self.seller,parent=root)

    def test_other_store_and_unrelated_participants_remain_available(self):
        source=self.root();self.block(source)
        root=self.root(author=self.buyer)
        self.assertTrue(self.post(user=self.seller,parent=root)[1])
        self.assertTrue(self.post()[1])
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post,product=self.second)

    def test_owner_history_moderator_view_and_author_removal_ignore_personal_filters(self):
        root=self.root(author=self.buyer);self.block(root,user=self.seller)
        self.assertEqual(self.public(user=self.seller)['data']['productComments']['comments'],[])
        own=self.api('{myProductComments{comments{id}}}').json()['data']['myProductComments']['comments']
        self.assertEqual(own,[{'id':str(root.pk)}])
        admin=self.api('{adminProductComments{comments{id}}}',user=self.admin).json()['data']['adminProductComments']['comments']
        self.assertEqual(admin,[{'id':str(root.pk)}])
        self.assertTrue(services.remove(self.info().context,root.pk,1)[1])
        self.assertEqual(Block.objects.get().status,'ACTIVE')

    def test_admin_cannot_read_or_withdraw_another_users_preference(self):
        row,_=self.block(self.root())
        self.assertEqual(b.listing(self.info(self.admin).context)['items'],[])
        self.error(ErrorCode.NOT_FOUND,b.withdraw,self.info(self.admin).context,row['id'],1)
        self.error(ErrorCode.NOT_FOUND,b.withdraw,self.info(self.other).context,row['id'],1)

    def test_self_block_and_nonpublic_sources_rejected(self):
        own=self.root(author=self.buyer)
        self.error(ErrorCode.VALIDATION_INVALID,self.block,own)
        for status in ('PENDING','HIDDEN','DELETED'):
            source=self.root(status=status,body='' if status=='DELETED' else 'Nonpublic text.')
            self.error(ErrorCode.NOT_FOUND,self.block,source)
        parent=self.root(status='HIDDEN');reply=self.root(author=self.seller,parent=parent)
        self.error(ErrorCode.NOT_FOUND,self.block,reply)
        self.assertEqual(Block.objects.count(),0)

    def test_anonymous_saleor_visibility_and_store_guard_remain_required(self):
        source=self.root()
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):
            self.error(ErrorCode.COMMENT_PRODUCT_UNAVAILABLE,self.block,source)
        with patch('apps.catalog.schema.saleor_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,self.block,source)
        self.store.is_suspended=True;self.store.save()
        self.error(ErrorCode.COMMENT_PRODUCT_UNAVAILABLE,self.block,source)
        self.assertEqual(Block.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)

    def test_nonce_retry_survives_hidden_source_and_disabled_gates_without_upstream(self):
        source=self.root();nonce=uuid.uuid4();row,_=self.block(source,nonce=nonce)
        source.status='HIDDEN';source.save()
        settings.POLICY['comment_blocking']['enabled']=False;settings.POLICY['comments']['enabled']=False
        self.remote.reset_mock()
        same,changed=self.block(source,nonce=nonce)
        self.assertFalse(changed);self.assertEqual(row['id'],same['id']);self.remote.assert_not_called()

    def test_nonce_payload_conflict_and_active_pair_duplicate(self):
        one=self.root();two=self.root();nonce=uuid.uuid4();self.block(one,nonce=nonce)
        self.error(ErrorCode.CONFLICT,self.block,two,nonce=nonce)
        self.error(ErrorCode.CONFLICT,self.block,two)
        self.assertEqual(Block.objects.count(),1)
        self.assertEqual(RateBucket.objects.get().count,1)

    def test_withdraw_is_terminal_idempotent_and_never_reactivated_by_old_nonce(self):
        source=self.root();nonce=uuid.uuid4();row,_=self.block(source,nonce=nonce)
        out,changed=b.withdraw(self.info().context,row['id'],1)
        self.assertTrue(changed);self.assertEqual(out['status'],'WITHDRAWN')
        for revision in (1,2):self.assertFalse(b.withdraw(self.info().context,row['id'],revision)[1])
        same,changed=self.block(source,nonce=nonce)
        self.assertFalse(changed);self.assertEqual(same['status'],'WITHDRAWN')
        fresh,changed=self.block(source)
        self.assertTrue(changed);self.assertNotEqual(fresh['id'],row['id'])
        # A late retry against the old row cannot remove the new block.
        b.withdraw(self.info().context,row['id'],1)
        self.assertEqual(Block.objects.filter(status='ACTIVE').count(),1)

    def test_withdraw_revision_validation(self):
        row,_=self.block(self.root())
        for value in (0,-1,True):self.error(ErrorCode.VALIDATION_INVALID,b.withdraw,self.info().context,row['id'],value)
        self.error(ErrorCode.CONFLICT,b.withdraw,self.info().context,row['id'],2)
        b.withdraw(self.info().context,row['id'],1)
        self.error(ErrorCode.CONFLICT,b.withdraw,self.info().context,row['id'],3)

    def test_creation_gate_does_not_disable_enforcement_listing_or_unblocking(self):
        source=self.root(author=self.buyer);row,_=self.block(source,user=self.seller)
        settings.POLICY['comment_blocking']['enabled']=False
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post)
        self.assertEqual(self.public(user=self.seller)['data']['productComments']['comments'],[])
        self.assertTrue(b.listing(self.info(self.seller).context)['items'])
        self.error(ErrorCode.FEATURE_DISABLED,self.block,self.root(author=self.seller))
        settings.POLICY['comments']['enabled']=False;self.remote.reset_mock()
        self.assertTrue(b.withdraw(self.info(self.seller).context,row['id'],1)[1]);self.remote.assert_not_called()

    def test_post_retry_returns_own_prior_record_without_creating_interaction(self):
        nonce=uuid.uuid4();root,_=self.post(nonce=nonce)
        self.block(root,user=self.seller)
        self.remote.reset_mock()
        same,changed=self.post(nonce=nonce)
        self.assertFalse(changed);self.assertEqual(root.pk,same.pk);self.remote.assert_not_called()
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post)
        self.assertEqual(ProductComment.objects.count(),1)

    def test_blocked_new_post_does_not_consume_post_budget(self):
        source=self.root(author=self.buyer);self.block(source,user=self.seller)
        before=list(RateBucket.objects.values())
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post)
        self.assertEqual(before,list(RateBucket.objects.values()))

    def test_rate_window_counts_only_new_committed_blocks(self):
        settings.POLICY['comment_blocking']['blocks_per_window']=1
        first=self.root();second=self.root(author=self.seller);nonce=uuid.uuid4()
        self.block(first,nonce=nonce);self.block(first,nonce=nonce)
        self.error(ErrorCode.RATE_LIMITED,self.block,second)
        self.assertEqual(Block.objects.count(),1)
        RateBucket.objects.update(resets_at=timezone.now()-timedelta(seconds=1))
        self.assertTrue(self.block(second)[1]);self.assertEqual(RateBucket.objects.get().count,1)

    def test_active_and_retained_caps_never_prevent_withdrawal(self):
        settings.POLICY['comment_blocking'].update(max_active=1,max_retained=1)
        source=self.root();row,_=self.block(source)
        self.error(ErrorCode.COMMENT_BLOCK_LIMIT,self.block,self.root(author=self.seller))
        self.assertTrue(b.withdraw(self.info().context,row['id'],1)[1])
        self.error(ErrorCode.COMMENT_BLOCK_LIMIT,self.block,source)
        Block.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(b.prune(),1);self.assertTrue(self.block(source)[1])

    def test_active_preferences_never_auto_expire(self):
        source=self.root();row,_=self.block(source)
        Block.objects.update(created_at=timezone.now()-timedelta(days=1000))
        self.assertEqual(b.prune(),0)
        self.assertFalse(b.visible_to(self.info().context,ProductComment.objects.all()).exists())
        self.assertEqual(b.listing(self.info().context)['items'][0]['id'],row['id'])

    def test_logical_expiry_and_cleanup_keep_comments_and_active_rows(self):
        source=self.root();nonce=uuid.uuid4();row,_=self.block(source,nonce=nonce)
        b.withdraw(self.info().context,row['id'],1)
        Block.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.error(ErrorCode.COMMENT_BLOCK_EXPIRED,self.block,source,nonce=nonce)
        self.error(ErrorCode.COMMENT_BLOCK_EXPIRED,b.withdraw,self.info().context,row['id'],1)
        self.assertEqual(b.listing(self.info().context,include_withdrawn=True)['items'],[])
        active,_=self.block(source)
        self.assertEqual(b.prune(),1)
        self.assertEqual(Block.objects.get().pk,active['id'])
        self.assertTrue(ProductComment.objects.filter(pk=source.pk).exists())
        self.assertEqual(b.prune(),0)

    def test_bounded_cleanup_and_disabled_command(self):
        source=self.root()
        for _ in range(2):
            row,_=self.block(source);b.withdraw(self.info().context,row['id'],1)
        Block.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        settings.POLICY['comment_blocking'].update(cleanup_batch_size=1,enabled=False)
        output=io.StringIO();call_command('prune_withdrawn_comment_blocks',stdout=output)
        self.assertIn('removed: 1',output.getvalue());self.assertEqual(Block.objects.count(),1)
        self.assertEqual(b.prune(),1)

    def test_create_failure_rolls_back_rate_budget(self):
        source=self.root()
        with patch.object(Block.objects,'create',side_effect=RuntimeError('Simulated save failure')):
            with self.assertRaises(RuntimeError):self.block(source)
        self.assertEqual(RateBucket.objects.count(),0);self.assertEqual(Block.objects.count(),0)

    def test_withdraw_failure_rolls_back_all_lifecycle_fields(self):
        row,_=self.block(self.root());original=Block.save
        def fail(instance,*args,**kwargs):
            original(instance,*args,**kwargs)
            raise RuntimeError('Simulated commit failure')
        with patch.object(Block,'save',fail):
            with self.assertRaises(RuntimeError):b.withdraw(self.info().context,row['id'],1)
        saved=Block.objects.get();self.assertEqual(saved.status,'ACTIVE');self.assertIsNone(saved.expires_at)

    def test_database_constraints_active_pair_self_and_lifecycle(self):
        source=self.root();self.block(source)
        for owner,target in ((self.buyer,self.other),(self.seller,self.seller)):
            with self.assertRaises(IntegrityError),transaction.atomic():
                Block.objects.create(owner=owner,target=target,source_comment=source,source_comment_id_snapshot=source.pk,client_reference=uuid.uuid4())
        with self.assertRaises(IntegrityError),transaction.atomic():
            Block.objects.update(status='WITHDRAWN')

    def test_auth_invalid_ids_and_inactive_accounts(self):
        source=self.root()
        self.error(ErrorCode.AUTH_REQUIRED,b.block,self.info(AnonymousUser()),source.pk,uuid.uuid4())
        self.error(ErrorCode.VALIDATION_INVALID,b.block,self.info(),'bad',uuid.uuid4())
        self.error(ErrorCode.VALIDATION_INVALID,b.block,self.info(),source.pk,'bad')
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.block,source)
        self.error(ErrorCode.AUTH_REQUIRED,b.listing,self.info().context)

    def test_source_deletion_and_moderation_do_not_clear_existing_preference(self):
        source=self.root();self.block(source)
        services.remove(self.info(self.other).context,source.pk,1)
        another=self.root()
        self.assertFalse(b.visible_to(self.info().context,ProductComment.objects.filter(pk=another.pk)).exists())
        self.assertEqual(Block.objects.get().status,'ACTIVE')

    def test_participant_locks_include_actor_owner_and_parent_author(self):
        parent=self.root()
        with transaction.atomic(),patch('apps.conversations.blocking.lock_users',wraps=b.lock_users) as locks:
            ids=b.lock_post_participants(self.seller,self.product.saleor_id,parent.pk)
        self.assertEqual(ids,{self.seller.pk,self.other.pk})
        self.assertEqual(set(locks.call_args.args[0]),ids)
        with transaction.atomic():
            self.assertEqual(b.lock_post_participants(self.buyer,self.product.saleor_id,None),{self.buyer.pk,self.seller.pk})

    def test_pagination_filters_before_slicing_and_private_list_keyset(self):
        hidden=self.root();one=self.root(author=self.buyer);self.root();two=self.root(author=self.seller)
        row,_=self.block(hidden)
        first=self.public(first=1)['data']['productComments'];self.assertTrue(first['hasNextPage'])
        self.assertEqual(first['comments'][0]['id'],str(one.pk))
        second=self.public(first=1,after=first['endId'])['data']['productComments']
        self.assertFalse(second['hasNextPage']);self.assertEqual(second['comments'][0]['id'],str(two.pk))
        b.withdraw(self.info().context,row['id'],1);self.block(hidden)
        settings.POLICY['comment_blocking']['page_size']=1
        page=b.listing(self.info().context,include_withdrawn=True);self.assertTrue(page['has_next_page'])
        self.assertFalse(b.listing(self.info().context,before_id=page['end_id'],include_withdrawn=True)['has_next_page'])
        self.error(ErrorCode.VALIDATION_INVALID,b.listing,self.info().context,include_withdrawn=None)

    def test_reads_do_not_extend_retention_or_record_activity(self):
        source=self.root();row,_=self.block(source);row,_=b.withdraw(self.info().context,row['id'],1)
        deadline=row['expires_at'];settings.POLICY['comment_blocking']['withdrawn_retention_days']=1
        before=list(Block.objects.values());b.listing(self.info().context,include_withdrawn=True);self.public()
        self.assertEqual(before,list(Block.objects.values()))
        self.assertEqual(b.withdraw(self.info().context,row['id'],1)[0]['expires_at'],deadline)

    def test_graphql_block_unblock_private_fields_and_csrf(self):
        source=self.root()
        query='mutation($c:ID!,$r:UUID!){blockProductCommentAuthor(commentId:$c,clientReference:$r){ok changed block{id status revision sourceCommentId authorLabel scope isAccountSuspension} errors{code}}}'
        values=dict(c=str(source.pk),r=str(uuid.uuid4()))
        self.assertEqual(self.api(query,values,csrf=True).status_code,403)
        value=self.api(query,values).json()['data']['blockProductCommentAuthor'];self.assertTrue(value['ok'])
        id=value['block']['id']
        query='mutation($id:ID!){unblockProductCommentAuthor(id:$id,expectedRevision:1){ok changed block{status revision} errors{code}}}'
        self.assertEqual(self.api(query,dict(id=id),user=self.admin).json()['data']['unblockProductCommentAuthor']['errors'][0]['code'],'NOT_FOUND')
        self.assertTrue(self.api(query,dict(id=id)).json()['data']['unblockProductCommentAuthor']['ok'])
        self.assertEqual(self.api('{myProductCommentBlocks{items{id}}}').json()['data']['myProductCommentBlocks']['items'],[])
        self.assertEqual(len(self.api('{myProductCommentBlocks(includeWithdrawn:true){items{id}}}').json()['data']['myProductCommentBlocks']['items']),1)
        invalid=self.api('{myProductCommentBlocks{items{targetId ownerId}}}').json()
        self.assertIn('errors',invalid)
        config=self.api('{publicConfig{commentBlocking{enabled existingBlocksEnforced maxActive}}}').json()['data']['publicConfig']['commentBlocking']
        self.assertEqual(config,dict(enabled=True,existingBlocksEnforced=True,maxActive=100))

    def test_policy_bounds(self):
        for key,value in [('PAGE_SIZE','0'),('MAX_ACTIVE','1001'),('MAX_RETAINED','1'),('WINDOW_SECONDS','86401'),('WITHDRAWN_RETENTION_DAYS','366')]:
            with patch.dict(os.environ,{'POLICY_COMMENT_BLOCKING_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def test_withdrawing_one_side_of_mutual_blocks_does_not_clear_the_other(self):
        other_source=self.root();own_source=self.root(author=self.buyer)
        first,_=self.block(other_source);second,_=self.block(own_source,user=self.other)
        b.withdraw(self.info().context,first['id'],1)
        self.error(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE,self.post,product=self.second)
        self.assertEqual(b.listing(self.info(self.other).context)['items'][0]['status'],'ACTIVE')
        b.withdraw(self.info(self.other).context,second['id'],1)
        self.assertTrue(self.post(product=self.second)[1])

    def test_moderator_personal_blocks_do_not_suppress_publication_globally(self):
        source=self.root(author=self.buyer);self.block(source,user=self.admin)
        pending=self.root(author=self.buyer,status='PENDING')
        result,changed=services.moderate(self.info(self.admin),pending.pk,'PUBLISHED',1,'APPROVED')
        self.assertTrue(changed);self.assertEqual(result.status,'PUBLISHED')
        self.assertEqual(self.public(user=self.admin)['data']['productComments']['comments'],[])
        self.assertEqual(len(self.public(anonymous=True)['data']['productComments']['comments']),2)

    def test_inactive_target_label_does_not_remove_preference(self):
        source=self.root();row,_=self.block(source)
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        self.assertEqual(b.listing(self.info().context)['items'][0]['author_label'],'Unavailable account')
        self.error(ErrorCode.NOT_FOUND,self.block,source)
        User.objects.filter(pk=self.other.pk).update(is_active=True)
        self.assertEqual(self.public()['data']['productComments']['comments'],[])
        self.assertEqual(Block.objects.get(pk=row['id']).status,'ACTIVE')
