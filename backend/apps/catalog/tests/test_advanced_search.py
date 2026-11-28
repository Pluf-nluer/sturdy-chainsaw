# SPDX-License-Identifier: AGPL-3.0-only
"""Exact native search inputs, Decimal bounds and public currency sampling."""
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase, override_settings
from graphql import build_schema, parse, validate

QUERY='''query($min:Decimal,$max:Decimal,$stock:ProductStockFilter,$order:ProductOrder){products(search:"wizard",categoryId:"Y2F0ZWdvcnk6MQ==",minimumPrice:$min,maximumPrice:$max,stock:$stock,order:$order,includeTotal:true){totalCount edges{node{id}} hasNextPage}}'''
EMPTY={'products':{'edges':[],'pageInfo':{'hasNextPage':False,'endCursor':None},'totalCount':0}}


class AdvancedProductSearchTests(TestCase):
    def call(self, query=QUERY, **variables):
        return self.client.post('/graphql/',{'query':query,'variables':{'order':'NAME_ASC',**variables}},content_type='application/json').json()

    def test_combined_filters_keep_decimal_strings_and_native_sorting(self):
        with patch('apps.catalog.schema.saleor_query',return_value=EMPTY) as provider:
            result=self.call(min='0.10',max='20.50',stock='IN_STOCK',order='PRICE_DESC')
        self.assertNotIn('errors',result)
        document,values=provider.call_args.args
        self.assertEqual(values['search'],'wizard')
        self.assertEqual(values['where'],{'category':{'eq':'Y2F0ZWdvcnk6MQ=='},'minimalPrice':{'range':{'gte':'0.10','lte':'20.50'}},'stockAvailability':'IN_STOCK'})
        self.assertEqual(values['sort'],{'field':'MINIMAL_PRICE','direction':'DESC'})
        native=build_schema((Path(__file__).parent/'fixtures/saleor-3.23.44.graphql').read_text())
        self.assertEqual(validate(native,parse(document)),[])
        self.assertNotIn('quantity:',document)

    def test_zero_minimum_and_recent_publication_are_explicit(self):
        with patch('apps.catalog.schema.saleor_query',return_value=EMPTY) as provider:
            self.assertNotIn('errors',self.call(min='0',order='RECENTLY_PUBLISHED'))
        self.assertEqual(provider.call_args.args[1]['where']['minimalPrice'],{'range':{'gte':'0'}})
        self.assertEqual(provider.call_args.args[1]['sort'],{'field':'PUBLISHED_AT','direction':'DESC'})

    def test_invalid_bounds_and_precision_fail_before_upstream(self):
        for values in ({'min':'-1'},{'min':'100','max':'10'},{'min':'NaN'},{'max':'1e99999'},{'min':'0.0000001'},{'max':'1000000000000'},{'order':None}):
            with self.subTest(values=values),patch('apps.catalog.schema.saleor_query') as provider:
                result=self.call(**values)
                self.assertEqual(result['errors'][0]['extensions']['code'],'VALIDATION_INVALID')
                provider.assert_not_called()

    def test_currency_comes_only_from_a_bounded_anonymous_price_sample(self):
        for payload,expected in (({'products':{'edges':[]}},None),({'products':{'edges':[{'node':{'pricing':{'priceRange':{'start':{'gross':{'currency':'VND'}}}}}}]}},'VND')):
            with patch('apps.catalog.schema.saleor_query',return_value=payload) as provider:
                result=self.call('{catalogSearchCurrency}')
            self.assertEqual(result['data']['catalogSearchCurrency'],expected)
            self.assertIn('products(channel:',provider.call_args.args[0])
            self.assertNotIn('currencyCode',provider.call_args.args[0])
        with patch('apps.catalog.schema.saleor_query',return_value={'products':{'edges':[{'node':{'pricing':{'priceRange':{'start':{'gross':{'currency':'123'}}}}}}]}}):
            self.assertEqual(self.call('{catalogSearchCurrency}')['errors'][0]['extensions']['code'],'PROVIDER_UNAVAILABLE')

    def test_public_precision_matches_the_validation_settings(self):
        with override_settings(CATALOG_SEARCH_PRICE_DIGITS=12,CATALOG_SEARCH_PRICE_DECIMALS=3):
            result=self.call('{publicConfig{catalogBrowsing{priceDigits priceDecimals}}}')
            self.assertEqual(result['data']['publicConfig']['catalogBrowsing'],{'priceDigits':12,'priceDecimals':3})
            with patch('apps.catalog.schema.saleor_query') as provider:
                self.assertIn('errors',self.call(min='0.0001'))
            provider.assert_not_called()
