# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in real cart mutations against a dedicated, disposable Saleor database."""
import copy
import json
import os
import subprocess
from pathlib import Path
from unittest import skipUnless
from urllib.request import urlopen
import time
from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.catalog.tests import test_public_browser as browser_support
from apps.commerce.models import CartLink, OrderPlacement
from apps.stores.models import Store


@skipUnless(os.environ.get('RUN_FUZCAKE_CART_BROWSER') == '1', 'Enable the isolated native cart browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True, SALEOR_API_URL='http://127.0.0.1:18544/graphql/', SALEOR_CHANNEL='studio-vnd',
                   SALEOR_APP_TOKEN='never-sent-by-cart-capabilities', CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5180'],
                   ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'], SESSION_COOKIE_SECURE=False)
class ShoppingBagBrowserTests(LiveServerTestCase):
    def test_native_cart_save_recovery_stale_revision_and_account_change(self):
        manifest = json.loads(Path(os.environ['FUZCAKE_NATIVE_CATALOG_FIXTURE']).read_text())
        self.assertEqual(manifest['channel'], 'studio-vnd')
        password = 'A-personal-cart-passphrase-2026!'
        buyer = User.objects.create_user('rebecca_knight', 'rebecca.knight@fuzcake.set', password, display_name='Rebecca Knight')
        other = User.objects.create_user('alex_bennett', 'alex.bennett@fuzcake.set', password, display_name='Alex Bennett')
        seller = User.objects.create_user('john_atkinson', 'john.atkinson@fuzcake.set', None, display_name='John Atkinson', role='SELLER')
        store = Store.objects.create(owner=seller, name='Tophat Cards', slug='tophat-cards', description='A thoughtful collection, gathered for curious people.')
        for index, product in enumerate(manifest['products']):
            ManagedProduct.objects.create(store=store, saleor_id=product['id'], variant_id=product['variantId'], name=product['name'], slug='cart-native-'+str(index), sku='FUZCAKE-CART-'+str(index), price=product['amount'], expected_currency='VND', product_type_id=manifest['productTypeId'], desired_published=True, sync_status='READY', created_by=seller, updated_by=seller)
        policy = copy.deepcopy(settings.POLICY)
        policy['cart'].update(max_quantity_per_line=5, max_lines=3)
        directory = settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        log = open('/tmp/fuzcake-v41-cart-vite.log', 'w'); self.addCleanup(log.close)
        vite = subprocess.Popen(['npm', 'run', 'dev', '--', '--host', '127.0.0.1', '--port', '5180'], cwd=directory,
                                env={**os.environ, 'FUZCAKE_API_TARGET':self.live_server_url, 'FUZCAKE_SALEOR_TARGET':'http://127.0.0.1:18544'},
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(lambda:browser_support.PublicCatalogBrowserTests.stop_process(vite))
        for _ in range(100):
            if vite.poll() is not None:self.fail('The isolated cart frontend did not start.')
            try:
                with urlopen('http://127.0.0.1:5180/bag', timeout=1) as response:
                    if response.status == 200:break
            except OSError:time.sleep(.1)
        else:self.fail('The isolated cart frontend did not become ready.')
        with override_settings(POLICY=policy):
            result = subprocess.run(['node', 'tests/bag-browser.mjs'], cwd=directory,
                                    env={**os.environ, 'BAG_UI_URL':'http://127.0.0.1:5180', 'CATALOG_FIXTURE':os.environ['FUZCAKE_NATIVE_CATALOG_FIXTURE'], 'BAG_CHECK_PASSWORD':password},
                                    capture_output=True, text=True, timeout=240)
        self.assertEqual(result.returncode, 0, result.stdout+'\n'+result.stderr)
        self.assertFalse(OrderPlacement.objects.exists())
        self.assertEqual(CartLink.objects.filter(user=buyer).count(), 1)
        self.assertFalse(CartLink.objects.filter(user=other).exists())
        self.assertEqual(User.objects.count(), 3)
        print(result.stdout)
