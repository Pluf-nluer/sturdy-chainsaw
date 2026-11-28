# SPDX-License-Identifier: AGPL-3.0-only
"""Upgrade existing identities/inquiries without changing credentials or links."""
import uuid
from django.contrib.auth.hashers import make_password, check_password
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class CustomerUpgradeTests(TransactionTestCase):
    def test_existing_password_and_order_inquiry_survive_role_rename(self):
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        old=[('accounts','0008_identityevidenceimage_identityevidencecontent_and_more'),
             ('commerce','0017_storedeliveryoption_checkoutsellerdelivery_and_more')]
        try:
            executor.migrate(old);apps=executor.loader.project_state(old).apps
            password=make_password('Retained-Customer-Password-1234')
            user=apps.get_model('accounts','User').objects.create(username='upgrade_customer',email='upgrade@example.test',role='BUYER',password=password,display_name='Retained Customer')
            order=apps.get_model('commerce','OrderPlacement').objects.create(user_id=user.pk,
                client_reference=uuid.uuid4(),digest='a'*64,checkout_id='existing-checkout',checkout_token=uuid.uuid4(),
                channel_slug='existing-channel',expected_total='100000',currency='VND',terms_snapshot={})
            inquiry=apps.get_model('commerce','OrderCancellationRequest').objects.create(placement_id=order.pk,
                requester_id=user.pk,requester_kind='BUYER',client_reference=uuid.uuid4(),digest='b'*64,
                reason='CHANGED_MIND',message='Keep the original private message',context={},
                native_status='UNFULFILLED',native_updated_at=timezone.now(),observed_at=timezone.now())
            executor=MigrationExecutor(connection);executor.migrate(latest)
            apps=executor.loader.project_state(latest).apps
            upgraded=apps.get_model('accounts','User').objects.get(pk=user.pk)
            retained=apps.get_model('commerce','OrderCancellationRequest').objects.get(pk=inquiry.pk)
            self.assertEqual(upgraded.role,'CUSTOMER');self.assertEqual(upgraded.password,password)
            self.assertTrue(check_password('Retained-Customer-Password-1234',upgraded.password))
            self.assertEqual(retained.requester_kind,'CUSTOMER');self.assertEqual(retained.requester_id,user.pk)
            self.assertEqual(retained.placement_id,order.pk);self.assertEqual(retained.message,inquiry.message)
        finally:
            MigrationExecutor(connection).migrate(latest)
