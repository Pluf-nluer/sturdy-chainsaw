# SPDX-License-Identifier: AGPL-3.0-only
"""Adding report kinds preserves legacy private certificate context and its fixed sharing deadline."""
import uuid
from datetime import timedelta
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from apps.accounts.models import User


class BuyingReportMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_existing_public_and_private_cases_and_decisions(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [('moderation', '0002_alter_violationreport_options_and_more')]
        try:
            executor.migrate(old)
            apps = MigrationExecutor(connection).loader.project_state(old).apps
            Report = apps.get_model('moderation', 'ViolationReport')
            Decision = apps.get_model('moderation', 'ReportDecision')
            owner = User.objects.create(username='legacy_reporter', email='legacy@example.test', display_name='Reporter')
            operator = User.objects.create(username='legacy_operator', email='operator@example.test', display_name='Operator', role='ADMIN')
            deadline = timezone.now() + timedelta(days=12)
            context = {'source_kind': 'MANUAL_GRADING_RESULT', 'certificate_number': 'LEGACY-CERT', 'sharing_consent': True,
                       'sharing_expires_at': deadline.isoformat()}
            private = Report.objects.create(reporter_id=owner.pk, source_actor_id=operator.pk, target_kind='CERTIFICATE',
                target_reference='RESULT:1:card', client_reference=uuid.uuid4(), reason='SUSPECTED_FAKE',
                details='Original shared allegation.', source_context=context, private_expires_at=deadline,
                revision=2, status='IN_REVIEW', decision_reason='TRIAGE')
            public = Report.objects.create(reporter_id=owner.pk, subject_id=operator.pk, target_kind='USER', target_reference='STORE:1',
                client_reference=uuid.uuid4(), reason='FRAUD', details='Original public conduct report.')
            Decision.objects.create(report=private, actor_id=operator.pk, previous_status='OPEN', status='IN_REVIEW', reason='TRIAGE', revision=2)
            expected = list(Report.objects.order_by('id').values())
            expected_events = list(Decision.objects.values())
            MigrationExecutor(connection).migrate(latest)
            from .models import ViolationReport, ReportDecision
            self.assertEqual(list(ViolationReport.objects.order_by('id').values()), expected)
            self.assertEqual(list(ReportDecision.objects.values()), expected_events)
            self.assertIsNone(ViolationReport.objects.get(pk=public.pk).private_expires_at)
            self.assertEqual(ViolationReport.objects.get(pk=private.pk).private_expires_at, deadline)
        finally:
            MigrationExecutor(connection).migrate(latest)
