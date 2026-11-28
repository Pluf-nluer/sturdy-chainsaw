# SPDX-License-Identifier: AGPL-3.0-only
"""Intent/proposal workflow, privacy boundaries, retry and rollback contracts."""
import copy
import os
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.stores.models import Store
from . import services as s
from .models import BuyingRequest, SellerProposal


class BuyingRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user('intent_buyer', 'buyer@example.test', None, display_name='Buyer')
        cls.other = User.objects.create_user('intent_other', 'other@example.test', None, display_name='Other Buyer')
        cls.seller = User.objects.create_user('intent_seller', 'seller@example.test', None, display_name='Seller', role='SELLER')
        cls.second = User.objects.create_user('intent_second', 'second@example.test', None, display_name='Second Seller', role='SELLER')
        cls.store = Store.objects.create(owner=cls.seller, name='Cards', slug='intent-cards')
        cls.other_store = Store.objects.create(owner=cls.second, name='Other Cards', slug='intent-other-cards')

    def req(self, user=None):
        return SimpleNamespace(user=user or self.buyer)

    def post(self, reference=None, **values):
        return s.publish(self.req(), values.get('title', 'Wanted: card'), values.get('body', 'English card in good condition.'), reference or uuid.uuid4())[0]

    def offer(self, post=None, **values):
        return s.propose(self.req(self.seller), (post or self.post())['id'], values.get('body', 'Available in my store.'))[0]

    def error(self, code, fn, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def policy(self, **values):
        config = copy.deepcopy(settings.POLICY)
        config['buying_requests'].update(values)
        return self.settings(POLICY=config)

    def test_publish_normalizes_and_deduplicates(self):
        ref = uuid.uuid4()
        post = self.post(ref, title='  Cafe\u0301 card  ')
        replay, changed = s.publish(self.req(), 'Café card', 'English card in good condition.', ref)
        self.assertEqual(replay, post)
        self.assertFalse(changed)
        self.assertEqual(BuyingRequest.objects.count(), 1)
        self.assertEqual(RateBucket.objects.get().count, 1)
        self.assertNotIn('owner_id', post)
        self.assertNotIn('client_reference', post)

    def test_changed_retry_payload_conflicts(self):
        ref = uuid.uuid4()
        self.post(ref)
        self.error(ErrorCode.CONFLICT, self.post, ref, body='Different request')
        self.assertEqual(RateBucket.objects.get().count, 1)

    def test_role_and_authentication(self):
        self.error(ErrorCode.AUTH_REQUIRED, s.list_posts, self.req(AnonymousUser()))
        self.error(ErrorCode.AUTH_FORBIDDEN, s.publish, self.req(self.seller), 'Wanted', 'Card', uuid.uuid4())
        post = self.post()
        self.error(ErrorCode.AUTH_FORBIDDEN, s.propose, self.req(self.other), post['id'], 'Offer')
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, s.list_posts, self.req())

    def test_feature_gate_applies_to_reads_writes_and_replays(self):
        ref = uuid.uuid4()
        self.post(ref)
        with self.policy(enabled=False):
            self.error(ErrorCode.FEATURE_DISABLED, s.list_posts, self.req())
            self.error(ErrorCode.FEATURE_DISABLED, self.post, ref)

    def test_foreign_close_and_proposal_lookup(self):
        post = self.post()
        self.offer(post)
        self.error(ErrorCode.NOT_FOUND, s.close, self.req(self.other), post['id'], 0)
        self.error(ErrorCode.NOT_FOUND, s.list_proposals, self.req(self.other), post['id'])
        self.error(ErrorCode.NOT_FOUND, s.list_proposals, self.req(self.second), post['id'])

    def test_private_proposal_scope(self):
        post = self.post()
        mine = self.offer(post)
        s.propose(self.req(self.second), post['id'], 'Second offer')
        self.assertEqual(len(s.list_proposals(self.req(), post['id'])['items']), 2)
        self.assertEqual([p['id'] for p in s.list_proposals(self.req(self.seller), mine=True)['items']], [mine['id']])
        self.assertEqual(s.list_proposals(self.req(self.other), mine=True)['items'], [])

    def test_close_is_terminal_and_replay_does_not_reopen(self):
        ref = uuid.uuid4()
        post = self.post(ref)
        offer = self.offer(post)
        closed, changed = s.close(self.req(), post['id'], 0)
        self.assertTrue(changed)
        self.assertEqual(closed['revision'], 1)
        self.assertEqual(s.close(self.req(), post['id'], 1)[1], False)
        self.error(ErrorCode.CONFLICT, s.close, self.req(), post['id'], 0)
        self.assertEqual(self.post(ref)['status'], 'CLOSED')
        self.error(ErrorCode.NOT_FOUND, s.propose, self.req(self.second), post['id'], 'Late offer')
        self.assertEqual(self.offer(post)['id'], offer['id'])
        self.assertEqual(s.list_posts(self.req(self.other))['items'], [])
        self.error(ErrorCode.NOT_FOUND, s.get_post, self.req(self.other), post['id'])
        self.assertEqual(s.get_post(self.req(), post['id'])['status'], 'CLOSED')
        self.assertEqual(len(s.list_proposals(self.req(), post['id'])['items']), 1)

    def test_offer_dedupe_and_withdrawal_redaction(self):
        post = self.post()
        offer = self.offer(post)
        self.assertFalse(s.propose(self.req(self.seller), post['id'], offer['body'])[1])
        self.error(ErrorCode.CONFLICT, s.propose, self.req(self.seller), post['id'], 'Changed')
        self.error(ErrorCode.NOT_FOUND, s.withdraw, self.req(self.second), offer['id'], 0)
        self.error(ErrorCode.CONFLICT, s.withdraw, self.req(self.seller), offer['id'], 1)
        withdrawn, changed = s.withdraw(self.req(self.seller), offer['id'], 0)
        self.assertTrue(changed)
        self.assertIsNone(withdrawn['body'])
        self.assertFalse(s.withdraw(self.req(self.seller), offer['id'], 1)[1])
        replay = self.offer(post)
        self.assertIsNone(replay['body'])
        self.assertEqual(replay['status'], 'WITHDRAWN')
        self.assertIsNone(s.list_proposals(self.req(), post['id'])['items'][0]['body'])
        self.assertEqual(SellerProposal.objects.count(), 1)

    def test_store_visibility_and_withdrawal_while_suspended(self):
        post = self.post()
        offer = self.offer(post)
        for changes in ({'is_active': False}, {'is_suspended': True}):
            with self.subTest(changes=changes):
                Store.objects.filter(pk=self.store.pk).update(**changes)
                self.assertEqual(s.list_proposals(self.req(), post['id'])['items'], [])
                second_post = self.post()
                self.error(ErrorCode.AUTH_FORBIDDEN, s.propose, self.req(self.seller), second_post['id'], 'Offer')
                Store.objects.filter(pk=self.store.pk).update(is_active=True, is_suspended=False)
        Store.objects.filter(pk=self.store.pk).update(is_suspended=True)
        s.withdraw(self.req(self.seller), offer['id'], 0)
        self.assertEqual(s.list_proposals(self.req(), post['id'])['items'][0]['status'], 'WITHDRAWN')

    def test_inactive_owner_hides_posts_and_prevents_new_offers(self):
        post = self.post()
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.assertEqual(s.list_posts(self.req(self.seller))['items'], [])
        self.error(ErrorCode.NOT_FOUND, s.get_post, self.req(self.seller), post['id'])
        self.error(ErrorCode.NOT_FOUND, s.propose, self.req(self.seller), post['id'], 'Offer')

    def test_missing_store_and_changed_role(self):
        post = self.post()
        Store.objects.filter(pk=self.other_store.pk).delete()
        self.error(ErrorCode.AUTH_FORBIDDEN, s.propose, self.req(self.second), post['id'], 'Offer')
        self.offer(post)
        User.objects.filter(pk=self.seller.pk).update(role='CUSTOMER')
        self.assertEqual(s.list_proposals(self.req(), post['id'])['items'], [])
        self.error(ErrorCode.AUTH_FORBIDDEN, s.propose, self.req(self.seller), post['id'], 'Offer')

    def test_rate_limit_replay_and_rollover(self):
        ref = uuid.uuid4()
        with self.policy(posts_per_window=1):
            self.post(ref)
            self.post(ref)
            self.error(ErrorCode.RATE_LIMITED, self.post)
            from django.utils import timezone
            RateBucket.objects.update(resets_at=timezone.now())
            self.post()
        self.assertEqual(BuyingRequest.objects.count(), 2)

    def test_open_limit_frees_after_closure(self):
        with self.policy(max_open_posts=1):
            post = self.post()
            self.error(ErrorCode.BUYING_REQUEST_LIMIT, self.post)
            s.close(self.req(), post['id'], 0)
            self.post()

    def test_input_validation_does_not_consume_quota(self):
        for values in ({'title': ''}, {'body': '\x00'}, {'body': '\ud800'}, {'title': 'x'*181}, {'title': 'Two\nlines'}):
            self.error(ErrorCode.VALIDATION_INVALID, self.post, **values)
        self.error(ErrorCode.VALIDATION_INVALID, self.post, 'not-a-uuid')
        self.assertEqual(RateBucket.objects.count(), 0)
        self.assertEqual(BuyingRequest.objects.count(), 0)

    def test_pagination_and_identifier_bounds(self):
        posts = [self.post() for _ in range(3)]
        first = s.list_posts(self.req(self.other), first=2)
        self.assertTrue(first['has_next_page'])
        self.assertEqual([x['id'] for x in first['items']], [posts[2]['id'], posts[1]['id']])
        tail = s.list_posts(self.req(), first=2, before_id=first['end_id'])
        self.assertEqual([x['id'] for x in tail['items']], [posts[0]['id']])
        for size in (0, 21, -1):
            self.error(ErrorCode.VALIDATION_INVALID, s.list_posts, self.req(), first=size)
        for id in ('0', '-1', '1 OR 1', '9'*20, '١'):
            self.error(ErrorCode.VALIDATION_INVALID, s.get_post, self.req(), id)

    def test_database_failure_rolls_back_budget(self):
        with patch.object(BuyingRequest.objects, 'create', side_effect=RuntimeError('database failure')):
            with self.assertRaises(RuntimeError):
                self.post()
        self.assertEqual(RateBucket.objects.count(), 0)
        post = self.post()
        with patch.object(SellerProposal.objects, 'create', side_effect=RuntimeError('database failure')):
            with self.assertRaises(RuntimeError):
                self.offer(post)
        self.assertEqual(RateBucket.objects.count(), 1)

    def test_unique_and_status_constraints(self):
        post = self.post()
        row = BuyingRequest.objects.get(pk=post['id'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            BuyingRequest.objects.create(owner=self.buyer, client_reference=row.client_reference, title='Other', body='Other')
        with self.assertRaises(IntegrityError), transaction.atomic():
            BuyingRequest.objects.filter(pk=row.pk).update(status='INVALID')
        self.offer(post)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SellerProposal.objects.create(request=row, store=self.store, body='Other')

    def test_policy_bounds(self):
        for key, value in (('ENABLED', 'sometimes'), ('TITLE_MAX_LENGTH', '181'), ('BODY_MAX_LENGTH', '5001'), ('MAX_OPEN_POSTS', '101'), ('POSTS_PER_WINDOW', '101'), ('WINDOW_SECONDS', '86401'), ('PAGE_SIZE', '101'), ('PAGE_SIZE', '0')):
            with self.subTest(key=key), patch.dict(os.environ, {'POLICY_BUYING_REQUESTS_'+key: value}):
                with self.assertRaises(ImproperlyConfigured):
                    load_policy()

    def api(self, query, variables=None):
        return self.client.post('/graphql/', {'query': query, 'variables': variables or {}}, content_type='application/json').json()

    def test_graphql_workflow_and_sanitized_errors(self):
        self.client.force_login(self.buyer)
        result = self.api('mutation($ref:UUID!){publishBuyingRequest(title:"Wanted",body:"Card",clientReference:$ref){ok changed post{id revision} errors{code}}}', {'ref': str(uuid.uuid4())})
        self.assertNotIn('errors', result)
        post = result['data']['publishBuyingRequest']['post']
        self.client.force_login(self.seller)
        result = self.api('mutation($id:ID!){submitBuyingProposal(requestId:$id,body:"Offer"){ok proposal{id body revision} errors{code}}}', {'id': post['id']})
        self.assertTrue(result['data']['submitBuyingProposal']['ok'])
        self.client.force_login(self.other)
        result = self.api('query($id:ID!){buyingRequestProposals(requestId:$id){items{id body}}}', {'id': post['id']})
        self.assertEqual(result['errors'][0]['extensions']['code'], 'NOT_FOUND')
        self.assertNotIn('Offer', str(result))
        self.client.force_login(self.buyer)
        result = self.api('query($id:ID!){buyingRequestProposals(requestId:$id){items{id body}}}', {'id': post['id']})
        self.assertEqual(result['data']['buyingRequestProposals']['items'][0]['body'], 'Offer')
        result = self.api('mutation($id:ID!){closeBuyingRequest(id:$id,expectedRevision:9){ok errors{code field}}}', {'id': post['id']})
        self.assertEqual(result['data']['closeBuyingRequest']['errors'][0]['code'], 'CONFLICT')
        result = self.api('mutation($id:ID!){closeBuyingRequest(id:$id,expectedRevision:0){ok post{status revision} errors{code}}}', {'id': post['id']})
        self.assertEqual(result['data']['closeBuyingRequest']['post']['status'], 'CLOSED')
        result = self.api('query { publicConfig { buyingRequests { enabled pageSize bodyMaxLength } } }')
        self.assertTrue(result['data']['publicConfig']['buyingRequests']['enabled'])
        self.client.force_login(self.seller)
        offer_id = str(SellerProposal.objects.get().pk)
        result = self.api('mutation($id:ID!){withdrawBuyingProposal(id:$id,expectedRevision:0){ok proposal{status body revision} errors{code}}}', {'id': offer_id})
        self.assertTrue(result['data']['withdrawBuyingProposal']['ok'])
        self.assertIsNone(result['data']['withdrawBuyingProposal']['proposal']['body'])
        result = self.api('query { myBuyingProposals { items { id status body } } }')
        self.assertEqual(result['data']['myBuyingProposals']['items'][0]['status'], 'WITHDRAWN')
        result = self.api('mutation { submitBuyingProposal(requestId:"1",body:"Offer",storeId:"2"){ok} }')
        self.assertEqual(result['errors'][0]['extensions']['code'], 'PARAMETER_UNKNOWN')
        from django.test import Client
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.buyer)
        response = csrf_client.post('/graphql/', {'query': 'mutation { closeBuyingRequest(id:"1",expectedRevision:0){ok} }'}, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_no_activity_or_saleor_calls(self):
        # TestCase forbids activity DB queries; a hidden collector write would fail this test.
        with patch('apps.catalog.schema.saleor_query', side_effect=AssertionError('Unexpected Saleor call')):
            post = self.post()
            self.offer(post)
            s.list_posts(self.req())
            s.list_proposals(self.req(), post['id'])
            s.close(self.req(), post['id'], 0)
