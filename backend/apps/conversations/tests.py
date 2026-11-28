# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise public visibility, retry safety, seller ownership and moderation."""
from copy import deepcopy
from datetime import timedelta
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.tasks import prune_comment_moderation_history
from apps.stores.models import Store
from .models import ProductComment, CommentModerationEvent


class ProductCommentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user('buyer_test', 'buyer@example.test', None, display_name='Buyer')
        cls.seller = User.objects.create_user('seller_test', 'seller@example.test', None, display_name='Seller', role='SELLER')
        cls.other = User.objects.create_user('other_test', 'other@example.test', None, display_name='Other Seller', role='SELLER')
        cls.admin = User.objects.create_user('admin_test', 'admin@example.test', None, display_name='Moderator', role='ADMIN')
        cls.admin.user_permissions.add(Permission.objects.get(codename='moderate_product_comments', content_type__app_label='conversations'))
        cls.store = Store.objects.create(owner=cls.seller, name='First Store', slug='first-store')
        cls.foreign = Store.objects.create(owner=cls.other, name='Other Store', slug='other-store')
        cls.product = ManagedProduct.objects.create(store=cls.store, saleor_id='saleor-product', name='Card', slug='card', sku='CARD',
            product_type_id='type', price='100', desired_published=True, sync_status='READY', created_by=cls.seller, updated_by=cls.seller)
        cls.second = ManagedProduct.objects.create(store=cls.foreign, saleor_id='other-product', name='Other', slug='other', sku='OTHER',
            product_type_id='type', price='100', desired_published=True, sync_status='READY', created_by=cls.other, updated_by=cls.other)

    def setUp(self):
        self.client.force_login(self.buyer)
        self.remote = self.enterContext(patch('apps.catalog.schema.saleor_query', side_effect=lambda query, values: {
            'product': {'id': values['id'], 'name': 'Card', 'slug': 'card', 'variants': [], 'media': []}}))

    def api(self, query, variables=None, client=None):
        return (client or self.client).post('/graphql/', {'query': query, 'variables': variables or {}}, content_type='application/json').json()

    def post_comment(self, body='Is this card available?', reference=None, parent=None, product='saleor-product'):
        return self.api('mutation($p:ID!,$b:String!,$r:UUID!,$parent:ID){postProductComment(productId:$p,body:$b,clientReference:$r,parentId:$parent){ok changed comment{id productId parentId body authorLabel sellerReply status revision} errors{code field}}}',
            dict(p=product, b=body, r=str(reference or uuid.uuid4()), parent=str(parent) if parent is not None else None))['data']['postProductComment']

    def public(self, parent=None, first=20, after=None):
        return self.api('query($parent:ID,$first:Int,$after:ID){productComments(productId:"saleor-product",parentId:$parent,first:$first,afterId:$after){comments{id body authorLabel sellerReply status} hasNextPage endId}}',
                        dict(parent=str(parent) if parent is not None else None, first=first, after=after), client=Client())

    def decision(self, id, status='PUBLISHED', revision=1, reason='APPROVED'):
        return self.api('mutation($id:ID!,$s:String!,$r:Int!,$reason:String!){moderateProductComment(id:$id,status:$s,expectedRevision:$r,reason:$reason){ok changed comment{id body status revision} errors{code field}}}',
                        dict(id=str(id), s=status, r=revision, reason=reason))['data']['moderateProductComment']

    def published(self):
        root = self.post_comment()['comment']
        self.client.force_login(self.admin)
        result = self.decision(root['id'])
        self.assertTrue(result['ok'], result)
        return result['comment']

    def test_persisted_pending_comment_is_not_falsely_public(self):
        result = self.post_comment()
        self.assertTrue(result['ok'])
        self.assertTrue(result['changed'])
        self.assertEqual(result['comment']['status'], 'PENDING')
        self.assertEqual(ProductComment.objects.count(), 1)
        self.assertEqual(self.public()['data']['productComments']['comments'], [])
        mine = self.api('{myProductComments{comments{id status body}}}')['data']['myProductComments']['comments']
        self.assertEqual(mine[0]['status'], 'PENDING')
        self.assertNotIn('buyer@example.test', str(result))
        self.assertNotIn('buyer_test', str(result))

    def test_retry_is_idempotent_and_changed_payload_conflicts(self):
        reference = uuid.uuid4()
        first = self.post_comment(reference=reference)
        self.remote.reset_mock()
        retry = self.post_comment(reference=reference)
        self.assertTrue(retry['ok'])
        self.assertFalse(retry['changed'])
        self.assertEqual(first['comment']['id'], retry['comment']['id'])
        self.remote.assert_not_called()
        self.assertEqual(self.post_comment(body='Different question', reference=reference)['errors'][0]['code'], 'CONFLICT')
        self.assertEqual(ProductComment.objects.count(), 1)
        self.assertEqual(RateBucket.objects.get().count, 1)

    def test_only_product_owner_can_reply_and_only_one_level(self):
        root = self.published()
        for actor in (self.buyer, self.other, self.admin):
            self.client.force_login(actor)
            self.assertEqual(self.post_comment(parent=root['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')
        self.client.force_login(self.seller)
        reply = self.post_comment(parent=root['id'])
        self.assertTrue(reply['ok'])
        self.assertTrue(reply['comment']['sellerReply'])
        self.client.force_login(self.admin)
        self.assertTrue(self.decision(reply['comment']['id'])['ok'])
        self.client.force_login(self.seller)
        self.assertEqual(self.post_comment(parent=reply['comment']['id'])['errors'][0]['code'], 'NOT_FOUND')
        visible = self.public(parent=root['id'])['data']['productComments']['comments']
        self.assertEqual([row['id'] for row in visible], [reply['comment']['id']])

    def test_reply_cannot_cross_products_or_target_pending_root(self):
        pending = self.post_comment()['comment']
        self.client.force_login(self.seller)
        self.assertEqual(self.post_comment(parent=pending['id'])['errors'][0]['code'], 'NOT_FOUND')
        self.client.force_login(self.admin)
        self.decision(pending['id'])
        self.client.force_login(self.other)
        self.assertEqual(self.post_comment(parent=pending['id'], product='other-product')['errors'][0]['code'], 'NOT_FOUND')

    def test_hiding_root_hides_the_entire_public_thread(self):
        root = self.published()
        self.client.force_login(self.seller)
        reply = self.post_comment(parent=root['id'])['comment']
        self.client.force_login(self.admin)
        self.decision(reply['id'])
        self.assertTrue(self.decision(root['id'], 'HIDDEN', revision=2, reason='SPAM')['ok'])
        self.assertEqual(self.public()['data']['productComments']['comments'], [])
        self.assertEqual(self.public(parent=root['id'])['errors'][0]['extensions']['code'], 'NOT_FOUND')
        self.assertEqual(self.decision(root['id'], revision=2)['errors'][0]['code'], 'CONFLICT')
        self.assertTrue(self.decision(root['id'], revision=3)['ok'])
        self.assertEqual(len(self.public(parent=root['id'])['data']['productComments']['comments']), 1)

    def test_delete_is_owner_only_offline_and_permanently_redacts_body(self):
        reference = uuid.uuid4()
        root = self.post_comment(reference=reference)['comment']
        query = 'mutation($id:ID!){deleteMyProductComment(id:$id,expectedRevision:1){ok changed comment{body status revision} errors{code}}}'
        self.client.force_login(self.other)
        self.assertEqual(self.api(query, {'id': root['id']})['data']['deleteMyProductComment']['errors'][0]['code'], 'NOT_FOUND')
        self.client.force_login(self.buyer)
        self.remote.reset_mock()
        self.remote.side_effect = DomainError(ErrorCode.UPSTREAM_NETWORK)
        result = self.api(query, {'id': root['id']})['data']['deleteMyProductComment']
        self.assertTrue(result['ok'])
        self.assertEqual(result['comment']['status'], 'DELETED')
        self.assertIsNone(result['comment']['body'])
        self.assertEqual(ProductComment.objects.get(pk=root['id']).body, '')
        self.remote.assert_not_called()
        self.assertEqual(self.post_comment(reference=reference)['errors'][0]['code'], 'COMMENT_REMOVED')
        self.client.force_login(self.admin)
        self.assertEqual(self.decision(root['id'], revision=2)['errors'][0]['code'], 'COMMENT_REMOVED')

    def test_admin_permission_is_separate_from_role_and_catalog_permissions(self):
        root = self.post_comment()['comment']
        self.admin.user_permissions.clear()
        self.admin.user_permissions.add(Permission.objects.get(codename='manage_all_products', content_type__app_label='catalog'))
        self.client.force_login(self.admin)
        self.assertEqual(self.decision(root['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')
        self.assertEqual(self.api('{adminProductComments{hasNextPage}}')['errors'][0]['extensions']['code'], 'AUTH_FORBIDDEN')
        self.assertEqual(CommentModerationEvent.objects.count(), 0)

    def test_feature_disabled_still_allows_owner_removal_and_admin_hiding(self):
        root = self.post_comment()['comment']
        policy = deepcopy(settings.POLICY)
        policy['comments']['enabled'] = False
        with self.settings(POLICY=policy):
            self.assertEqual(self.post_comment()['errors'][0]['code'], 'FEATURE_DISABLED')
            self.assertEqual(self.public()['errors'][0]['extensions']['code'], 'FEATURE_DISABLED')
            self.client.force_login(self.admin)
            self.assertTrue(self.decision(root['id'], 'HIDDEN', reason='SPAM')['ok'])
            self.assertEqual(self.decision(root['id'], revision=2)['errors'][0]['code'], 'FEATURE_DISABLED')
            self.client.force_login(self.buyer)
            result = self.api('mutation{deleteMyProductComment(id:"%s",expectedRevision:2){ok}}' % root['id'])
            self.assertTrue(result['data']['deleteMyProductComment']['ok'])

    def test_rate_limit_counts_new_committed_posts_but_not_retry_or_provider_failure(self):
        policy = deepcopy(settings.POLICY)
        policy['comments']['posts_per_window'] = 1
        with self.settings(POLICY=policy):
            reference = uuid.uuid4()
            self.post_comment(reference=reference)
            self.remote.reset_mock()
            self.assertEqual(self.post_comment()['errors'][0]['code'], 'RATE_LIMITED')
            self.remote.assert_not_called()
            self.assertFalse(self.post_comment(reference=reference)['changed'])
            RateBucket.objects.update(resets_at=timezone.now() - timedelta(seconds=1))
            self.remote.side_effect = DomainError(ErrorCode.UPSTREAM_NETWORK)
            self.assertEqual(self.post_comment()['errors'][0]['code'], 'UPSTREAM_NETWORK')
            self.assertEqual(ProductComment.objects.count(), 1)

    def test_unavailable_store_owner_or_upstream_prevents_public_read_and_post(self):
        for updates in ({'is_active': False}, {'is_suspended': True}):
            Store.objects.filter(pk=self.store.pk).update(**updates)
            self.assertEqual(self.post_comment()['errors'][0]['code'], 'COMMENT_PRODUCT_UNAVAILABLE')
            Store.objects.filter(pk=self.store.pk).update(is_active=True, is_suspended=False)
        User.objects.filter(pk=self.seller.pk).update(is_active=False)
        self.assertEqual(self.public()['errors'][0]['extensions']['code'], 'COMMENT_PRODUCT_UNAVAILABLE')
        User.objects.filter(pk=self.seller.pk).update(is_active=True)
        self.remote.side_effect = None
        self.remote.return_value = {'product': None}
        self.assertEqual(self.post_comment()['errors'][0]['code'], 'COMMENT_PRODUCT_UNAVAILABLE')
        self.assertEqual(ProductComment.objects.count(), 0)

    def test_public_pagination_and_plain_text_normalization(self):
        policy = deepcopy(settings.POLICY)
        policy['comments']['moderation_required'] = False
        with self.settings(POLICY=policy):
            root = self.post_comment(body='<script>literal</script>\r\nCafe\u0301')['comment']
            self.assertEqual(root['body'], '<script>literal</script>\nCaf\u00e9')
            self.post_comment()
        first = self.public(first=1)['data']['productComments']
        self.assertTrue(first['hasNextPage'])
        second = self.public(first=1, after=first['endId'])['data']['productComments']
        self.assertNotEqual(first['comments'][0]['id'], second['comments'][0]['id'])
        self.assertFalse(second['hasNextPage'])

    def test_empty_control_or_oversized_body_fails_before_upstream(self):
        for body in ('   ', 'bad\x00text', 'x' * 2001):
            self.assertEqual(self.post_comment(body=body)['errors'][0]['code'], 'VALIDATION_INVALID')
        self.remote.assert_not_called()

    def test_failed_audit_rolls_back_moderation_and_retention_preserves_comment(self):
        root = self.post_comment()['comment']
        self.client.force_login(self.admin)
        with patch('apps.conversations.services.CommentModerationEvent.objects.create', side_effect=RuntimeError('private')):
            result = self.api('mutation{moderateProductComment(id:"%s",status:"PUBLISHED",expectedRevision:1,reason:"APPROVED"){ok}}' % root['id'])
        self.assertEqual(result['errors'][0]['extensions']['code'], 'INTERNAL_ERROR')
        self.assertEqual(ProductComment.objects.get(pk=root['id']).status, 'PENDING')
        self.decision(root['id'])
        CommentModerationEvent.objects.update(created_at=timezone.now() - timedelta(days=366))
        result = self.api('{productCommentHistory(commentId:"%s"){events{id}}}' % root['id'])
        self.assertEqual(result['data']['productCommentHistory']['events'], [])
        self.assertEqual(prune_comment_moderation_history.run(), 1)
        self.assertEqual(ProductComment.objects.count(), 1)
        self.assertEqual(ProductComment.objects.get().status, 'PUBLISHED')

    def test_current_store_ownership_is_required_after_product_reassignment(self):
        root = self.published()
        ManagedProduct.objects.filter(pk=self.product.pk).update(store=self.foreign)
        self.client.force_login(self.seller)
        self.assertEqual(self.post_comment(parent=root['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')
        self.client.force_login(self.other)
        self.assertTrue(self.post_comment(parent=root['id'])['ok'])

    def test_anonymous_writes_and_private_history_are_denied(self):
        self.client.logout()
        self.assertEqual(self.post_comment()['errors'][0]['code'], 'AUTH_REQUIRED')
        self.assertEqual(self.api('{myProductComments{hasNextPage}}')['errors'][0]['extensions']['code'], 'AUTH_REQUIRED')
        self.assertEqual(self.api('{productCommentHistory(commentId:"1"){hasNextPage}}')['errors'][0]['extensions']['code'], 'AUTH_REQUIRED')
        self.remote.assert_not_called()

    def test_upstream_failure_is_not_an_empty_public_page_and_stale_decisions_are_local(self):
        root = self.post_comment()['comment']
        self.client.force_login(self.admin)
        self.remote.reset_mock()
        self.remote.side_effect = DomainError(ErrorCode.UPSTREAM_NETWORK)
        self.assertEqual(self.decision(root['id'], revision=0)['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(self.decision(root['id'], revision=2)['errors'][0]['code'], 'CONFLICT')
        self.remote.assert_not_called()
        self.assertEqual(self.decision(root['id'])['errors'][0]['code'], 'UPSTREAM_NETWORK')
        result = self.public()
        self.assertEqual(result['errors'][0]['extensions']['code'], 'UPSTREAM_NETWORK')
        self.assertIsNone(result['data'])
        self.assertEqual(ProductComment.objects.get(pk=root['id']).status, 'PENDING')

    def test_queue_and_history_pagination_are_private_and_minimal(self):
        first = self.post_comment()['comment']
        second = self.post_comment()['comment']
        self.client.force_login(self.admin)
        page = self.api('{adminProductComments(first:1,status:"PENDING"){comments{id body} hasNextPage endId}}')['data']['adminProductComments']
        self.assertEqual(page['comments'][0]['id'], second['id'])
        self.assertTrue(page['hasNextPage'])
        next_page = self.api('{adminProductComments(first:1,beforeId:"%s"){comments{id}}}' % page['endId'])['data']['adminProductComments']
        self.assertEqual(next_page['comments'][0]['id'], first['id'])
        self.decision(first['id'])
        self.decision(first['id'], 'HIDDEN', revision=2, reason='SPAM')
        history = self.api('{productCommentHistory(commentId:"%s",first:1){events{id actorId previousStatus status revision reason} hasNextPage endId}}' % first['id'])['data']['productCommentHistory']
        self.assertTrue(history['hasNextPage'])
        self.assertEqual(history['events'][0]['actorId'], str(self.admin.pk))
        self.assertEqual(history['events'][0]['status'], 'HIDDEN')
        self.assertNotIn('body', history['events'][0])

    def test_unready_or_unpublished_local_record_fails_before_remote_lookup(self):
        for changes in ({'sync_status': 'FAILED'}, {'desired_published': False}):
            ManagedProduct.objects.filter(pk=self.product.pk).update(**changes)
            self.assertEqual(self.post_comment()['errors'][0]['code'], 'COMMENT_PRODUCT_UNAVAILABLE')
            ManagedProduct.objects.filter(pk=self.product.pk).update(sync_status='READY', desired_published=True)
        self.remote.assert_not_called()
