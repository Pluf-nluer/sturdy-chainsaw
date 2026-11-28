# SPDX-License-Identifier: AGPL-3.0-only
"""Legacy posts and withdrawn proposals retain content, lifecycle, revisions and retry identities."""
import uuid
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from apps.accounts.models import User
from apps.stores.models import Store


class BuyingModerationMigrationTests(TransactionTestCase):
    def test_existing_messages_gain_unhidden_defaults_without_lifecycle_or_payload_changes(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [('buying_requests', '0001_initial')]
        try:
            executor.migrate(old)
            apps = MigrationExecutor(connection).loader.project_state(old).apps
            Post = apps.get_model('buying_requests', 'BuyingRequest')
            Proposal = apps.get_model('buying_requests', 'SellerProposal')
            owner = User.objects.create(username='migration_buyer', email='buyer@example.test', display_name='Buyer')
            seller = User.objects.create(username='migration_seller', email='seller@example.test', display_name='Seller', role='SELLER')
            store = Store.objects.create(owner=seller, name='Migration Cards', slug='migration-cards')
            post = Post.objects.create(owner_id=owner.pk, title='Original title', body='Original public content.',
                                       client_reference=uuid.uuid4(), status='CLOSED', revision=3)
            proposal = Proposal.objects.create(request_id=post.pk, store_id=store.pk, body='Original private content.', status='WITHDRAWN', revision=2)
            expected_post = Post.objects.values().get(pk=post.pk)
            expected_proposal = Proposal.objects.values().get(pk=proposal.pk)
            MigrationExecutor(connection).migrate(latest)
            from .models import BuyingRequest, SellerProposal, BuyingMessageModerationEvent
            actual_post = BuyingRequest.objects.values().get(pk=post.pk)
            actual_proposal = SellerProposal.objects.values().get(pk=proposal.pk)
            for expected, actual in ((expected_post, actual_post), (expected_proposal, actual_proposal)):
                self.assertEqual({key: actual[key] for key in expected}, expected)
                self.assertEqual((actual['is_hidden'], actual['moderation_revision'], actual['moderation_reason']), (False, 0, ''))
            self.assertFalse(BuyingMessageModerationEvent.objects.exists())
        finally:
            MigrationExecutor(connection).migrate(latest)
