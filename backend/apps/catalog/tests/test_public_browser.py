# SPDX-License-Identifier: AGPL-3.0-only
"""Read real Saleor data through Django and Chromium without a privileged token."""
import copy
import json
import os
import signal
import subprocess
import time
from pathlib import Path
from unittest import skipUnless
from django.conf import settings
from django.test import LiveServerTestCase,override_settings
from urllib.request import urlopen
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct

@skipUnless(os.environ.get('RUN_FUZCAKE_CATALOG_BROWSER')=='1','Enable the isolated native catalog browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True,SALEOR_API_URL='http://127.0.0.1:18544/graphql/',SALEOR_CHANNEL='studio-vnd',
                   SALEOR_APP_TOKEN='never-sent-by-public-reads',CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5180'],ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'])
class PublicCatalogBrowserTests(LiveServerTestCase):
    def test_published_catalog_filters_detail_stores_and_device_history(self):
        source=Path(os.environ['FUZCAKE_NATIVE_CATALOG_FIXTURE'])
        manifest=json.loads(source.read_text())
        self.assertEqual(manifest['channel'],'studio-vnd');self.assertEqual(len(manifest['products']),6)
        sellers=[User.objects.create_user('catalog_seller_'+str(i),f'catalog.seller.{i}@fuzcake.set',None,display_name=name,role='SELLER') for i,name in enumerate(['Rebecca Knight','John Atkinson','Alex Bennett'])]
        stores=[Store.objects.create(owner=owner,name=name,slug=slug,description='An independent fuzcake collection with a careful approach to collecting.',shipping_policy='Choose a supported carrier before ordering. Delivery charges are paid on receipt.',return_policy='Contact the store before returning an item.') for owner,name,slug in zip(sellers,['Orchard Studio','Tophat Cards','Quiet Studio'],['orchard-studio','tophat-cards','quiet-studio'])]
        Store.objects.filter(pk=stores[2].pk).update(is_active=False)
        for index,p in enumerate(manifest['products']):
            owner=sellers[0 if index<3 else 1];store=stores[0 if index<3 else 1]
            ManagedProduct.objects.create(store=store,saleor_id=p['id'],variant_id=p['variantId'],name=p['name'],slug='native-listing-'+str(index),sku='NATIVE-PUBLIC-'+str(index),price=p['amount'],expected_currency='VND',product_type_id=manifest.get('productTypeId','native-fixture'),desired_published=True,sync_status='READY',created_by=owner,updated_by=owner)
        policy=copy.deepcopy(settings.POLICY);policy['catalog'].update(default_page_size=2,max_page_size=3)
        directory=settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        log=open('/tmp/fuzcake-v40-catalog-vite.log','w');self.addCleanup(log.close)
        vite=subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','5180'],cwd=directory,env={**os.environ,'FUZCAKE_API_TARGET':self.live_server_url,'FUZCAKE_SALEOR_TARGET':'http://127.0.0.1:18544'},stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        self.addCleanup(lambda:self.stop_process(vite))
        for _ in range(100):
            if vite.poll() is not None:self.fail('The isolated catalog frontend did not start.')
            try:
                with urlopen('http://127.0.0.1:5180/shop',timeout=1) as response:
                    if response.status==200:break
            except OSError:time.sleep(.1)
        else:self.fail('The isolated catalog frontend did not become ready.')
        with override_settings(POLICY=policy):
            result=subprocess.run(['node','tests/shop-browser.mjs'],cwd=directory,env={**os.environ,'CATALOG_UI_URL':'http://127.0.0.1:5180','CATALOG_FIXTURE':str(source)},capture_output=True,text=True,timeout=180)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        self.assertEqual(User.objects.count(),3);self.assertEqual(ManagedProduct.objects.count(),6)
        print(result.stdout)

    @staticmethod
    def stop_process(process):
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:return
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5)
