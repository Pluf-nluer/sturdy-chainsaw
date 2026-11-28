# SPDX-License-Identifier: AGPL-3.0-only
"""Verify address revision checks under the actual PostgreSQL owner lock."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest import skipUnless

from django.db import connection, connections
from django.test import TransactionTestCase, override_settings

from apps.accounts.models import Address, User
from apps.accounts.services import save_address
from apps.core.errors import DomainError


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locks are required.')
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AddressConcurrencyTests(TransactionTestCase):
    def test_same_revision_allows_only_one_editor(self):
        user=User.objects.create_user('rowan','rowan@orchard.test','Orchard-password-493!',display_name='Rowan Grove')
        row=Address.objects.create(user=user,recipient='Rowan Grove',street_line1='12 Fuzzy Future Street',city='Orchard',country='VN',is_default=True)
        barrier=Barrier(2)

        def edit(label):
            try:
                actor=User.objects.get(pk=user.pk)
                barrier.wait(timeout=10)
                try:
                    save_address(SimpleNamespace(user=actor),address_id=row.pk,expected_updated_at=row.updated_at,label=label)
                    return 'OK'
                except DomainError as error:
                    return error.code.value
            finally:
                connections['default'].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(edit,label) for label in ('Home','Studio')]
            results=[future.result(timeout=20) for future in futures]
        self.assertCountEqual(results,['OK','CONFLICT'])
        row.refresh_from_db();self.assertIn(row.label,('Home','Studio'))
        self.assertEqual(Address.objects.filter(user=user,is_default=True).count(),1)
