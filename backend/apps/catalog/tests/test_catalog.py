"""Check public Saleor operation boundaries without claiming live integration."""
import json
from unittest.mock import patch, MagicMock
from urllib.error import URLError, HTTPError
from django.test import TestCase
from apps.catalog.schema import saleor_query
from apps.core.errors import DomainError, ErrorCode


class CatalogTests(TestCase):
    """Ensure pagination, normalization and network errors honor the API contract."""

    def test_numeric_money_json_keeps_decimal_precision(self):
        from decimal import Decimal
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":{"amount":12.34567890123456789}}'
        with patch('apps.catalog.schema.urlopen',return_value=response):
            value = saleor_query('{__typename}',{})['amount']
        self.assertEqual(value,Decimal('12.34567890123456789'))

    def test_redirects_and_partial_transport_reads_do_not_forward_checkout_capabilities(self):
        from http.client import IncompleteRead
        from apps.catalog.admin_client import NoRedirect
        self.assertIsNone(NoRedirect().redirect_request(None,None,307,'redirect',{},'https://other.example.test/'))
        for error, code in ((HTTPError('http://saleor',307,'private-capability',{},None),'PROVIDER_UNAVAILABLE'),
                            (IncompleteRead(b'private-data',100),'UPSTREAM_NETWORK')):
            with patch('apps.catalog.schema.urlopen',side_effect=error) as transport:
                with self.assertRaises(DomainError) as failure:
                    saleor_query('query($id:ID!){checkout(id:$id){id}}',{'id':'private-capability'})
            self.assertEqual(failure.exception.code.value,code)
            self.assertNotIn('private-',failure.exception.message)
            transport.assert_called_once()

    def test_public_adapter_omits_app_token(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":{"product":null}}'
        with patch('apps.catalog.schema.urlopen', return_value=response) as transport:
            self.assertEqual(saleor_query('{product{id}}', {}), {'product':None})
        request = transport.call_args.args[0]
        self.assertNotIn('Authorization', request.headers)

    def test_network_failure_is_safe_and_distinct(self):
        with patch('apps.catalog.schema.urlopen', side_effect=URLError('private-host-secret')):
            with self.assertRaises(DomainError) as failure:
                saleor_query('{__typename}', {})
        self.assertEqual(failure.exception.code, ErrorCode.UPSTREAM_NETWORK)
        self.assertNotIn('secret', failure.exception.message)

    def test_product_list_filters_and_prices(self):
        page = {'products':{'edges':[{'cursor':'abc','node':{'id':'p1','name':'Card','slug':'card',
                'description':None,'category':None,'variants':[], 'thumbnail':None,
                'pricing':{'priceRange':{'start':{'gross':{'amount':'12.50','currency':'USD'}},'stop':None}}}}],
                'pageInfo':{'hasNextPage':False,'endCursor':'abc'}}}
        with patch('apps.catalog.schema.saleor_query', return_value=page) as upstream:
            result = self.client.post('/graphql/',{'query':'{products(first:2,search:"card",order:NAME_DESC){edges{node{id priceFrom{amount currency}}} hasNextPage}}'},content_type='application/json').json()
        self.assertNotIn('errors',result)
        self.assertEqual(upstream.call_args.args[1]['sort'], {'field':'NAME','direction':'DESC'})
        self.assertEqual(result['data']['products']['edges'][0]['node']['priceFrom']['amount'],'12.50')

    def test_pagination_rejected_before_network(self):
        with patch('apps.catalog.schema.saleor_query') as upstream:
            result = self.client.post('/graphql/',{'query':'{products(first:0){hasNextPage}}'},content_type='application/json').json()
        upstream.assert_not_called()
        self.assertEqual(result['errors'][0]['extensions']['code'],'VALIDATION_INVALID')
