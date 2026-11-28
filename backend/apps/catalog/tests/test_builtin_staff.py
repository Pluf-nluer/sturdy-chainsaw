# SPDX-License-Identifier: AGPL-3.0-only
"""Staff provisioning regression tests; native Saleor ORM is unavailable here."""
import ast
import os
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.test import SimpleTestCase


class StaffManager:
    """Deliberately has no create_superuser, like pinned Saleor's manager."""
    def __init__(self):
        self.user = None
        self.lookups = 0

    def select_for_update(self):
        self.lookups += 1
        return self

    def filter(self, *, email__iexact):
        self.email = email__iexact
        return self

    def first(self):
        return self.user


class BuiltinStaffTests(SimpleTestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[4] / 'scripts/provision_builtin_saleor.py'
        tree = ast.parse(path.read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'provision_staff')
        self.manager = StaffManager()
        manager = self.manager

        class User:
            objects = manager

            def __init__(self, *, email):
                self.email = email

        self.validate = MagicMock()
        self.command = MagicMock(side_effect=self.create_staff)
        namespace = dict(os=os, StringIO=StringIO, transaction=MagicMock(),
                         get_user_model=lambda: User, validate_email=validate_email,
                         validate_password=self.validate, call_command=self.command)
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
        self.provision = namespace['provision_staff']
        self.enterContext(patch.dict(os.environ, {
            'CXTRA_BUILTIN_DATA_ACK': 'CREATE_BUILTIN_DATA',
            'BUILTIN_SALEOR_ADMIN_EMAIL': 'retained-staff@example.test',
            'BUILTIN_SALEOR_ADMIN_PASSWORD': 'Retained-Staff-Password-1234',
        }))

    def create_staff(self, command, *, email, interactive, stdout, stderr, verbosity):
        self.assertEqual(command, 'createsuperuser')
        self.assertEqual(email, 'retained-staff@example.test')
        self.assertFalse(interactive)
        self.assertEqual(verbosity, 0)
        self.assertIsInstance(stdout, StringIO)
        self.assertIsInstance(stderr, StringIO)
        self.validate.assert_called_once()  # validation must precede creation
        password = os.environ['DJANGO_SUPERUSER_PASSWORD']
        self.manager.user = SimpleNamespace(is_active=True, is_staff=True,
            is_superuser=True, check_password=MagicMock(side_effect=lambda value: value == password))

    def test_new_staff_uses_native_command_and_verifies_result(self):
        self.provision()
        self.command.assert_called_once()
        self.manager.user.check_password.assert_called_once_with('Retained-Staff-Password-1234')
        self.assertFalse(hasattr(self.manager, 'create_superuser'))

    def test_second_run_does_not_recreate_or_reset(self):
        self.provision()
        original = self.manager.user
        self.provision()
        self.assertIs(self.manager.user, original)
        self.command.assert_called_once()

    def test_password_environment_is_restored_on_success_and_failure(self):
        for existing in (None, 'other-command-password'):
            for fails in (False, True):
                with self.subTest(existing=existing, fails=fails), patch.dict(os.environ):
                    if existing is None:
                        os.environ.pop('DJANGO_SUPERUSER_PASSWORD', None)
                    else:
                        os.environ['DJANGO_SUPERUSER_PASSWORD'] = existing
                    self.manager.user = None
                    self.validate.reset_mock()
                    self.command.side_effect = RuntimeError('command failed') if fails else self.create_staff
                    if fails:
                        with self.assertRaises(RuntimeError):
                            self.provision()
                    else:
                        self.provision()
                    self.assertEqual(os.environ.get('DJANGO_SUPERUSER_PASSWORD'), existing)

    def test_existing_invalid_staff_is_never_promoted_or_reset(self):
        for active, staff, superuser, valid in ((False, True, True, True),
                (True, False, False, True), (True, True, False, True), (True, True, True, False)):
            self.manager.user = SimpleNamespace(is_active=active, is_staff=staff,
                is_superuser=superuser, check_password=MagicMock(return_value=valid))
            with self.assertRaises(RuntimeError):
                self.provision()
        self.command.assert_not_called()

    def test_command_without_created_account_is_rejected(self):
        self.command.side_effect = None
        with self.assertRaises(RuntimeError):
            self.provision()

    def test_invalid_password_is_rejected_before_command(self):
        self.validate.side_effect = ValidationError('weak password')
        with self.assertRaises(ValidationError):
            self.provision()
        self.command.assert_not_called()

    def test_invalid_email_is_rejected_before_lookup(self):
        with patch.dict(os.environ, {'BUILTIN_SALEOR_ADMIN_EMAIL': 'invalid'}):
            with self.assertRaises(ValidationError):
                self.provision()
        self.assertEqual(self.manager.lookups, 0)
        self.command.assert_not_called()

    def test_confirmation_is_required_before_staff_lookup(self):
        with patch.dict(os.environ, {'CXTRA_BUILTIN_DATA_ACK': ''}):
            with self.assertRaises(RuntimeError):
                self.provision()
        self.assertEqual(self.manager.lookups, 0)
        self.command.assert_not_called()
