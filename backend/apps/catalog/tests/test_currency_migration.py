# SPDX-License-Identifier: AGPL-3.0-only
"""Existing catalog intents are not silently assigned a pricing currency on upgrade."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct


class ExpectedCurrencyMigrationTests(TransactionTestCase):
    def test_existing_product_price_and_owner_are_preserved_without_an_inferred_currency(self):
        user=User.objects.create_user('legacy_listing_seller','legacy@example.test',None,role='SELLER',display_name='Legacy Seller')
        store=Store.objects.create(owner=user,name='Legacy Store',slug='legacy-currency-store')
        product=ManagedProduct.objects.create(store=store,name='Legacy Card',slug='legacy-card',product_type_id='card-type',sku='LEGACY-1',price='125.500',created_by=user,updated_by=user)
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('catalog','0004_sellerreview_entitlement_sellerreview_store_and_more')])
            MigrationExecutor(connection).migrate(latest)
            upgraded=ManagedProduct.objects.get(pk=product.pk)
            self.assertEqual(upgraded.expected_currency,'');self.assertEqual(upgraded.price,125.5)
            self.assertEqual(upgraded.store_id,store.pk);self.assertEqual(upgraded.sync_status,'PENDING');self.assertFalse(upgraded.desired_published)
        finally:MigrationExecutor(connection).migrate(latest)
