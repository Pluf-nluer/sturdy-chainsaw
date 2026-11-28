# SPDX-License-Identifier: AGPL-3.0-only
"""Directory lookahead, visibility and safe seller identity at the public API."""
from copy import deepcopy
from django.conf import settings
from django.test import TestCase,override_settings
from apps.accounts.models import User
from apps.stores.models import Store

class PublicDirectoryTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user('private_seller','private.seller@fuzcake.set',None,display_name='Rebecca Knight',role='SELLER')
        self.stores=[]
        for i in range(3):
            owner=self.owner if i==0 else User.objects.create_user(f'directory_owner_{i}',f'directory.owner.{i}@fuzcake.set',None,display_name='Independent Seller',role='SELLER')
            self.stores.append(Store.objects.create(owner=owner,name=f'Orchard Studio {i}',slug=f'orchard-studio-{i}'))

    def page(self,**variables):
        return self.client.post('/graphql/',{'query':'query($first:Int,$after:Int,$search:String){storeDirectory(first:$first,afterId:$after,search:$search){stores{id name sellerDisplayName} hasNextPage endId}}','variables':variables},content_type='application/json').json()

    def test_lookahead_works_even_at_the_configured_maximum(self):
        policy=deepcopy(settings.POLICY);policy['catalog'].update(default_page_size=1,max_page_size=1)
        with override_settings(POLICY=policy):
            first=self.page()['data']['storeDirectory'];self.assertTrue(first['hasNextPage']);self.assertEqual(len(first['stores']),1)
            second=self.page(after=first['endId'])['data']['storeDirectory'];self.assertTrue(second['hasNextPage'])
            third=self.page(after=second['endId'])['data']['storeDirectory'];self.assertFalse(third['hasNextPage'])
            self.assertEqual(len({first['endId'],second['endId'],third['endId']}),3)
            self.assertIn('errors',self.page(first=2))

    def test_hidden_store_or_inactive_owner_never_appears_and_no_contact_is_returned(self):
        Store.objects.filter(pk=self.stores[1].pk).update(is_suspended=True)
        User.objects.filter(pk=self.stores[2].owner_id).update(is_active=False)
        result=self.page()['data']['storeDirectory']
        self.assertEqual(result['stores'],[{'id':str(self.stores[0].pk),'name':'Orchard Studio 0','sellerDisplayName':'Rebecca Knight'}])
        self.assertFalse(result['hasNextPage']);self.assertNotIn(self.owner.email,str(result));self.assertNotIn(self.owner.username,str(result))

    def test_search_empty_results_invalid_cursor_and_bounds(self):
        data=self.page(search='missing')['data']['storeDirectory'];self.assertEqual(data,{'stores':[],'hasNextPage':False,'endId':None})
        for values in ({'first':0},{'after':-1},{'search':'x'*(settings.CATALOG_SEARCH_MAX_LENGTH+1)}):self.assertIn('errors',self.page(**values))
        self.assertEqual(len(self.page(search='Studio 1')['data']['storeDirectory']['stores']),1)
