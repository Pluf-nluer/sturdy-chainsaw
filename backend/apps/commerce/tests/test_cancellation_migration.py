# SPDX-License-Identifier: AGPL-3.0-only
"""Run audit-width upgrade and safe/unsafe reversals on the disposable test DB."""
import uuid
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class CancellationAuditMigrationTests(TransactionTestCase):
    before = [('commerce', '0021_orderreceiptconfirmation_review_window_days')]
    after = [('commerce', '0022_expand_cancellation_event_reason')]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_upgrade_preserves_history_and_unsafe_reverse_is_rejected_without_truncation(self):
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            old = self.migrate(self.before)
            User = old.get_model('accounts', 'User')
            Placement = old.get_model('commerce', 'OrderPlacement')
            Request = old.get_model('commerce', 'OrderCancellationRequest')
            Event = old.get_model('commerce', 'OrderCancellationEvent')
            user = User.objects.create(username='jordan_atkinson', email='jordan.atkinson@fuzcake.set', display_name='Jordan Atkinson', password='!')
            placement = Placement.objects.create(user_id=user.pk, client_reference=uuid.uuid4(), digest='a'*64, checkout_id='isolated-migration-checkout', checkout_token=uuid.uuid4(), channel_slug='isolated-migration', state='CREATED', expected_total='100', currency='VND', terms_snapshot={})
            now = timezone.now()
            inquiry = Request.objects.create(placement_id=placement.pk, requester_id=user.pk, requester_kind='CUSTOMER', client_reference=uuid.uuid4(), digest='b'*64, reason='CHANGED_MIND', context={}, status='OPEN', native_status='UNCONFIRMED', native_updated_at=now, observed_at=now)
            original = Event.objects.create(request_id=inquiry.pk, actor_id=user.pk, client_reference=uuid.uuid4(), digest='c'*64, status='OPEN', reason='OPEN', revision=1, message='Please review this cancellation request.')
            preserved = (original.reason, original.message, original.client_reference, original.digest)
            upgraded = self.migrate(self.after)
            Event = upgraded.get_model('commerce', 'OrderCancellationEvent')
            self.assertEqual(Event._meta.get_field('reason').max_length, 64)
            saved = Event.objects.get(pk=original.pk)
            self.assertEqual((saved.reason,saved.message,saved.client_reference,saved.digest), preserved)
            longer = Event.objects.create(request_id=inquiry.pk, actor_id=user.pk, client_reference=uuid.uuid4(), digest='d'*64, status='AWAITING_NATIVE_CANCELLATION', reason='ADMIN_AWAITING_NATIVE_CANCELLATION', revision=2)
            with self.assertRaisesRegex(RuntimeError, 'do not truncate audit history'):
                self.migrate(self.before)
            self.assertEqual(Event.objects.get(pk=longer.pk).reason, 'ADMIN_AWAITING_NATIVE_CANCELLATION')
            self.assertEqual(Event.objects.get(pk=original.pk).message, preserved[1])
            # Removing only this test's long fixture proves that reversal is
            # permitted when it cannot discard an audit value.
            Event.objects.filter(pk=longer.pk).delete()
            reverted = self.migrate(self.before)
            self.assertEqual(reverted.get_model('commerce','OrderCancellationEvent')._meta.get_field('reason').max_length, 32)
        finally:
            self.migrate(latest)
