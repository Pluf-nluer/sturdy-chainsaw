# SPDX-License-Identifier: AGPL-3.0-only
"""One-time import of legacy credentials into the single builtin profile."""
from pathlib import Path
import tempfile
import unittest
from init_env import initialize
from env_files import read_env

ROOT=Path(__file__).resolve().parents[1]


class BuiltinMigrationTests(unittest.TestCase):
    def fixture(self, directory):
        root=Path(directory)
        (root/'.env.template').write_text('COMPOSE_PROJECT_NAME=cxtra\nBUILTIN_FRONTEND_HOST_PORT=0\n')
        (root/'.env.fuzcake.template').write_bytes((ROOT/'.env.fuzcake.template').read_bytes())
        return root

    def test_old_unified_and_local_saleor_credentials_are_imported_without_rotation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            (root/'.env').write_text('COMPOSE_PROJECT_NAME=custom\nFRONTEND_LICENSE_HOST_PORT=5012\nPOLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES=BUYER,SELLER\n')
            (root/'.env.license-e2e').write_text('DEMO_BUYER_PASSWORD=Keep-Customer-Password-1234\nDEMO_ADMIN_PASSWORD=Keep-Admin-Password-1234\n')
            (root/'.env.local').write_text('LOCAL_CUSTOMER_PASSWORD=Do-not-prefer-this-1234\nLOCAL_SALEOR_ADMIN_EMAIL=existing-staff@example.test\nLOCAL_SALEOR_ADMIN_PASSWORD=Keep-Staff-Password-1234\nLOCAL_SALEOR_APP_TOKEN='+'t'*30+'\n')
            initialize(root)
            values=read_env(root/'.env.fuzcake')
            self.assertEqual(values['BUILTIN_CUSTOMER_PASSWORD'],'Keep-Customer-Password-1234')
            self.assertEqual(values['BUILTIN_ADMIN_PASSWORD'],'Keep-Admin-Password-1234')
            self.assertEqual(values['BUILTIN_SALEOR_ADMIN_EMAIL'],'existing-staff@example.test')
            self.assertEqual(values['BUILTIN_SALEOR_ADMIN_PASSWORD'],'Keep-Staff-Password-1234')
            self.assertEqual(values['BUILTIN_CATALOG_APP_TOKEN'],'t'*30)
            runtime=read_env(root/'.env')
            self.assertEqual(runtime['BUILTIN_FRONTEND_HOST_PORT'],'5012')
            self.assertEqual(runtime['POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES'],'CUSTOMER,SELLER')
            self.assertFalse((root/'.env.local').exists());self.assertFalse((root/'.env.license-e2e').exists())
            self.assertEqual(len(list((root/'.local/config-migration').glob('*.backup'))),2)
            before=(root/'.env.fuzcake').read_bytes();initialize(root)
            self.assertEqual((root/'.env.fuzcake').read_bytes(),before)

    def test_canonical_values_win_and_enabled_local_admin_is_migrated(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            (root/'.env.fuzcake').write_text('BUILTIN_CUSTOMER_PASSWORD=Canonical-Password-1234\n')
            (root/'.env.local').write_text('LOCAL_CUSTOMER_PASSWORD=Older-Password-1234\nLOCAL_ADMIN_ENABLED=true\nLOCAL_ADMIN_USERNAME=retained_admin\nLOCAL_ADMIN_PASSWORD=Local-Admin-Password-1234\n')
            initialize(root)
            values=read_env(root/'.env.fuzcake')
            self.assertEqual(values['BUILTIN_CUSTOMER_PASSWORD'],'Canonical-Password-1234')
            self.assertEqual(values['BUILTIN_ADMIN_USERNAME'],'retained_admin')
            self.assertEqual(values['BUILTIN_ADMIN_PASSWORD'],'Local-Admin-Password-1234')

    def test_legacy_duplicates_are_not_archived_or_silently_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            path=root/'.env.local';original='LOCAL_SALEOR_ADMIN_PASSWORD=first\nLOCAL_SALEOR_ADMIN_PASSWORD=second\n';path.write_text(original)
            with self.assertRaises(ValueError):initialize(root)
            self.assertEqual(path.read_text(),original)

    def test_new_profile_has_sample_login_comments_and_private_independent_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory);initialize(root)
            text=(root/'.env.fuzcake').read_text();values=read_env(root/'.env.fuzcake')
            self.assertIn('john.atkinson@fuzcake.set',text);self.assertIn('rebecca.knight@fuzcake.set',text)
            tokens=[values[k] for k in ('BUILTIN_CATALOG_APP_TOKEN','BUILTIN_ORDERS_APP_TOKEN','BUILTIN_SHIPPING_APP_TOKEN')]
            self.assertEqual(len(set(tokens)),3);self.assertTrue(all(len(t)==30 for t in tokens))

    def test_quoted_role_allowlist_remains_valid_after_upgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            (root/'.env').write_text('POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES="BUYER,SELLER"\n')
            initialize(root)
            self.assertIn('POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES="CUSTOMER,SELLER"',(root/'.env').read_text())

    def test_runtime_environment_name_migrates_without_downgrading_production(self):
        for settings, expected in (
            ('CXTRA_ENVIRONMENT=production\n', 'production'),
            ('CXTRA_ENVIRONMENT=local\nFUZZY_PANCAKE_ENVIRONMENT=production\n', 'production'),
        ):
            with self.subTest(settings=settings), tempfile.TemporaryDirectory() as directory:
                root = self.fixture(directory)
                path = root / '.env'
                path.write_text(settings)
                initialize(root)
                runtime = read_env(path)
                self.assertEqual(runtime['FUZZY_PANCAKE_ENVIRONMENT'], expected)
                self.assertNotIn('CXTRA_ENVIRONMENT', runtime)
                before = path.read_bytes()
                initialize(root)
                self.assertEqual(path.read_bytes(), before)

    def test_obsolete_templates_are_retired_after_new_profile_is_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            (root/'.env.local.template').write_text('LOCAL_SALEOR_ADMIN_PASSWORD=__GENERATE__\n')
            initialize(root)
            self.assertFalse((root/'.env.local.template').exists())
            self.assertTrue((root/'.env.fuzcake.template').exists())
            self.assertTrue((root/'.env.fuzcake').exists())
            self.assertEqual(len(list((root/'.local/config-migration').glob('*.backup'))),1)

    def test_blank_or_placeholder_canonical_values_accept_matching_legacy_without_duplicates(self):
        for value in ('','__GENERATE__'):
            with tempfile.TemporaryDirectory() as directory:
                root=self.fixture(directory)
                (root/'.env.fuzcake').write_text('BUILTIN_SALEOR_ADMIN_PASSWORD='+value+'\n')
                (root/'.env.local').write_text('LOCAL_SALEOR_ADMIN_PASSWORD=Retained-Staff-Password-1234\n')
                initialize(root)
                self.assertEqual(read_env(root/'.env.fuzcake')['BUILTIN_SALEOR_ADMIN_PASSWORD'],'Retained-Staff-Password-1234')

    def test_copied_template_placeholders_generate_once_without_changing_real_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            (root/'.env.fuzcake').write_bytes((root/'.env.fuzcake.template').read_bytes())
            initialize(root)
            self.assertNotIn('__GENERATE__',(root/'.env.fuzcake').read_text())
            before=(root/'.env.fuzcake').read_bytes();initialize(root)
            self.assertEqual((root/'.env.fuzcake').read_bytes(),before)
