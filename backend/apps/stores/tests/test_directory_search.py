# SPDX-License-Identifier: AGPL-3.0-only
"""Filtered counts, duplicate-name keysets and public location boundaries."""
from django.test import TestCase
from apps.accounts.models import User
from apps.stores.models import Store

QUERY='''query($search:String,$seller:String,$country:String,$order:StoreDirectoryOrder,$after:String,$first:Int){storeDirectory(search:$search,seller:$seller,country:$country,order:$order,after:$after,first:$first,includeTotal:true){stores{id name sellerDisplayName country} hasNextPage endCursor totalCount} storeCountries}'''


class StoreDirectorySearchTests(TestCase):
    def setUp(self):
        self.rows=[]
        for i,(name,person,country) in enumerate([('Orchard Studio','Rebecca Knight','VN'),('orchard studio','Avery Stone','US'),('Tophat Cards','John Atkinson','VN'),('Quiet Studio','Alex Bennett','JP')]):
            owner=User.objects.create_user('private_store_'+str(i),'private.'+str(i)+'@fuzcake.set',None,display_name=person)
            self.rows.append(Store.objects.create(owner=owner,name=name,slug='public-store-'+str(i),country=country,description='Carefully selected collectible cards.'))
        Store.objects.filter(pk=self.rows[-1].pk).update(is_active=False)

    def call(self, **variables):
        return self.client.post('/graphql/',{'query':QUERY,'variables':{'order':'DIRECTORY','first':1,**variables}},content_type='application/json').json()

    def test_combined_filters_search_public_identity_and_count_the_full_scope(self):
        result=self.call(search='cards',seller='rebecca',country='vn')['data']
        page=result['storeDirectory']
        self.assertEqual(page['totalCount'],1)
        self.assertEqual(page['stores'][0]['id'],str(self.rows[0].pk))
        self.assertEqual(result['storeCountries'],['US','VN'])
        self.assertNotIn('private.',str(result))
        self.assertEqual(self.call(seller='private_store_0')['data']['storeDirectory']['totalCount'],0)

    def test_name_sort_has_a_stable_id_tiebreak_and_total_count_on_each_page(self):
        for order in ('NAME_ASC','NAME_DESC','NEWEST','DIRECTORY'):
            after=None;found=[]
            for _ in range(4):
                page=self.call(order=order,after=after)['data']['storeDirectory']
                self.assertEqual(page['totalCount'],3)
                found.extend(int(row['id']) for row in page['stores'])
                if not page['hasNextPage']:break
                self.assertNotEqual(after,page['endCursor']);after=page['endCursor']
            expected=[row.pk for row in self.rows[:3]]
            if order in ('NAME_DESC','NEWEST'):expected.reverse()
            self.assertEqual(found,expected)

    def test_cursor_cannot_be_reused_for_different_filters_or_sort_or_tampered(self):
        cursor=self.call(order='NAME_ASC')['data']['storeDirectory']['endCursor']
        for values in ({'country':'VN'},{'seller':'Rebecca'},{'search':'cards'},{'order':'NAME_DESC'},{'after':cursor+'tampered'}):
            result=self.call(**{'order':'NAME_ASC','after':cursor,**values})
            self.assertEqual(result['errors'][0]['extensions']['code'],'CONFLICT')

    def test_empty_and_hidden_locations_invalid_inputs_and_legacy_cursor(self):
        self.assertEqual(self.call(country='JP')['data']['storeDirectory']['totalCount'],0)
        for values in ({'country':'ZZ'},{'seller':'x'*201},{'after':'x'*2049},{'order':None}):self.assertIn('errors',self.call(**values))
        result=self.client.post('/graphql/',{'query':'{storeDirectory(first:1,afterId:0){stores{id} hasNextPage endId}}'},content_type='application/json').json()
        self.assertEqual(result['data']['storeDirectory']['endId'],self.rows[0].pk)
        result=self.client.post('/graphql/',{'query':'{storeDirectory(order:NAME_ASC,afterId:1){hasNextPage}}'},content_type='application/json').json()
        self.assertEqual(result['errors'][0]['extensions']['code'],'VALIDATION_INVALID')
