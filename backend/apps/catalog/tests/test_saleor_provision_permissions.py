# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise native setup control flow with password hashing and a stub Saleor ORM."""
import ast
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.contrib.auth.hashers import check_password, make_password
from django.test import SimpleTestCase


class ProvisionPermissionTests(SimpleTestCase):
    """Only a credential-matched historical local app may receive the new grant."""

    def setUp(self):
        self.raw = 'p' * 30
        self.app = SimpleNamespace(is_active=True, removed_at=None, permissions=MagicMock())
        self.grants = {1, 2}
        self.app.permissions.values_list.side_effect = lambda *args, **kwargs: list(self.grants)
        self.app.permissions.add.side_effect = lambda permission: self.grants.add(permission.pk)
        self.apps = MagicMock()
        query = self.apps.objects.select_for_update.return_value.filter.return_value
        query.count.return_value = 1
        query.first.return_value = self.app
        self.token = SimpleNamespace(auth_token=make_password(self.raw))
        self.tokens = MagicMock()
        self.tokens.objects.select_for_update.return_value.filter.return_value = [self.token]
        self.user = SimpleNamespace(is_active=True, is_staff=True, is_superuser=True,
                                    check_password=lambda value: value == 'existing-password')
        users = MagicMock()
        users.objects.filter.return_value.first.return_value = self.user
        permissions = MagicMock()
        self.permission_rows = {name: SimpleNamespace(pk=index) for index, name in enumerate(
            ('manage_products', 'manage_channels', 'manage_product_types_and_attributes'), 1)}
        permissions.objects.get.side_effect = lambda **values: self.permission_rows[values['codename']]
        self.transaction = MagicMock()
        self.transaction.on_commit.side_effect = lambda callback: callback()
        self.cache = MagicMock()
        self.create_user = MagicMock()
        namespace = dict(os=os, settings=SimpleNamespace(DEBUG=True), transaction=self.transaction,
                         get_user_model=lambda: users, App=self.apps, AppToken=self.tokens,
                         Permission=permissions, check_password=check_password, cache=self.cache,
                         create_app_cache_key_from_token=lambda value: 'opaque-token-key',
                         validate_password=MagicMock(), call_command=self.create_user, io=io)
        path = Path(__file__).resolve().parents[4] / 'scripts/provision_builtin_saleor.py'
        tree = ast.parse(path.read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'upgrade_legacy_catalog')
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), 'exec'), namespace)
        self.provision = namespace['upgrade_legacy_catalog']
        self.enterContext(patch.dict(os.environ, {
            'FUZZY_PANCAKE_ENVIRONMENT': 'local', 'NGROK_ENDPOINT': '', 'LOCAL_SALEOR_SETUP_ENABLED': 'true',
            'LOCAL_SALEOR_ADMIN_EMAIL': 'staff@example.test', 'LOCAL_SALEOR_ADMIN_PASSWORD': 'existing-password',
            'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA','BUILTIN_CATALOG_APP_TOKEN': self.raw, 'SALEOR_APP_TOKEN': self.raw}))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def test_matching_legacy_app_upgrades_once_without_credential_rotation(self):
        original_hash = self.token.auth_token
        self.provision()
        self.provision()
        self.assertEqual(self.grants, {1, 2, 3})
        self.app.permissions.add.assert_called_once_with(self.permission_rows['manage_product_types_and_attributes'])
        self.assertEqual(self.token.auth_token, original_hash)
        self.tokens.objects.create.assert_not_called()
        self.create_user.assert_not_called()
        self.cache.delete.assert_called_with('opaque-token-key')
        self.assertNotIn(self.raw, self.output.getvalue())

    def test_wrong_missing_or_duplicate_token_never_upgrades(self):
        for tokens in ([], [SimpleNamespace(auth_token=make_password('other'))], [self.token, self.token]):
            with self.subTest(count=len(tokens)):
                self.tokens.objects.select_for_update.return_value.filter.return_value = tokens
                with self.assertRaises(RuntimeError):
                    self.provision()
                self.app.permissions.add.assert_not_called()
                self.cache.delete.assert_not_called()

    def test_other_grants_inactive_removed_or_duplicate_apps_are_rejected(self):
        for grants in ({1}, {1, 2, 4}, {1, 2, 3, 4}):
            self.grants = grants
            with self.assertRaises(RuntimeError):
                self.provision()
        self.grants = {1, 2}
        self.app.is_active = False
        with self.assertRaises(RuntimeError):
            self.provision()
        self.app.is_active = True
        self.app.removed_at = 'removed'
        with self.assertRaises(RuntimeError):
            self.provision()
        self.app.removed_at = None
        self.apps.objects.select_for_update.return_value.filter.return_value.count.return_value = 2
        with self.assertRaises(RuntimeError):
            self.provision()
        self.app.permissions.add.assert_not_called()

    def test_unconfirmed_migration_fails_before_db_and_different_external_token_is_untouched(self):
        with patch.dict(os.environ, {'CXTRA_BUILTIN_DATA_ACK':''}),self.assertRaises(RuntimeError):self.provision()
        self.transaction.atomic.assert_not_called()
        with patch.dict(os.environ,{'SALEOR_APP_TOKEN':'different-external-token'}):self.provision()
        self.transaction.atomic.assert_not_called()

    def test_no_legacy_app_does_not_create_a_duplicate_integration(self):
        query=self.apps.objects.select_for_update.return_value.filter.return_value
        query.count.return_value=0;query.first.return_value=None
        self.provision()
        self.apps.objects.create.assert_not_called();self.tokens.objects.create.assert_not_called()

    def test_unsupported_historical_length_does_not_rotate_tokens_or_grants(self):
        with patch.dict(os.environ,{'SALEOR_APP_TOKEN':'a'*64,'BUILTIN_CATALOG_APP_TOKEN':'a'*64}):
            with self.assertRaises(RuntimeError):self.provision()
        self.transaction.atomic.assert_not_called()
        self.tokens.objects.create.assert_not_called();self.app.permissions.add.assert_not_called()

    def test_matching_legacy_app_is_adopted_when_runtime_token_was_not_synced(self):
        with patch.dict(os.environ,{'SALEOR_APP_TOKEN':''}):
            self.assertTrue(self.provision())
        self.assertEqual(self.grants,{1,2,3})
        self.tokens.objects.create.assert_not_called()
