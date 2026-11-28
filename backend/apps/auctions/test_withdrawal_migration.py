# SPDX-License-Identifier: AGPL-3.0-only
"""Existing accepted bids retain their leader and active counts on upgrade."""
import uuid
from datetime import timedelta
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class ActiveBidMigrationTests(TransactionTestCase):
    def test_existing_session_counts_are_backfilled_before_new_constraint(self):
        executor=MigrationExecutor(connection)
        old=[('auctions','0003_demoauctionsession_demoauctionparticipant_and_more')]
        latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate(old)
            apps=executor.loader.project_state(old).apps
            user=executor.loader.project_state(latest).apps.get_model('accounts','User').objects.create(username='migration-owner',email='migration@example.test',password='!',role='SELLER')
            alias=uuid.uuid4();now=timezone.now()
            session=apps.get_model('auctions','DemoAuctionSession').objects.create(
                preview_reference=uuid.uuid4(),owner_id=user.pk,client_reference=uuid.uuid4(),configuration={},product_snapshot={},
                plan_revision=1,preview_revision=1,limits={},terms_digest='a'*64,status='OPEN',revision=3,bid_count=2,
                highest_amount='101000',leader_alias=alias,starts_at=now,ends_at=now+timedelta(hours=1),expires_at=now+timedelta(days=31))
            executor=MigrationExecutor(connection);executor.migrate(latest)
            upgraded=executor.loader.project_state(latest).apps.get_model('auctions','DemoAuctionSession').objects.get(pk=session.pk)
            self.assertEqual(upgraded.active_bid_count,2);self.assertEqual(upgraded.bid_count,2)
            self.assertEqual(upgraded.leader_alias,alias);self.assertEqual(upgraded.highest_amount,101000)
        finally:
            MigrationExecutor(connection).migrate(latest)
