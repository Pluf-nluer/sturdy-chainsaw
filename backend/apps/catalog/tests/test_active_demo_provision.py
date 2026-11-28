# SPDX-License-Identifier: AGPL-3.0-only
"""Verify the operator-confirmed app-only provisioning against native permission names."""
import ast
import io
import os
from pathlib import Path
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from django.contrib.auth.hashers import make_password,check_password
from django.test import SimpleTestCase,override_settings


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ActiveIntegrationProvisionTests(SimpleTestCase):
    def setUp(self):
        self.apps=MagicMock();self.tokens=MagicMock();self.permissions=MagicMock()
        self.apps.objects.select_for_update.return_value.filter.return_value.count.return_value=0
        self.apps.objects.select_for_update.return_value.filter.return_value.first.return_value=None
        self.tokens.objects.select_for_update.return_value.filter.return_value=[]
        self.rows={};self.grants=[]
        def permission(**values):
            key=(values['content_type__app_label'],values['codename']);self.grants.append(key)
            return SimpleNamespace(pk=key)
        self.permissions.objects.get.side_effect=permission
        self.transaction=MagicMock();self.transaction.on_commit.side_effect=lambda cb:cb()
        self.cache=MagicMock()
        namespace=dict(os=os,provision_staff=MagicMock(),upgrade_legacy_catalog=MagicMock(),transaction=self.transaction,App=self.apps,AppToken=self.tokens,Permission=self.permissions,
            check_password=check_password,cache=self.cache,create_app_cache_key_from_token=lambda value:'sample-'+value)
        path=Path(__file__).resolve().parents[4]/'scripts/provision_builtin_saleor.py'
        tree=ast.parse(path.read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='provision')
        exec(compile(ast.Module(body=[function],type_ignores=[]),str(path),'exec'),namespace)
        self.provision=namespace['provision']
        self.adopt=namespace['upgrade_legacy_catalog']
        self.enterContext(patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA',
            'BUILTIN_CATALOG_APP_TOKEN':'a'*30,'BUILTIN_ORDERS_APP_TOKEN':'b'*30,'BUILTIN_SHIPPING_APP_TOKEN':'c'*30,
            'SALEOR_APP_TOKEN':'','SALEOR_ORDERS_APP_TOKEN':'','SALEOR_SHIPPING_APP_TOKEN':'','FUZZY_PANCAKE_ENVIRONMENT':'production','NGROK_ENDPOINT':'https://public.example.test'}))
        self.output=self.enterContext(redirect_stdout(io.StringIO()))

    def test_deployment_setup_creates_three_narrow_apps_with_separate_staff_setup(self):
        self.provision()
        self.assertEqual(self.apps.objects.create.call_count,3);self.assertEqual(self.tokens.objects.create.call_count,3)
        self.assertEqual(set(self.grants),{('shipping','manage_shipping'),('product','manage_products'),('product','manage_product_types_and_attributes'),
            ('channel','manage_channels'),('checkout','handle_checkouts'),('order','manage_orders'),('payment','handle_payments')})
        self.assertNotIn('c'*30,self.output.getvalue());self.assertNotIn('a'*30,self.output.getvalue());self.assertNotIn('b'*30,self.output.getvalue())

    def test_no_acknowledgement_means_no_native_writes(self):
        with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':''}),self.assertRaises(RuntimeError):self.provision()
        self.apps.objects.create.assert_not_called();self.tokens.objects.create.assert_not_called()

    def test_existing_configured_credentials_are_not_modified_or_given_more_permissions(self):
        with patch.dict(os.environ,{'SALEOR_APP_TOKEN':'x'*30,'SALEOR_ORDERS_APP_TOKEN':'y'*30,'SALEOR_SHIPPING_APP_TOKEN':'z'*30}):self.provision()
        self.apps.objects.create.assert_not_called();self.tokens.objects.create.assert_not_called();self.permissions.objects.get.assert_not_called()

    def test_matching_reserved_app_is_preserved_and_missing_or_wrong_token_is_not_replaced(self):
        app=SimpleNamespace(is_active=True,removed_at=None,permissions=MagicMock())
        app.permissions.values_list.return_value=[('product','manage_products'),('channel','manage_channels'),('product','manage_product_types_and_attributes')]
        self.apps.objects.select_for_update.return_value.filter.return_value.count.return_value=1
        self.apps.objects.select_for_update.return_value.filter.return_value.first.return_value=app
        with patch.dict(os.environ,{'SALEOR_ORDERS_APP_TOKEN':'configured-order-token','SALEOR_SHIPPING_APP_TOKEN':'configured-shipping-token'}):
            for existing in ([],[SimpleNamespace(auth_token=make_password('wrong'))]):
                self.tokens.objects.select_for_update.return_value.filter.return_value=existing
                with self.assertRaises(RuntimeError):self.provision()
            self.tokens.objects.select_for_update.return_value.filter.return_value=[SimpleNamespace(auth_token=make_password('a'*30))]
            self.provision()
        self.tokens.objects.create.assert_not_called();app.permissions.set.assert_not_called()

    def test_adopted_legacy_catalog_is_not_recreated_before_env_sync(self):
        self.adopt.return_value=True
        with patch.dict(os.environ,{'SALEOR_APP_TOKEN':'','SALEOR_ORDERS_APP_TOKEN':'o'*30,'SALEOR_SHIPPING_APP_TOKEN':'s'*30}):
            self.provision()
        self.apps.objects.create.assert_not_called();self.tokens.objects.create.assert_not_called()
