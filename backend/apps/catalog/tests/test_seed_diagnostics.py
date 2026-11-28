# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only preflight and safe operation-specific Saleor seed failures."""
import io
import json
from copy import deepcopy
from pathlib import Path
import socket
import re
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from graphql import build_schema, parse, validate
from apps.catalog.demo import SaleorSeeder, REQUIRED_APP_PERMISSIONS


class SeedDiagnosticsTests(SimpleTestCase):
    def response(self, value):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(value).encode()
        return response

    def test_readonly_check_uses_pinned_documents_and_no_mutations(self):
        schema = build_schema((Path(__file__).parent / 'fixtures/saleor-3.23.44.graphql').read_text())
        documents = []

        def provider(query, variables, image=None):
            self.assertEqual(validate(schema, parse(query)), [])
            self.assertFalse(query.startswith('mutation'))
            documents.append(query)
            if query.startswith('{app'):
                return {'app': {'id': 'app', 'isActive': True, 'permissions': [{'code': code} for code in REQUIRED_APP_PERMISSIONS]}}
            return {'shop': {'version': '3.23.44'}}

        with patch.object(SaleorSeeder, 'request', side_effect=provider), self.settings(SALEOR_APP_TOKEN='p' * 30):
            output = io.StringIO()
            call_command('check_saleor', stdout=output)
        self.assertEqual(len(documents), 2)
        self.assertIn('3.23.44', output.getvalue())
        self.assertNotIn('private-token', output.getvalue())

    def test_empty_token_and_wrong_identity_are_distinct(self):
        with self.settings(SALEOR_APP_TOKEN=''), patch('apps.catalog.demo.urlopen') as network:
            with self.assertRaisesMessage(CommandError, 'SALEOR_APP_AUTH'):
                SaleorSeeder().check()
        network.assert_not_called()
        with self.settings(SALEOR_APP_TOKEN='c' * 30), patch.object(SaleorSeeder, 'request', return_value={'app': None}):
            with self.assertRaisesMessage(CommandError, 'SALEOR_APP_AUTH'):
                SaleorSeeder().check()

    def test_missing_permission_reports_only_required_permission_names(self):
        with self.settings(SALEOR_APP_TOKEN='c' * 30), patch.object(SaleorSeeder, 'request', return_value={'app': {'isActive': True, 'permissions': [{'code': 'MANAGE_PRODUCTS'}]}}):
            with self.assertRaisesMessage(CommandError, 'SALEOR_APP_PERMISSION') as failure:
                SaleorSeeder().check()
        self.assertIn('MANAGE_CHANNELS', str(failure.exception))

    def test_historical_two_permission_app_fails_before_shop_or_catalog(self):
        """Reproduce the reported missing product-type grant at read-only preflight."""
        app = {'app': {'isActive': True, 'permissions': [
            {'code': 'MANAGE_PRODUCTS'}, {'code': 'MANAGE_CHANNELS'}]}}
        with self.settings(SALEOR_APP_TOKEN='c' * 30), patch.object(SaleorSeeder, 'request', return_value=app) as request:
            with self.assertRaisesMessage(CommandError, 'MANAGE_PRODUCT_TYPES_AND_ATTRIBUTES') as failure:
                SaleorSeeder().check()
        request.assert_called_once_with('{app{id isActive permissions{code}}}', {})
        self.assertIn('builtin-setup', str(failure.exception))

    def test_required_grants_cover_every_import_mutation_in_pinned_schema(self):
        """SDL authorization contracts must match the importer grant set, not just input types."""
        schema = build_schema((Path(__file__).parent / 'fixtures/saleor-3.23.44.graphql').read_text())
        # Collect actual fixed mutation names from the importer so a new step is checked.
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(SaleorSeeder))
        mutations = {node.args[0].value for node in ast.walk(tree)
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                     and node.func.attr == 'mutate' and node.args and isinstance(node.args[0], ast.Constant)}
        self.assertIn('productTypeCreate', mutations)
        required = set()
        for name in mutations:
            description = schema.mutation_type.fields[name].description
            clause = re.search(r'Requires one of the following permissions: ([A-Z_, ]+)\.', description)
            self.assertIsNotNone(clause, name)
            grants = set(clause[1].split(', '))
            self.assertTrue(grants & REQUIRED_APP_PERMISSIONS, name)
            required.update(grants)
        self.assertEqual(required, REQUIRED_APP_PERMISSIONS)

    def test_graphql_errors_are_classified_without_echoing_sensitive_text(self):
        cases = [('You do not have permission: private-token', 'SALEOR_GRAPHQL_PERMISSION'),
                 ('Invalid token private-token', 'SALEOR_APP_AUTH'),
                 ('Cannot query field private-token', 'SALEOR_GRAPHQL_SCHEMA'),
                 ('Internal exception private-token', 'SALEOR_GRAPHQL_ERROR')]
        for message, code in cases:
            with self.subTest(code=code), patch('apps.catalog.demo.urlopen', return_value=self.response({'data': None, 'errors': [{'message': message}]})):
                with self.assertRaisesMessage(CommandError, code) as failure:
                    SaleorSeeder().request('{channels{id}}', {})
                self.assertIn('operation=channels', str(failure.exception))
                self.assertNotIn('private-token', str(failure.exception))

    def test_http_400_graphql_validation_is_not_hidden_by_http_error(self):
        error = HTTPError('http://private-host', 400, 'private-token', {}, io.BytesIO(json.dumps({'errors': [{'message': 'Unknown argument private-token'}]}).encode()))
        with patch('apps.catalog.demo.urlopen', side_effect=error):
            with self.assertRaisesMessage(CommandError, 'SALEOR_GRAPHQL_SCHEMA') as failure:
                SaleorSeeder().request('{channels{id}}', {})
        self.assertNotIn('private-token', str(failure.exception))

    def test_http_status_timeout_and_network_are_safe_and_not_retried(self):
        for error, code in [(HTTPError('http://private-host', 403, 'private-token', {}, io.BytesIO()), 'SALEOR_HTTP_403'),
                            (URLError(socket.timeout()), 'SALEOR_TIMEOUT'),
                            (URLError('private-token'), 'SALEOR_NETWORK')]:
            with self.subTest(code=code), patch('apps.catalog.demo.urlopen', side_effect=error) as network:
                with self.assertRaisesMessage(CommandError, code) as failure:
                    SaleorSeeder().request('{channels{id}}', {})
                self.assertNotIn('private-token', str(failure.exception))
                self.assertEqual(network.call_count, 1)

    def test_oversized_or_invalid_response_is_specific(self):
        for raw, code in [(b'x' * 101, 'SALEOR_RESPONSE_TOO_LARGE'), (b'<html>proxy</html>', 'SALEOR_INVALID_RESPONSE'), (b'{"data":null}', 'SALEOR_INVALID_RESPONSE')]:
            response = MagicMock()
            response.__enter__.return_value.read.return_value = raw
            with self.settings(SALEOR_RESPONSE_MAX_BYTES=100), patch('apps.catalog.demo.urlopen', return_value=response):
                with self.assertRaisesMessage(CommandError, code):
                    SaleorSeeder().request('{channels{id}}', {})

    def test_failed_preflight_never_fetches_images_or_mutates_catalog(self):
        policy = deepcopy(settings.POLICY)
        policy['demo']['allow_seed'] = True
        with self.settings(DEBUG=True, FUZZY_PANCAKE_ENVIRONMENT='local', NGROK_ENDPOINT='', POLICY=policy, SALEOR_APP_TOKEN='c' * 30), patch.object(SaleorSeeder, 'check', side_effect=CommandError('SALEOR_APP_AUTH')), patch.object(SaleorSeeder, 'image') as image, patch.object(SaleorSeeder, 'prepare') as prepare:
            with self.assertRaisesMessage(CommandError, 'SALEOR_APP_AUTH'):
                call_command('seed_catalog')
        image.assert_not_called()
        prepare.assert_not_called()
