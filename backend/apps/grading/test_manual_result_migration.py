# SPDX-License-Identifier: AGPL-3.0-only
"""Upgrade preserves legacy demo reports and their immutable owner decisions."""
import uuid
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from . import test_results as fixture
from .models import Submission, BatchMember


class ManualResultMigrationTests(TransactionTestCase):
    req=fixture.GradingResultTests.req
    raw=fixture.GradingResultTests.raw
    confirm_intake=fixture.GradingResultTests.confirm_intake
    proof=fixture.GradingResultTests.proof
    dispatch_values=fixture.GradingResultTests.dispatch_values
    dispatch=fixture.GradingResultTests.dispatch

    def test_legacy_report_and_decision_remain_demo_after_upgrade(self):
        fixture.GradingResultTests.setUpTestData.__func__(type(self))
        fixture.GradingResultTests.setUp(self)
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        old=[('grading','0007_gradingreturnrequest_gradingreturnevent_and_more')]
        payload={'received_at':'2026-01-01T00:00:00+00:00','cards':[{'reference':'actual-1','grade':'9'}]}
        try:
            executor.migrate(old)
            apps=executor.loader.project_state(old).apps
            report=apps.get_model('grading','GradingResult').objects.create(
                submission_id=self.id,member_id=BatchMember.objects.get(submission_id=self.id).pk,
                client_reference=uuid.uuid4(),digest='a'*64,version=1,submission_revision=7,payload=payload,
                unresolved_issues=[],internal_note='Private legacy note.',recorded_by_id=self.operator.pk)
            decision=apps.get_model('grading','GradingResultDecision').objects.create(
                result_id=report.pk,owner_id=self.owner.pk,client_reference=uuid.uuid4(),digest='b'*64,
                decision='CONFIRM',requested_action='HOLD',message='Legacy acknowledgment.',submission_revision=8)
            executor=MigrationExecutor(connection);executor.migrate(latest)
            upgraded=executor.loader.project_state(latest).apps.get_model('grading','GradingResult').objects.get(pk=report.pk)
            self.assertEqual(upgraded.mode,'DEMO');self.assertIsNone(upgraded.evidence_reference);self.assertFalse(upgraded.records_checked)
            self.assertEqual(upgraded.payload,payload);self.assertEqual(upgraded.digest,'a'*64)
            receipt=executor.loader.project_state(latest).apps.get_model('grading','GradingResultDecision').objects.get(pk=decision.pk)
            self.assertEqual(receipt.digest,'b'*64);self.assertEqual(receipt.result_id,upgraded.pk)
        finally:
            MigrationExecutor(connection).migrate(latest)
