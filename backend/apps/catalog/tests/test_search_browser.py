# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in native advanced search on fresh public fixtures, without commerce writes."""
import copy
import json
import os
import subprocess
import time
from pathlib import Path
from unittest import skipUnless
from urllib.request import urlopen
from django.conf import settings
from django.test import LiveServerTestCase,override_settings
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.stores.models import Store
from . import test_public_browser as browser_support


@skipUnless(os.environ.get('RUN_FUZCAKE_SEARCH_BROWSER')=='1','Enable the isolated native advanced-search browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True,SALEOR_API_URL='http://127.0.0.1:18544/graphql/',SALEOR_CHANNEL='studio-vnd',
                   SALEOR_APP_TOKEN='never-sent-by-public-search',CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5180'],ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'])
class AdvancedSearchBrowserTests(LiveServerTestCase):
    def test_customer_search_filters_native_prices_stock_and_public_stores(self):
        manifest=json.loads(Path(os.environ['FUZCAKE_NATIVE_CATALOG_FIXTURE']).read_text())
        self.assertEqual(manifest['channel'],'studio-vnd')
        stores=[]
        for i,(person,name,country) in enumerate([('Rebecca Knight','Orchard Studio','VN'),('John Atkinson','Tophat Cards','US'),('Avery Stone','orchard studio','VN'),('Alex Bennett','Quiet Studio','JP')]):
            user=User.objects.create_user('search_seller_'+str(i),'search.seller.'+str(i)+'@fuzcake.set',None,display_name=person,role='SELLER')
            stores.append(Store.objects.create(owner=user,name=name,slug='search-store-'+str(i),country=country,description='A thoughtful collection of cards for curious collectors.'))
        Store.objects.filter(pk=stores[-1].pk).update(is_active=False)
        for i,p in enumerate(manifest['products']):
            store=stores[0 if i<3 else 1]
            ManagedProduct.objects.create(store=store,saleor_id=p['id'],variant_id=p['variantId'],name=p['name'],slug='search-listing-'+str(i),sku='FUZCAKE-SEARCH-'+str(i),price=p['amount'],expected_currency='VND',product_type_id=manifest['productTypeId'],desired_published=True,sync_status='READY',created_by=store.owner,updated_by=store.owner)
        policy=copy.deepcopy(settings.POLICY);policy['catalog'].update(default_page_size=2,max_page_size=3)
        directory=settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        log=open('/tmp/fuzcake-v42-search-vite.log','w');self.addCleanup(log.close)
        vite=subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','5180'],cwd=directory,env={**os.environ,'FUZCAKE_API_TARGET':self.live_server_url,'FUZCAKE_SALEOR_TARGET':'http://127.0.0.1:18544'},stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        self.addCleanup(lambda:browser_support.PublicCatalogBrowserTests.stop_process(vite))
        for _ in range(100):
            if vite.poll() is not None:self.fail('The isolated search frontend did not start.')
            try:
                with urlopen('http://127.0.0.1:5180/shop',timeout=1) as response:
                    if response.status==200:break
            except OSError:time.sleep(.1)
        else:self.fail('The isolated search frontend did not become ready.')
        with override_settings(POLICY=policy):
            result=subprocess.run(['node','tests/advanced-search-browser.mjs'],cwd=directory,env={**os.environ,'SEARCH_UI_URL':'http://127.0.0.1:5180','CATALOG_FIXTURE':os.environ['FUZCAKE_NATIVE_CATALOG_FIXTURE']},capture_output=True,text=True,timeout=180)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        from apps.commerce.models import CartLink,OrderPlacement
        self.assertFalse(CartLink.objects.exists());self.assertFalse(OrderPlacement.objects.exists())
        self.assertEqual(User.objects.count(),4)
        print(result.stdout)
