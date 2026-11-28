# SPDX-License-Identifier: AGPL-3.0-only
import importlib
from types import SimpleNamespace
from django.apps import apps
from django.db import connection
from django.test import TestCase
from apps.accounts.models import User, Address
from apps.accounts.services import save_address
from apps.core.errors import DomainError


class DefaultAddressTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('customer_default', 'customer-default@example.test', 'Example-password-1234', display_name='Customer')
        self.request = SimpleNamespace(user=self.user)
        self.values = dict(recipient='Amber Collector', street_line1='1 Sample Street', city='Ho Chi Minh City', country='VN')

    def test_first_address_is_default_and_user_can_switch(self):
        save_address(self.request, **self.values)
        first = Address.objects.get(user=self.user)
        self.assertTrue(first.is_default)
        save_address(self.request, label='Other', **self.values)
        second = Address.objects.exclude(pk=first.pk).get()
        self.assertFalse(second.is_default)
        save_address(self.request, address_id=second.pk, is_default=True)
        first.refresh_from_db(); second.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_foreign_address_cannot_replace_default(self):
        save_address(self.request, **self.values)
        other = User.objects.create_user('other_default', 'other-default@example.test', 'Example-password-1234', display_name='Customer')
        foreign = Address.objects.create(user=other, **self.values)
        with self.assertRaises(DomainError):
            save_address(self.request, address_id=foreign.pk, is_default=True)
        self.assertTrue(Address.objects.get(user=self.user).is_default)
        foreign.refresh_from_db(); self.assertFalse(foreign.is_default)

    def test_upgrade_only_fills_missing_default_and_is_repeatable(self):
        first = Address.objects.create(user=self.user, **self.values)
        Address.objects.create(user=self.user, **self.values)
        other = User.objects.create_user('retained_default', 'retained-default@example.test', 'Example-password-1234', display_name='Customer')
        Address.objects.create(user=other, **self.values)
        retained = Address.objects.create(user=other, is_default=True, **self.values)
        upgrade = importlib.import_module('apps.accounts.migrations.0010_default_address').forward
        schema_editor = SimpleNamespace(connection=connection)
        upgrade(apps, schema_editor); upgrade(apps, schema_editor)
        self.assertEqual(Address.objects.get(user=self.user, is_default=True).pk, first.pk)
        self.assertEqual(Address.objects.get(user=other, is_default=True).pk, retained.pk)
        first.refresh_from_db(); self.assertEqual(first.street_line1, self.values['street_line1'])
