# SPDX-License-Identifier: AGPL-3.0-only
"""Existing auction proposals, publications and follows are never promoted by upgrade."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from . import test_previews as fixture
from .models import AuctionPlan, AuctionPlanEvent, AuctionPreview, AuctionPreviewFollow


class AuctionProvenanceMigrationTests(TransactionTestCase):
    info=fixture.AuctionPreviewTests.info
    config=fixture.AuctionPreviewTests.config
    create=fixture.AuctionPreviewTests.create
    change=fixture.AuctionPreviewTests.change
    approved=fixture.AuctionPreviewTests.approved
    publish=fixture.AuctionPreviewTests.publish
    follow=fixture.AuctionPreviewTests.follow
    def test_upgrade_keeps_existing_sources_and_history_demo(self):
        fixture.AuctionPreviewTests.setUpTestData.__func__(type(self));fixture.AuctionPreviewTests.setUp(self)
        plan=self.approved();publication,_=self.publish(plan);follow,_=self.follow(publication)
        digests=list(AuctionPlanEvent.objects.order_by('pk').values_list('digest',flat=True))
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('auctions','0004_demobidwithdrawalevent_demobidwithdrawalrequest_and_more')])
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(AuctionPlan.objects.get(pk=plan['id']).mode,'DEMO')
            self.assertEqual(list(AuctionPlanEvent.objects.order_by('pk').values_list('digest',flat=True)),digests)
            self.assertEqual(AuctionPreview.objects.get(pk=publication['id']).plan_id,int(plan['id']))
            self.assertTrue(AuctionPreviewFollow.objects.get(pk=follow['id']).active)
        finally:MigrationExecutor(connection).migrate(latest)
