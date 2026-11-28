# SPDX-License-Identifier: AGPL-3.0-only
import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from configure_builtin_setup import configure,KEYS
from init_env import initialize_env


class BuiltinWorkflowTests(unittest.TestCase):
    def test_only_confirmed_profile_enables_workflows_and_preserves_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);env=root/'.env';env.write_text('DJANGO_SECRET_KEY=keep-me\nPOLICY_WAREHOUSE_ENABLED=false\nKEEP=value\n')
            with patch.dict(os.environ,{'CXTRA_BUILTIN_ACK':''}):
                with self.assertRaises(ValueError):configure(root)
            with patch.dict(os.environ,{'CXTRA_BUILTIN_ACK':'ENABLE_BUILTIN_WORKFLOWS'}):configure(root)
            content=env.read_text();self.assertIn('DJANGO_SECRET_KEY=keep-me',content);self.assertIn('KEEP=value',content)
            for key in KEYS:self.assertIn(key+'=true',content)
            with patch.dict(os.environ,{'CXTRA_BUILTIN_ACK':'ENABLE_BUILTIN_WORKFLOWS'}):configure(root)
            self.assertEqual(env.read_text(),content)

    def test_shipping_token_has_pinned_raw_token_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'.env.builtin.template').write_text('BUILTIN_SHIPPING_APP_TOKEN=__GENERATE__\n')
            initialize_env(root,'.env.builtin.template','.env.builtin')
            token=(root/'.env.builtin').read_text().strip().split('=')[1]
            self.assertEqual(len(token),30)

    def test_required_intake_text_is_filled_but_operator_text_is_preserved(self):
        from configure_builtin_setup import REQUIRED_TEXT
        for empty in ('', '""', "''"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/'.env').write_text(
                    'POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS=' + empty + '\n'
                    'POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE=Operator-owned terms\n')
                with patch.dict(os.environ, {'CXTRA_BUILTIN_ACK': 'ENABLE_BUILTIN_WORKFLOWS'}):
                    configure(root)
                result = (root/'.env').read_text()
                self.assertIn('POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS=' + REQUIRED_TEXT['POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS'], result)
                self.assertIn('POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE=Operator-owned terms', result)


    def test_unpaid_cod_configuration_fills_empty_terms_and_preserves_operator_terms(self):
        from env_files import read_env
        for text in ('', '""', "''", 'Operator payment-on-delivery terms'):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/'.env').write_text('POLICY_ORDERS_COD_ENABLED=false\n'
                    'POLICY_ORDERS_HISTORY_ENABLED=false\n'
                    'POLICY_ORDERS_COD_INSTRUCTIONS=' + text + '\n'
                    'POLICY_ORDER_GOVERNANCE_HELD_TRANSFER_ENABLED=false\n')
                with patch.dict(os.environ, {'CXTRA_BUILTIN_ACK': 'ENABLE_BUILTIN_WORKFLOWS'}):
                    configure(root)
                values = read_env(root/'.env')
                self.assertEqual(values['POLICY_ORDERS_COD_ENABLED'], 'true')
                self.assertEqual(values['POLICY_ORDERS_HISTORY_ENABLED'], 'true')
                self.assertEqual(values['POLICY_ORDER_GOVERNANCE_HELD_TRANSFER_ENABLED'], 'false')
                if text.startswith('Operator'):
                    self.assertEqual(values['POLICY_ORDERS_COD_INSTRUCTIONS'], text)
                else:
                    self.assertIn('does not confirm payment', values['POLICY_ORDERS_COD_INSTRUCTIONS'])

    def test_duplicate_env_keys_rejected_before_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root/'.env'
            original = 'POLICY_WAREHOUSE_ENABLED=false\nPOLICY_WAREHOUSE_ENABLED=true\n'
            path.write_text(original)
            with patch.dict(os.environ, {'CXTRA_BUILTIN_ACK': 'ENABLE_BUILTIN_WORKFLOWS'}):
                with self.assertRaises(ValueError): configure(root)
            self.assertEqual(path.read_text(), original)
