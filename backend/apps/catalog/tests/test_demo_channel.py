# SPDX-License-Identifier: AGPL-3.0-only
"""Keep existing channel currencies/states intact while preparing sample data."""
from copy import deepcopy
import io
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.catalog.demo import SaleorSeeder


class DemoChannelTests(SimpleTestCase):
    def channels(self, slug='default-channel', currency='USD', active=True):
        return [{'id': 'existing', 'slug': slug, 'currencyCode': currency, 'isActive': active}]

    def local_policy(self):
        policy = deepcopy(settings.POLICY)
        policy['demo']['allow_seed'] = True
        return self.settings(POLICY=policy, FUZZY_PANCAKE_ENVIRONMENT='local', DEBUG=True, NGROK_ENDPOINT='')

    def test_existing_usd_channel_is_not_rewritten_and_error_shows_actual_currency(self):
        with self.settings(SALEOR_CHANNEL='default-channel'), patch.object(SaleorSeeder, 'request', return_value={'channels': self.channels()}), patch.object(SaleorSeeder, 'mutate') as mutation:
            with self.assertRaisesMessage(CommandError, 'SALEOR_CHANNEL_CURRENCY') as failure:
                SaleorSeeder().prepare()
        self.assertIn('actual="USD"', str(failure.exception))
        self.assertIn('expected=VND', str(failure.exception))
        mutation.assert_not_called()

    def test_inactive_matching_currency_is_not_implicitly_activated(self):
        with self.settings(SALEOR_CHANNEL='default-channel'), patch.object(SaleorSeeder, 'request', return_value={'channels': self.channels(currency='VND', active=False)}), patch.object(SaleorSeeder, 'mutate') as mutation:
            with self.assertRaisesMessage(CommandError, 'SALEOR_CHANNEL_INACTIVE'):
                SaleorSeeder().prepare()
        mutation.assert_not_called()

    def test_native_dedicated_channel_creation_is_schema_valid_and_resumable(self):
        schema = build_schema((Path(__file__).parent / 'fixtures/saleor-3.23.44.graphql').read_text())
        rows = self.channels()
        mutations = []

        def provider(query, variables, image=None):
            document = parse(query)
            self.assertEqual(validate(schema, document), [])
            self.assertIsInstance(get_variable_values(schema, document.definitions[0].variable_definitions, variables), dict)
            if query.startswith('mutation'):
                operation = document.definitions[0].selection_set.selections[0].name.value
                mutations.append(operation)
                self.assertEqual(operation, 'channelCreate')
                value = variables['input']
                row = dict(id='demo', slug=value['slug'], currencyCode=value['currencyCode'], isActive=value['isActive'])
                rows.append(row)
                return {'channelCreate': {'channel': row, 'errors': []}}
            return {'channels': rows}

        with self.local_policy(), patch.object(SaleorSeeder, 'check', return_value='3.23.44'), patch.object(SaleorSeeder, 'request', side_effect=provider):
            for _ in range(2):
                output = io.StringIO()
                call_command('prepare_demo_channel', stdout=output)
                self.assertIn('cxtra-demo-vnd', output.getvalue())
        self.assertEqual(mutations, ['channelCreate'])
        self.assertEqual(rows[0], self.channels()[0])
        self.assertEqual(rows[1]['currencyCode'], 'VND')

    def test_conflicting_reserved_slug_fails_instead_of_mutating_existing_channel(self):
        with self.local_policy(), patch.object(SaleorSeeder, 'check', return_value='3.23.44'), patch.object(SaleorSeeder, 'request', return_value={'channels': self.channels(slug='cxtra-demo-vnd')}), patch.object(SaleorSeeder, 'mutate') as mutation:
            with self.assertRaisesMessage(CommandError, 'SALEOR_CHANNEL_CURRENCY'):
                call_command('prepare_demo_channel', stdout=io.StringIO())
        mutation.assert_not_called()

    def test_channel_diagnostics_are_read_only_and_report_selected_mismatch(self):
        with self.settings(SALEOR_CHANNEL='default-channel'), patch.object(SaleorSeeder, 'check', return_value='3.23.44'), patch.object(SaleorSeeder, 'request', return_value={'channels': self.channels()}), patch.object(SaleorSeeder, 'mutate') as mutation:
            output = io.StringIO()
            with self.assertRaisesMessage(CommandError, 'SALEOR_CHANNEL_CURRENCY'):
                call_command('check_saleor', channels=True, stdout=output)
        self.assertIn('currency="USD"', output.getvalue())
        self.assertIn('active=true', output.getvalue())
        mutation.assert_not_called()

    def test_missing_channel_diagnostics_do_not_create_it(self):
        with patch.object(SaleorSeeder, 'check', return_value='3.23.44'), patch.object(SaleorSeeder, 'request', return_value={'channels': []}), patch.object(SaleorSeeder, 'mutate') as mutation:
            output = io.StringIO()
            call_command('check_saleor', channels=True, stdout=output)
        self.assertIn('does not exist yet', output.getvalue())
        mutation.assert_not_called()

    def test_channel_preparation_is_local_only_before_network(self):
        with self.settings(FUZZY_PANCAKE_ENVIRONMENT='production'), patch.object(SaleorSeeder, 'check') as check:
            with self.assertRaises(CommandError):
                call_command('prepare_demo_channel', stdout=io.StringIO())
        check.assert_not_called()

    def test_malformed_channel_response_is_not_success(self):
        with patch.object(SaleorSeeder, 'request', return_value={'channels': None}):
            with self.assertRaisesMessage(CommandError, 'SALEOR_INVALID_RESPONSE'):
                SaleorSeeder().ensure_channel('cxtra-demo-vnd')
