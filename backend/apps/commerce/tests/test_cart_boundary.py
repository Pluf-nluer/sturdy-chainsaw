# SPDX-License-Identifier: AGPL-3.0-only
"""Reject stale displayed carts and cross-account actions before native mutation."""
from unittest.mock import patch
from unittest import skipUnless
from django.conf import settings
from django.db import connection, close_old_connections
from django.test import TestCase, TransactionTestCase, RequestFactory
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.commerce.models import CartLink, OrderPlacement
from apps.commerce.services import owner_scope
from .test_cart import snapshot

FIELDS = '''ok context{ownerScope displayName maxQuantityPerLine maxLines writesBlocked}
    cart{updatedAt lines{variantId quantity} totalPrice{gross{amount currency}}}
    errors{code field message params} warnings{code}'''
COMMAND = 'mutation SetBag($variant:ID!,$quantity:Int!,$scope:String,$updated:DateTime){setCartLine(variantId:$variant,quantity:$quantity,expectedOwnerScope:$scope,expectedUpdatedAt:$updated){'+FIELDS+'}}'


class CartBoundaryTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('rebecca', 'rebecca.knight@fuzcake.set', 'A-careful-passphrase-2026', display_name='Rebecca Knight')
        self.other = User.objects.create_user('alex', 'alex.bennett@fuzcake.set', 'A-different-passphrase-2026', display_name='Alex Bennett')
        self.client.force_login(self.owner)

    def call(self, query, variables=None):
        return self.client.post('/graphql/', {'query':query, 'variables':variables or {}}, content_type='application/json').json()

    def change(self, **values):
        variables = {'variant':'v1', 'quantity':3, 'scope':owner_scope(self.owner), 'updated':None, **values}
        return self.call(COMMAND, variables)['data']['setCartLine']

    def bind(self):
        CartLink.objects.create(user=self.owner, checkout_id=snapshot()['id'], channel_slug=settings.SALEOR_CHANNEL)

    def test_empty_context_does_not_create_cart_or_expose_owner_identity(self):
        with patch('apps.commerce.services.saleor_query') as upstream:
            result = self.call('{myCart{'+FIELDS+'}}')['data']['myCart']
        self.assertTrue(result['ok'])
        self.assertIsNone(result['cart'])
        self.assertEqual(result['context']['ownerScope'], owner_scope(self.owner))
        self.assertEqual(result['context']['displayName'], 'Rebecca Knight')
        self.assertEqual(result['context']['maxQuantityPerLine'], settings.POLICY['cart']['max_quantity_per_line'])
        self.assertFalse(result['context']['writesBlocked'])
        self.assertNotIn(self.owner.email, str(result))
        self.assertFalse(CartLink.objects.exists())
        upstream.assert_not_called()

    def test_cross_tab_account_change_rejected_before_network_or_link(self):
        self.client.force_login(self.other)
        with patch('apps.commerce.services.saleor_query') as upstream:
            result = self.change()
        self.assertFalse(result['ok'])
        self.assertIsNone(result['context'])
        self.assertEqual(result['errors'][0]['params'], {'accountChanged':True})
        upstream.assert_not_called()
        self.assertFalse(CartLink.objects.exists())

    def test_explicit_null_is_required_for_initial_scoped_create(self):
        query = 'mutation($scope:String!){setCartLine(variantId:"v1",quantity:1,expectedOwnerScope:$scope){'+FIELDS+'}}'
        with patch('apps.commerce.services.saleor_query') as upstream:
            result = self.call(query, {'scope':owner_scope(self.owner)})['data']['setCartLine']
        self.assertEqual(result['errors'][0]['field'], 'expectedUpdatedAt')
        upstream.assert_not_called()
        with patch('apps.commerce.services.saleor_query', return_value={'checkoutCreate':{'checkout':snapshot(3),'errors':[]}}) as upstream:
            result = self.change()
        self.assertTrue(result['ok'], result)
        self.assertEqual(upstream.call_count,1)
        self.assertEqual(result['cart']['lines'][0]['quantity'],3)

    def test_stale_revision_reads_once_and_never_mutates(self):
        self.bind()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout':snapshot()}) as upstream:
            result = self.change(updated='2025-12-31T00:00:00Z')
        self.assertEqual(result['errors'][0]['code'],'CONFLICT')
        self.assertEqual(result['errors'][0]['field'],'expectedUpdatedAt')
        self.assertEqual(upstream.call_count,1)
        self.assertNotIn('mutation',upstream.call_args.args[0])

    def test_matching_revision_updates_and_repeated_absolute_quantity_only_reads(self):
        self.bind()
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout':snapshot()}, {'checkoutLinesUpdate':{'checkout':snapshot(3),'errors':[]}}]) as upstream:
            result = self.change(updated=snapshot()['updatedAt'])
        self.assertTrue(result['ok'],result)
        self.assertEqual(upstream.call_args.args[1]['lines'],[{'lineId':'private-line-id','quantity':3}])
        with patch('apps.commerce.services.saleor_query', return_value={'checkout':snapshot(3)}) as upstream:
            self.assertTrue(self.change(updated=snapshot()['updatedAt'])['ok'])
        self.assertEqual(upstream.call_count,1)

    def test_consumed_or_recreated_cart_cannot_satisfy_old_revision(self):
        self.bind()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout':None}) as upstream:
            result = self.change(updated=snapshot()['updatedAt'])
        self.assertEqual(result['errors'][0]['code'],'CONFLICT')
        self.assertEqual(upstream.call_count,1)
        self.assertEqual(CartLink.objects.get(user=self.owner).checkout_id,snapshot()['id'])

    def test_malformed_native_timestamp_never_allows_an_empty_revision_to_write(self):
        self.bind()
        for value in (None, 'not-a-time', '2026-01-01T00:00:00'):
            with self.subTest(timestamp=value):
                native = snapshot(); native['updatedAt'] = value
                with patch('apps.commerce.services.saleor_query', return_value={'checkout':native}) as upstream:
                    result = self.change()
                self.assertEqual(result['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
                self.assertEqual(upstream.call_count, 1)

    def test_customer_seller_and_admin_inherit_their_own_shopping_context(self):
        with patch('apps.commerce.services.saleor_query') as upstream:
            for role in ('CUSTOMER', 'SELLER', 'ADMIN'):
                self.owner.role = role; self.owner.save(update_fields=['role'])
                self.client.force_login(self.owner)
                result = self.call('{myCart{'+FIELDS+'}}')['data']['myCart']
                self.assertTrue(result['ok'])
                self.assertEqual(result['context']['ownerScope'], owner_scope(self.owner))
                self.assertIsNone(result['cart'])
        upstream.assert_not_called()

    def test_password_change_invalidates_old_boundary(self):
        previous = owner_scope(self.owner)
        self.owner.set_password('A-new-personal-passphrase-2026');self.owner.save()
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query') as upstream:
            result = self.change(scope=previous)
        self.assertEqual(result['errors'][0]['params'],{'accountChanged':True})
        upstream.assert_not_called()

    def test_pending_placement_blocks_scoped_mutation_and_is_explained_by_context(self):
        import uuid
        OrderPlacement.objects.create(user=self.owner, client_reference=uuid.uuid4(), state='UNKNOWN', checkout_id='private-checkout', checkout_token=uuid.uuid4(), digest='a'*64, expected_total='100', currency='VND', channel_slug=settings.SALEOR_CHANNEL, terms_snapshot={})
        with patch('apps.commerce.services.saleor_query') as upstream:
            context = self.call('{myCart{'+FIELDS+'}}')['data']['myCart']['context']
            result = self.change()
        self.assertTrue(context['writesBlocked'])
        self.assertEqual(result['errors'][0]['code'],'ORDER_OUTCOME_UNKNOWN')
        upstream.assert_not_called()

    def test_guest_has_no_context_and_no_network_access(self):
        self.client.logout()
        with patch('apps.commerce.services.saleor_query') as upstream:
            result = self.call('{myCart{'+FIELDS+'}}')['data']['myCart']
        self.assertEqual(result['errors'][0]['code'],'AUTH_REQUIRED')
        self.assertIsNone(result['context'])
        upstream.assert_not_called()


@skipUnless(connection.vendor == 'postgresql', 'Row-lock serialization requires PostgreSQL.')
class CartBoundaryConcurrencyTests(TransactionTestCase):
    def test_two_stale_editors_cannot_both_apply_under_the_account_lock(self):
        from concurrent.futures import ThreadPoolExecutor
        from copy import deepcopy
        from threading import Barrier, Lock
        from apps.commerce.services import set_cart_line
        from apps.core.errors import DomainError
        owner = User.objects.create_user('jordan', 'jordan.atkinson@fuzcake.set', None, display_name='Jordan Atkinson')
        CartLink.objects.create(user=owner, checkout_id=snapshot()['id'], channel_slug=settings.SALEOR_CHANNEL)
        current = snapshot()
        barrier = Barrier(2); lock = Lock(); writes = []

        def provider(document, variables):
            with lock:
                if document.lstrip().startswith('mutation'):
                    writes.append(deepcopy(variables))
                    current['lines'][0]['quantity'] = variables['lines'][0]['quantity']
                    current['updatedAt'] = '2026-01-01T00:00:01Z'
                    return {'checkoutLinesUpdate':{'checkout':deepcopy(current), 'errors':[]}}
                return {'checkout':deepcopy(current)}

        def editor(quantity):
            close_old_connections()
            try:
                request = RequestFactory().post('/graphql/')
                request.user = User.objects.get(pk=owner.pk)
                barrier.wait(timeout=10)
                try:
                    set_cart_line(request, 'v1', quantity, owner_scope(owner), parse_datetime(snapshot()['updatedAt']))
                    return 'SAVED'
                except DomainError as error:return error.code.value
            finally:close_old_connections()

        with patch('apps.commerce.services.saleor_query', side_effect=provider), ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(editor, [3, 4]))
        self.assertCountEqual(results, ['SAVED', 'CONFLICT'])
        self.assertEqual(len(writes), 1)
