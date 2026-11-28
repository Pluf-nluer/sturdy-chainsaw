# SPDX-License-Identifier: AGPL-3.0-only
"""Legacy allegation and decision history survive the new context and private-expiry fields."""
from types import SimpleNamespace
import uuid
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from . import tests as fixture, services as s
from .models import ViolationReport,ReportDecision


class ReportContextMigrationTests(TransactionTestCase):
    def test_legacy_public_case_and_decision_keep_original_data(self):
        fixture.ViolationReportTests.setUpTestData.__func__(type(self));fixture.ViolationReportTests.setUp(self)
        row,_=s.submit(SimpleNamespace(context=SimpleNamespace(user=self.buyer)),'PRODUCT','saleor-card','COUNTERFEIT','Original private allegation.',uuid.uuid4())
        s.decide(SimpleNamespace(user=self.admin),row.pk,1,'IN_REVIEW','TRIAGE')
        deadline=row.created_at;nonce=row.client_reference;executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('moderation','0001_initial')]);MigrationExecutor(connection).migrate(latest)
            upgraded=ViolationReport.objects.get(pk=row.pk)
            self.assertEqual(upgraded.source_context,{});self.assertIsNone(upgraded.source_actor_id);self.assertIsNone(upgraded.private_expires_at)
            self.assertEqual(upgraded.subject_id,self.seller.pk);self.assertEqual(upgraded.details,'Original private allegation.')
            self.assertEqual(upgraded.client_reference,nonce);self.assertEqual(upgraded.created_at,deadline);self.assertEqual(upgraded.revision,2)
            self.assertEqual(ReportDecision.objects.get(report=upgraded).status,'IN_REVIEW')
        finally:MigrationExecutor(connection).migrate(latest)
