# SPDX-License-Identifier: AGPL-3.0-only
"""Status-audit migration preserves legacy availability, moderation, profile and branding bytes."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from apps.accounts.models import User


class StoreStatusMigrationTests(TransactionTestCase):
    def test_existing_store_keeps_flags_and_logo_without_inventing_history(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more')]
        try:
            executor.migrate(old)
            apps = MigrationExecutor(connection).loader.project_state(old).apps
            Store = apps.get_model('stores', 'Store')
            Logo = apps.get_model('stores', 'StoreLogo')
            owner = User.objects.create(username='status_migration', email='migration@example.test', display_name='Seller', role='SELLER')
            store = Store.objects.create(owner_id=owner.pk, name='Legacy Store', slug='status-migration-store',
                description='Original profile.', shipping_policy='Original shipping.', return_policy='Original returns.',
                is_active=False, is_suspended=True, logo_revision=4, logo_digest='a'*64, logo_alt='Original branding')
            Logo.objects.create(store_id=store.pk, content=b'Original branding fixture bytes.')
            before = Store.objects.values().get(pk=store.pk)
            MigrationExecutor(connection).migrate(latest)
            from apps.stores.models import Store as CurrentStore, StoreLogo, StoreStatusEvent
            after = CurrentStore.objects.values().get(pk=store.pk)
            self.assertEqual({key: after[key] for key in before}, before)
            self.assertEqual(after['status_revision'], 0)
            self.assertEqual(bytes(StoreLogo.objects.get(store_id=store.pk).content), b'Original branding fixture bytes.')
            self.assertFalse(StoreStatusEvent.objects.exists())
        finally:
            MigrationExecutor(connection).migrate(latest)
