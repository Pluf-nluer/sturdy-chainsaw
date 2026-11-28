# SPDX-License-Identifier: AGPL-3.0-only
"""Existing declarations, decisions, reviewer attribution and store identity survive versioning."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from apps.accounts.models import User


class OnboardingMigrationTests(TransactionTestCase):
    def test_existing_decision_and_declaration_gain_counters_without_fabricated_events(self):
        executor = MigrationExecutor(connection); latest = executor.loader.graph.leaf_nodes()
        old = [('stores','0004_alter_store_options_store_status_revision_and_more')]
        try:
            executor.migrate(old)
            apps = MigrationExecutor(connection).loader.project_state(old).apps
            Application = apps.get_model('stores','SellerApplication')
            Store = apps.get_model('stores','Store')
            owner = User.objects.create(username='onboarding_migration',email='owner@example.test',display_name='Owner',role='SELLER')
            reviewer = User.objects.create(username='reviewer_migration',email='reviewer@example.test',display_name='Reviewer')
            row = Application.objects.create(user_id=owner.pk,store_name='Legacy Cards',legal_name='Private Legacy Name',
                business_registration='PRIVATE-LEGACY-REG',description='Original declaration.',country='VN',
                evidence_reference='private-legacy-evidence',status='APPROVED',decision_reason='Original review decision.',
                reviewed_by_id=reviewer.pk,reviewed_at=timezone.now())
            store = Store.objects.create(owner_id=owner.pk,name='Existing Store',slug='onboarding-migration',is_active=False,is_suspended=True,status_revision=7)
            expected = Application.objects.values().get(pk=row.pk); expected_store = Store.objects.values().get(pk=store.pk)
            MigrationExecutor(connection).migrate(latest)
            from apps.stores.models import SellerApplication, SellerApplicationEvent, Store as CurrentStore
            current = SellerApplication.objects.values().get(pk=row.pk)
            self.assertEqual({key:current[key] for key in expected},expected)
            self.assertEqual((current['revision'],current['submission_version']),(1,1))
            self.assertEqual(CurrentStore.objects.values().get(pk=store.pk),expected_store)
            self.assertFalse(SellerApplicationEvent.objects.exists())
            self.assertEqual(User.objects.get(pk=owner.pk).role,'SELLER')
        finally:
            MigrationExecutor(connection).migrate(latest)
