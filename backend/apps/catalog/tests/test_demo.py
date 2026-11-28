# SPDX-License-Identifier: AGPL-3.0-only
"""Verify deterministic fixtures, import recovery and pinned Saleor SDL contracts."""
import io
import json
import tempfile
from PIL import Image
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch, MagicMock
from urllib.error import URLError
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.catalog.demo import SaleorSeeder, build_dataset, SEED_KEY, SEED_VERSION


class DemoTests(SimpleTestCase):
    """No live writes: transport stubs capture real generated GraphQL documents."""

    @classmethod
    def setUpClass(cls):
        """Load the exact upstream SDL from Saleor tag 3.23.44 once."""
        super().setUpClass()
        cls.schema = build_schema((Path(__file__).parent / 'fixtures/saleor-3.23.44.graphql').read_text())

    def assert_contract(self, query, variables):
        """Validate query structure and JSON variable types against pinned SDL."""
        document = parse(query)
        self.assertEqual(validate(self.schema, document), [])
        coerced = get_variable_values(self.schema, document.definitions[0].variable_definitions, variables)
        self.assertIsInstance(coerced, dict, coerced)

    def test_exactly_100_deterministic_records_with_provenance(self):
        """Default fixture has unique identities, decimal prices and HTTPS sources."""
        records = build_dataset()
        self.assertEqual(len(records), 100)
        self.assertEqual(records, build_dataset())
        for key in ('slug', 'sku', 'name'):
            self.assertEqual(len({row[key] for row in records}), 100)
        self.assertEqual(len({row['image_url'] for row in records}), 5)
        self.assertEqual(records[0]['price'], '25000')
        self.assertEqual(records[-1]['price'], '124000')
        self.assertTrue(all(row['image_license'] == 'CC0-1.0' and row['image_url'].startswith('https://upload.wikimedia.org/') for row in records))
        fixture = Path(__file__).parents[1] / 'fixtures/demo_products.json'
        self.assertEqual(json.loads(fixture.read_text()), records)

    def test_disabled_live_import_never_contacts_network(self):
        """Production and missing-token executions fail before any remote access."""
        with override_settings(DEBUG=False), patch('apps.catalog.demo.urlopen') as network:
            with self.assertRaises(CommandError):
                call_command('seed_catalog', stdout=io.StringIO())
        network.assert_not_called()
        policy = deepcopy(settings.POLICY)
        policy['demo']['allow_seed'] = True
        with override_settings(DEBUG=True, POLICY=policy, SALEOR_APP_TOKEN=''):
            with self.assertRaisesMessage(CommandError, 'SALEOR_APP_TOKEN'):
                call_command('seed_catalog', stdout=io.StringIO())

    def test_pinned_mutation_contract_and_resume(self):
        """Simulate a lost response after product creation, then repair all steps.

        Every generated operation and variable mapping is validated against the
        pinned SDL. A second completed run must create no duplicate records.
        """
        importer = SaleorSeeder()
        state = {'product': None, 'creates': 0, 'media_creates': 0, 'variant_creates': 0}
        channel = {'id': 'channel', 'slug': settings.SALEOR_CHANNEL, 'currencyCode': 'VND', 'isActive': True}
        category_nodes = {}
        types = []
        def provider(query, variables, image=None):
            """Small stateful provider with actual mutation persistence semantics."""
            self.assert_contract(query, variables)
            if query.startswith('mutation'):
                operation = parse(query).definitions[0].selection_set.selections[0].name.value
                value = variables['input']
                if operation == 'channelCreate':
                    return {operation: {'channel': channel, 'errors': []}}
                if operation == 'productTypeCreate':
                    types.append({'node': {'id': 'type', 'slug': 'cxtra-demo'}})
                    return {operation: {'productType': {'id': 'type'}, 'errors': []}}
                if operation == 'categoryCreate':
                    category_nodes[value['slug']] = {'id': value['slug']}
                    return {operation: {'category': category_nodes[value['slug']], 'errors': []}}
                if operation == 'productCreate':
                    state['creates'] += 1
                    state['product'] = {'id': 'product', 'metadata': value['metadata'], 'variants': [], 'media': []}
                    raise CommandError('Simulated lost response after commit')
                if operation == 'productVariantCreate':
                    state['variant_creates'] += 1
                    variant = {'id': 'variant', 'sku': value['sku']}
                    state['product']['variants'].append(variant)
                    return {operation: {'productVariant': variant, 'errors': []}}
                if operation == 'productMediaCreate':
                    state['media_creates'] += 1
                    state['product']['media'].append({'id': 'media', 'alt': value['alt']})
                    return {operation: {'media': {'id': 'media'}, 'errors': []}}
                if operation == 'productVariantChannelListingUpdate':
                    return {operation: {'variant': {'id': 'variant'}, 'errors': []}}
                return {operation: {'product': {'id': 'product'}, 'errors': []}}
            if 'channels{' in query:
                return {'channels': []}
            if 'productTypes(' in query:
                return {'productTypes': {'edges': types}}
            if 'category(slug:' in query:
                return {'category': category_nodes.get(variables['slug'])}
            return {'product': deepcopy(state['product'])}
        with patch.object(importer, 'request', side_effect=provider), patch.object(importer, 'image', return_value=b'jpeg'):
            channel_id, type_id, categories = importer.prepare()
            with self.assertRaisesMessage(CommandError, 'Simulated'):
                importer.import_record(build_dataset()[0], channel_id, type_id, categories)
            importer.import_record(build_dataset()[0], channel_id, type_id, categories)
            importer.import_record(build_dataset()[0], channel_id, type_id, categories)
        self.assertEqual((state['creates'], state['variant_creates'], state['media_creates']), (1, 1, 1))

    def test_collision_refuses_non_demo_product(self):
        """Never overwrite products without the expected ownership marker."""
        importer = SaleorSeeder()
        with patch.object(importer, 'request', return_value={'product': {'id': 'existing', 'metadata': []}}), patch.object(importer, 'mutate') as mutation:
            with self.assertRaisesMessage(CommandError, 'non-sample'):
                importer.import_record(build_dataset()[0], 'channel', 'type', {})
        mutation.assert_not_called()

    def test_privileged_transport_and_redacted_network_failure(self):
        """Send operator credentials only through the seeder; do not echo failures."""
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":{"channels":[]}}'
        with override_settings(SALEOR_APP_TOKEN='private-token'), patch('apps.catalog.demo.urlopen', return_value=response) as transport:
            SaleorSeeder().request('{channels{id}}', {})
            self.assertEqual(transport.call_args.args[0].get_header('Authorization'), 'Bearer private-token')
        with patch('apps.catalog.demo.urlopen', side_effect=URLError('private-token')):
            with self.assertRaises(CommandError) as error:
                SaleorSeeder().request('{channels{id}}', {})
        self.assertNotIn('private-token', str(error.exception))

    def test_images_fail_closed_and_cache(self):
        """Reject arbitrary URLs and non-images; reuse a successful curated JPEG."""
        importer = SaleorSeeder()
        response = MagicMock()
        url = build_dataset()[0]['image_url']
        response.__enter__.return_value.geturl.return_value = url
        stream = io.BytesIO()
        Image.new('RGB', (2, 2)).save(stream, format='JPEG')
        response.__enter__.return_value.read.return_value = stream.getvalue()
        with tempfile.TemporaryDirectory() as cache, override_settings(DEMO_IMAGE_CACHE_DIR=cache, DEMO_IMAGE_MODE="NETWORK_ONLY"), patch('apps.catalog.demo_images.urlopen', return_value=response) as transport:
            self.assertEqual(importer.image(url), importer.image(url))
            self.assertEqual(transport.call_count, 1)
            with self.assertRaises(CommandError):
                importer.image('http://127.0.0.1/private')
        importer.images.clear()
        response.__enter__.return_value.read.return_value = b'<html>not an image</html>'
        with tempfile.TemporaryDirectory() as cache, override_settings(DEMO_IMAGE_CACHE_DIR=cache, DEMO_IMAGE_MODE="NETWORK_ONLY"), patch('apps.catalog.demo_images.urlopen', return_value=response):
            with self.assertRaises(CommandError):
                importer.image(url)

    def test_multipart_upload_includes_graphql_mapping_and_jpeg(self):
        """Use the Saleor Upload scalar through the GraphQL multipart protocol."""
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"data":{"productMediaCreate":{"errors":[],"media":{"id":"media"}}}}'
        with patch('apps.catalog.demo.urlopen', return_value=response) as transport:
            result = SaleorSeeder().mutate('productMediaCreate', 'ProductMediaCreateInput',
                {'product': 'p1', 'image': None, 'alt': 'Sample CC0'}, 'media{id}', image=b'\xff\xd8\xffJPEG')
        self.assertEqual(result['media']['id'], 'media')
        request = transport.call_args.args[0]
        self.assertTrue(request.get_header('Content-type').startswith('multipart/form-data; boundary='))
        self.assertIn(b'"variables.input.image"', request.data)
        self.assertIn(b'Content-Type: image/jpeg', request.data)
        self.assertIn(b'\xff\xd8\xffJPEG', request.data)
