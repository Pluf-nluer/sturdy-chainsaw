# SPDX-License-Identifier: AGPL-3.0-only
"""Pin highlights to native Saleor collection visibility and pagination."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import TestCase
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values


class HighlightTests(TestCase):
    def call(self, arguments='first:2'):
        return self.client.post('/graphql/', {'query': '{featuredProducts(%s){edges{cursor node{id name}} hasNextPage endCursor}}' % arguments}, content_type='application/json').json()

    def test_native_collection_contract_and_channel_are_server_controlled(self):
        page = {'collection': {'products': {'edges': [{'cursor': 'next', 'node': {'id': 'p1', 'name': 'Card', 'slug': 'card'}}],
                                            'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}}}
        with patch('apps.catalog.highlights.saleor_query', return_value=page) as upstream:
            result = self.call('first:2,after:"previous"')
        query, variables = upstream.call_args.args
        schema = build_schema((Path(__file__).parent / 'fixtures/saleor-3.23.44.graphql').read_text())
        document = parse(query)
        self.assertEqual(validate(schema, document), [])
        self.assertIsInstance(get_variable_values(schema, document.definitions[0].variable_definitions, variables), dict)
        self.assertEqual(variables, dict(first=2, after='previous', channel=settings.SALEOR_CHANNEL, slug='cxtra-featured'))
        self.assertEqual(result['data']['featuredProducts']['edges'][0]['node']['id'], 'p1')

    def test_absent_or_unpublished_collection_returns_empty_page(self):
        with patch('apps.catalog.highlights.saleor_query', return_value={'collection': None}):
            page = self.call()['data']['featuredProducts']
        self.assertEqual(page, dict(edges=[], hasNextPage=False, endCursor=None))

    def test_disabled_and_invalid_pagination_do_not_call_upstream(self):
        policy = deepcopy(settings.POLICY)
        policy['catalog']['featured_enabled'] = False
        with self.settings(POLICY=policy), patch('apps.catalog.highlights.saleor_query') as upstream:
            self.assertEqual(self.call()['errors'][0]['extensions']['code'], 'FEATURE_DISABLED')
        upstream.assert_not_called()
        with patch('apps.catalog.highlights.saleor_query') as upstream:
            self.assertEqual(self.call('first:0')['errors'][0]['extensions']['code'], 'VALIDATION_INVALID')
        upstream.assert_not_called()

    def test_malformed_provider_response_is_not_fake_empty_success(self):
        with patch('apps.catalog.highlights.saleor_query', return_value={}):
            self.assertEqual(self.call()['errors'][0]['extensions']['code'], 'PROVIDER_UNAVAILABLE')
