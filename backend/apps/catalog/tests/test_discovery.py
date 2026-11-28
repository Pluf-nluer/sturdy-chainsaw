# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise bookmark privacy, pagination, caps and public category navigation."""
from copy import deepcopy
from unittest.mock import patch
from django.conf import settings
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.catalog.models import Favorite


class DiscoveryTests(TestCase):
    """GraphQL behavior through Django sessions, without a live Saleor dependency."""

    def setUp(self):
        """Create distinct owners; passwords are irrelevant to force_login tests."""
        self.owner = User.objects.create_user('owner', 'owner@example.com', 'Example-password-1234', display_name='Owner')
        self.other = User.objects.create_user('other', 'other@example.com', 'Example-password-1234', display_name='Other')

    def call(self, query):
        """POST GraphQL and return its decoded response."""
        return self.client.post('/graphql/', {'query': query}, content_type='application/json').json()

    def save(self, product='p1', saved=True):
        """Set a bookmark through the public mutation contract."""
        return self.call('mutation{setFavorite(productId:"' + product + '",saved:' + str(saved).lower() + '){ok errors{code field}}}')['data']['setFavorite']

    def test_anonymous_cannot_read_or_write(self):
        """Reject guest operations before contacting Saleor."""
        with patch('apps.catalog.schema.saleor_query') as network:
            self.assertEqual(self.save()['errors'][0]['code'], 'AUTH_REQUIRED')
            self.assertEqual(self.call('{favorites{id}}')['errors'][0]['extensions']['code'], 'AUTH_REQUIRED')
        network.assert_not_called()

    def test_save_is_idempotent_and_foreign_bookmarks_are_private(self):
        """Repeated saves keep one row and cannot read another user's list."""
        self.client.force_login(self.owner)
        with patch('apps.catalog.schema.saleor_query', return_value={'product': {'id': 'p1'}}):
            self.assertTrue(self.save()['ok'])
            self.assertTrue(self.save()['ok'])
        self.assertEqual(Favorite.objects.count(), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.call('{favorites{id productId}}')['data']['favorites'], [])
        self.assertTrue(self.save(saved=False)['ok'])
        self.assertEqual(Favorite.objects.count(), 1)

    def test_missing_product_does_not_create_bookmark(self):
        """Only channel-visible products can be saved."""
        self.client.force_login(self.owner)
        with patch('apps.catalog.schema.saleor_query', return_value={'product': None}):
            self.assertEqual(self.save()['errors'][0]['code'], 'NOT_FOUND')
        self.assertFalse(Favorite.objects.exists())

    def test_remove_works_during_provider_outage(self):
        """Removing a stale bookmark never requires a remote product lookup."""
        self.client.force_login(self.owner)
        Favorite.objects.create(user=self.owner, product_id='p1')
        with patch('apps.catalog.schema.saleor_query') as network:
            self.assertTrue(self.save(saved=False)['ok'])
            self.assertTrue(self.save(saved=False)['ok'])
        network.assert_not_called()
        self.assertFalse(Favorite.objects.exists())

    def test_cap_and_keyset_pagination(self):
        """Enforce per-owner capacity while allowing removal and continued reads."""
        self.client.force_login(self.owner)
        policy = deepcopy(settings.POLICY)
        policy['favorites']['max_items'] = 2
        first = Favorite.objects.create(user=self.owner, product_id='p1')
        second = Favorite.objects.create(user=self.owner, product_id='p2')
        with override_settings(POLICY=policy), patch('apps.catalog.schema.saleor_query', return_value={'product': {'id': 'p3'}}):
            self.assertEqual(self.save('p3')['errors'][0]['code'], 'FAVORITES_LIMIT')
            self.assertTrue(self.save('p1')['ok'])
        query = '{favorites(first:1,beforeId:' + str(second.id) + '){id productId}}'
        self.assertEqual(self.call(query)['data']['favorites'][0]['id'], first.id)
        self.assertEqual(self.call('{favorites(first:0){id}}')['errors'][0]['extensions']['field'], 'first')
        self.assertEqual(self.call('{favorites(beforeId:0){id}}')['errors'][0]['extensions']['field'], 'beforeId')

    def test_stale_product_is_nullable(self):
        """Keep a saved reference removable when its product is unpublished/deleted."""
        self.client.force_login(self.owner)
        Favorite.objects.create(user=self.owner, product_id='p1')
        with patch('apps.catalog.schema.saleor_query', return_value={'product': None}):
            result = self.call('{favorites{productId product{id}}}')
        self.assertEqual(result['data']['favorites'][0], {'productId': 'p1', 'product': None})

    def test_category_roots_children_and_missing_parent(self):
        """Root and child navigation use separate fixed Saleor queries."""
        page = {'edges': [{'cursor': 'abc', 'node': {'id': 'cat', 'name': 'Cards', 'slug': 'cards'}}],
                'pageInfo': {'hasNextPage': False, 'endCursor': 'abc'}}
        with patch('apps.catalog.schema.saleor_query', return_value={'categories': page}) as upstream:
            self.assertEqual(self.call('{categories{edges{node{slug}}}}')['data']['categories']['edges'][0]['node']['slug'], 'cards')
            self.assertIn('level:0', upstream.call_args.args[0])
        with patch('apps.catalog.schema.saleor_query', return_value={'category': {'children': page}}):
            self.assertNotIn('errors', self.call('{categories(parentId:"root"){hasNextPage}}'))
        with patch('apps.catalog.schema.saleor_query', return_value={'category': None}):
            self.assertEqual(self.call('{categories(parentId:"absent"){hasNextPage}}')['errors'][0]['extensions']['code'], 'NOT_FOUND')
