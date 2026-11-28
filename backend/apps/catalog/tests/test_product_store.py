# SPDX-License-Identifier: AGPL-3.0-only
from unittest.mock import patch
from django.test import TestCase
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.stores.models import Store


class ProductStoreTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user('public_seller', 'private@example.test', 'Example-password-1234', role='SELLER', display_name='Amber Seller')
        self.store = Store.objects.create(owner=self.seller, name='Amber Cards', slug='amber-cards')
        self.product = ManagedProduct.objects.create(store=self.store, name='Card', slug='card', sku='CARD', price='100', product_type_id='type', saleor_id='product', desired_published=True, sync_status='READY', created_by=self.seller, updated_by=self.seller)

    def query(self, visible=True):
        with patch('apps.catalog.schema.saleor_query', return_value={'product': {'id': 'product', 'name': 'Card', 'slug': 'card'} if visible else None}):
            return self.client.post('/graphql/', {'query': '{product(id:"product"){id store{id name slug description seller{displayName username}}}}'}, content_type='application/json').json()

    def test_anonymous_detail_exposes_only_public_bound_store_identity(self):
        result = self.query()
        self.assertNotIn('errors', result)
        store = result['data']['product']['store']
        self.assertEqual(store['slug'], 'amber-cards')
        self.assertEqual(store['seller'], {'displayName': 'Amber Seller', 'username': 'public_seller'})
        self.assertNotIn(self.seller.email, str(result))
        self.assertIsNone(self.query(False)['data']['product'])

    def test_hidden_or_unbound_ownership_does_not_leak(self):
        for field, value in [('is_suspended', True), ('is_active', False)]:
            setattr(self.store, field, value); self.store.save()
            self.assertIsNone(self.query()['data']['product']['store'])
            setattr(self.store, field, not value); self.store.save()
        self.seller.is_active = False; self.seller.save()
        self.assertIsNone(self.query()['data']['product']['store'])
        self.seller.is_active = True; self.seller.save()
        self.product.saleor_id = 'different'; self.product.save()
        self.assertIsNone(self.query()['data']['product']['store'])
