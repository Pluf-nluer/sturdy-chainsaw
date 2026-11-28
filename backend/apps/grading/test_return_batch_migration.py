# SPDX-License-Identifier: AGPL-3.0-only
"""Adding actual return parcel ledgers never converts legacy demo results or modifies outbound manifests."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from . import test_results as fixture
from .models import Submission, GradingBatch, GradingResult


class ReturnBatchMigrationTests(TransactionTestCase):
    req = fixture.GradingResultTests.req
    raw = fixture.GradingResultTests.raw
    confirm_intake = fixture.GradingResultTests.confirm_intake
    proof = fixture.GradingResultTests.proof
    dispatch_values = fixture.GradingResultTests.dispatch_values
    dispatch = fixture.GradingResultTests.dispatch
    error = fixture.GradingResultTests.error
    input = fixture.GradingResultTests.input

    def test_legacy_demo_result_and_outbound_data_survive_without_new_return_records(self):
        fixture.GradingResultTests.setUpTestData.__func__(type(self))
        fixture.GradingResultTests.setUp(self)
        fixture.GradingResultTests.record(self)
        expected_submissions = list(Submission.objects.order_by('id').values())
        expected_batch = GradingBatch.objects.values().get(pk=self.batch['id'])
        expected_result = GradingResult.objects.values().get(submission_id=self.id)
        executor = MigrationExecutor(connection); latest = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('grading','0010_gradinglistingrequest_gradinglistingevent_and_more')])
            MigrationExecutor(connection).migrate(latest)
            from .models import GradingReturnBatch, GradingReturnBatchEvent
            self.assertEqual(list(Submission.objects.order_by('id').values()),expected_submissions)
            self.assertEqual(GradingBatch.objects.values().get(pk=self.batch['id']),expected_batch)
            self.assertEqual(GradingResult.objects.values().get(submission_id=self.id),expected_result)
            self.assertEqual(GradingResult.objects.get(submission_id=self.id).mode,'DEMO')
            self.assertFalse(GradingReturnBatch.objects.exists()); self.assertFalse(GradingReturnBatchEvent.objects.exists())
        finally:
            MigrationExecutor(connection).migrate(latest)
