# SPDX-License-Identifier: AGPL-3.0-only
"""Public store profiles must not expose private seller onboarding evidence."""
from unittest.mock import patch
from django.test import TestCase
from apps.accounts.models import User
from apps.stores.models import Store


class StoreTests(TestCase):
    """Exercise caller-owned profile edits, public discovery and moderation boundaries."""

    def setUp(self):
        """Create independent owner and buyer identities."""
        self.seller = User.objects.create_user('seller','seller@example.test','Example-password-1234',display_name='Seller',role='SELLER')
        self.buyer = User.objects.create_user('buyer','buyer@example.test','Example-password-1234',display_name='Buyer')

    def api(self, query):
        """Call the GraphQL endpoint with the current browser session."""
        return self.client.post('/graphql/',{'query':query},content_type='application/json').json()

    def test_create_and_edit_owner_store_without_writable_owner_fields(self):
        """Only a seller can create a store; input cannot include owner/moderation keys."""
        self.client.force_login(self.buyer)
        self.assertEqual(self.api('mutation{saveMyStore(input:{name:"Cards"}){ok errors{code}}}')['data']['saveMyStore']['errors'][0]['code'],'AUTH_FORBIDDEN')
        self.client.force_login(self.seller)
        self.assertTrue(self.api('mutation{saveMyStore(input:{name:"Cards",shippingPolicy:"Tracked delivery"}){ok}}')['data']['saveMyStore']['ok'])
        store = Store.objects.get(owner=self.seller)
        self.assertEqual(store.shipping_policy,'Tracked delivery')
        self.assertIn('errors',self.api('mutation{saveMyStore(input:{ownerId:1,name:"Hijack"}){ok}}'))

    def test_public_search_omits_suspended_profiles_and_private_fields(self):
        """Do not expose email/legal evidence through a public store object."""
        store = Store.objects.create(owner=self.seller,name='Cards Store',slug='cards-store')
        result = self.api('{stores(search:"Cards"){id name slug} store(slug:"cards-store"){name}}')
        self.assertEqual(len(result['data']['stores']),1)
        self.assertNotIn('seller@example.test',str(result))
        store.is_suspended = True
        store.save()
        self.assertEqual(self.api('{stores{name}}')['data']['stores'],[])
        self.assertIsNone(self.api('{store(slug:"cards-store"){name}}')['data']['store'])
        self.client.force_login(self.seller)
        self.assertIsNotNone(self.api('{myStore{name isSuspended}}')['data']['myStore'])
        self.assertEqual(self.api('mutation{saveMyStore(input:{name:"New"}){ok errors{code}}}')['data']['saveMyStore']['errors'][0]['code'],'AUTH_FORBIDDEN')

    def test_seller_cannot_change_moderation_flag(self):
        """Moderation is a dedicated platform command, not a store profile field."""
        store = Store.objects.create(owner=self.seller,name='Cards',slug='cards')
        self.client.force_login(self.seller)
        result = self.api('mutation{setStoreSuspended(id:'+str(store.pk)+',suspended:false){ok errors{code}}}')
        self.assertEqual(result['data']['setStoreSuspended']['errors'][0]['code'],'AUTH_FORBIDDEN')

    def test_empty_public_store_never_calls_privileged_catalog(self):
        """Store catalog uses public Saleor visibility and returns an empty bounded page."""
        Store.objects.create(owner=self.seller,name='Cards',slug='cards')
        with patch('apps.catalog.schema.saleor_query') as upstream:
            result = self.api('{storeProducts(slug:"cards"){products{id} hasNextPage endId}}')
        upstream.assert_not_called()
        self.assertEqual(result['data']['storeProducts']['products'],[])

    def test_store_catalog_batch_rechecks_public_visibility(self):
        """Private ownership narrows IDs before the tokenless Saleor catalog operation."""
        from apps.catalog.models import ManagedProduct
        from graphql import build_schema, parse, validate
        from pathlib import Path
        store=Store.objects.create(owner=self.seller,name='Cards',slug='cards')
        record=ManagedProduct.objects.create(store=store,name='Card',slug='card',sku='SKU',price='1',product_type_id='type',
                    saleor_id='product',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        upstream_page={'products':{'edges':[{'node':{'id':'product','name':'Card','slug':'card','description':None,'variants':[],
                    'category':None,'media':[],'thumbnail':None,'pricing':None}}]}}
        with patch('apps.catalog.schema.saleor_query',return_value=upstream_page) as upstream:
            result=self.api('{storeProducts(slug:"cards"){products{id name} endId hasNextPage}}')
        self.assertNotIn('errors',result)
        self.assertEqual(result['data']['storeProducts']['products'][0]['id'],'product')
        self.assertEqual(upstream.call_args.args[1]['ids'],['product'])
        contract=build_schema((Path(__file__).parents[2]/'catalog/tests/fixtures/saleor-3.23.44.graphql').read_text())
        self.assertEqual(validate(contract,parse(upstream.call_args.args[0])),[])
