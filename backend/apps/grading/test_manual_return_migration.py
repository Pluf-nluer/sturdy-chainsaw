# SPDX-License-Identifier: AGPL-3.0-only
"""Legacy return requests and timelines preserve their original demonstration provenance."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from . import test_returns as fixture
from .models import GradingReturnRequest as Request, GradingReturnEvent as Event


class ReturnProvenanceMigrationTests(TransactionTestCase):
    req=fixture.GradingReturnTests.req
    raw=fixture.GradingReturnTests.raw
    confirm_intake=fixture.GradingReturnTests.confirm_intake
    proof=fixture.GradingReturnTests.proof
    dispatch_values=fixture.GradingReturnTests.dispatch_values
    dispatch=fixture.GradingReturnTests.dispatch
    input=fixture.GradingReturnTests.input
    record=fixture.GradingReturnTests.record
    decide=fixture.GradingReturnTests.decide
    ready=fixture.GradingReturnTests.ready
    create=fixture.GradingReturnTests.create
    progress=fixture.GradingReturnTests.progress
    def test_upgrade_preserves_private_legacy_request_and_audit(self):
        fixture.GradingReturnTests.setUpTestData.__func__(type(self));fixture.GradingReturnTests.setUp(self)
        self.ready();row,_=self.create();self.progress(row,'PACKED')
        before=Request.objects.get().address_snapshot;digests=list(Event.objects.order_by('pk').values_list('digest',flat=True))
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('grading','0008_alter_gradingresult_options_and_more')])
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(Request.objects.get().mode,'DEMO');self.assertEqual(Request.objects.get().address_snapshot,before)
            self.assertEqual(list(Event.objects.order_by('pk').values_list('digest',flat=True)),digests)
            self.assertFalse(Event.objects.exclude(evidence_reference=None).exists())
        finally:MigrationExecutor(connection).migrate(latest)
