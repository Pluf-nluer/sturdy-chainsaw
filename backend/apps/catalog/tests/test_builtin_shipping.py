# SPDX-License-Identifier: AGPL-3.0-only
"""Pinned SDL plus stateful relationship/recovery checks (no live Saleor)."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from graphql import build_schema, parse, validate, get_variable_values
from apps.catalog.builtin_shipping import ShippingSeeder

SLUG = 'cxtra-builtin-dispatch'
ZONE = 'CXTRA Builtin external-carrier VN'
METHOD = 'Seller-arranged carrier — fees outside checkout'


class ShippingProvider:
    """Require persisted common channel assignments before zone/warehouse binding.

    This provider additionally validates every document/variable against the pinned
    native SDL; it exercises business relationships that SDL alone cannot enforce.
    """
    def __init__(self, schema):
        self.schema = schema
        self.warehouse = None
        self.channel_warehouses = []
        self.zone = None
        self.calls = []
        self.fail_after = None
        self.reject_channel = False

    def request(self, document, variables, image=None):
        tree = parse(document)
        errors = validate(self.schema, tree)
        if errors:
            raise AssertionError(errors)
        variable_errors = get_variable_values(self.schema, tree.definitions[0].variable_definitions, variables)
        if isinstance(variable_errors, list):
            raise AssertionError(variable_errors)
        field = tree.definitions[0].selection_set.selections[0].name.value
        self.calls.append((field, deepcopy(variables)))
        values = variables.get('input', {})
        if field == 'warehouses':
            return {'warehouses': {'edges': [{'node': deepcopy(self.warehouse)}] if self.warehouse else []}}
        if field == 'channel':
            return {'channel': {'id': 'c', 'warehouses': [{'id': w} for w in self.channel_warehouses]}}
        if field == 'shippingZones':
            return {'shippingZones': {'edges': [{'node': deepcopy(self.zone)}] if self.zone else [],
                                      'pageInfo': {'hasNextPage': False}}}
        errors = []
        if field == 'createWarehouse':
            if self.warehouse:
                raise AssertionError('Duplicate reserved warehouse creation')
            self.warehouse = {'id': 'w', 'slug': values['slug']}
            output = {'warehouse': deepcopy(self.warehouse)}
        elif field == 'updateWarehouse':
            self.warehouse.update(values)
            output = {'warehouse': {'id': 'w'}}
        elif field == 'channelUpdate':
            output = {'channel': {'id': 'c'}}
            if self.reject_channel:
                errors = [{'field': 'addWarehouses', 'code': 'INVALID'}]
            else:
                self.channel_warehouses.extend(w for w in values['addWarehouses'] if w not in self.channel_warehouses)
        elif field == 'shippingZoneCreate':
            if self.zone:
                raise AssertionError('Duplicate reserved zone creation')
            if any(w not in self.channel_warehouses for w in values.get('addWarehouses', [])):
                errors = [{'field': 'addWarehouses', 'code': 'INVALID'}]
                output = {'shippingZone': None}
            else:
                self.zone = {'id': 'z', 'name': values['name'],
                             'channels': [{'id': c} for c in values.get('addChannels', [])],
                             'warehouses': [{'id': w} for w in values.get('addWarehouses', [])], 'shippingMethods': []}
                output = {'shippingZone': {'id': 'z'}}
        elif field == 'shippingZoneUpdate':
            if 'name' in values: self.zone['name'] = values['name']
            output = {'shippingZone': {'id': 'z'}}
            if any(w not in self.channel_warehouses or {'id': 'c'} not in self.zone['channels']
                   for w in values.get('addWarehouses', [])):
                errors = [{'field': 'addWarehouses', 'code': 'INVALID'}]
            else:
                for key, output_key in (('addChannels', 'channels'), ('addWarehouses', 'warehouses')):
                    for value in values.get(key, []):
                        if {'id': value} not in self.zone[output_key]:
                            self.zone[output_key].append({'id': value})
        elif field == 'shippingPriceCreate':
            if self.zone['shippingMethods']:
                raise AssertionError('Duplicate reserved method creation')
            self.zone['shippingMethods'].append({'id': 'm', 'name': values['name'], 'channelListings': []})
            output = {'shippingMethod': {'id': 'm'}}
        elif field == 'shippingMethodChannelListingUpdate':
            if {'id': 'c'} not in self.zone['channels']:
                raise AssertionError('Cannot price shipping in an unassigned channel')
            listing = values['addChannels'][0]
            self.zone['shippingMethods'][0]['channelListings'] = [
                {'channel': {'id': listing['channelId']}, 'price': {'amount': listing['price'], 'currency': 'VND'}}]
            output = {'shippingMethod': {'id': 'm'}}
        else:
            raise AssertionError(field)
        if field == self.fail_after and not errors:
            self.fail_after = None
            raise CommandError('SALEOR_NETWORK: simulated response lost after committed write')
        return {field: {'errors': errors, **output}}

    def writes(self):
        return [c for c in self.calls if c[0] not in ('warehouses', 'channel', 'shippingZones')]


@override_settings(SALEOR_SHIPPING_APP_TOKEN='s'*30)
class ShippingContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = build_schema((Path(__file__).parent/'fixtures/saleor-3.23.44.graphql').read_text())

    def ensure(self, provider):
        with patch.object(ShippingSeeder, 'request', side_effect=provider.request):
            ShippingSeeder().ensure('c')

    def test_all_seed_documents_match_pinned_schema_and_persisted_relationship_order(self):
        provider = ShippingProvider(self.schema)
        self.ensure(provider)
        fields = [c[0] for c in provider.calls]
        self.assertLess(fields.index('channelUpdate'), fields.index('shippingZoneCreate'))
        self.assertLess(fields.index('shippingZoneCreate'), fields.index('shippingZoneUpdate'))
        create = next(v['input'] for f, v in provider.calls if f == 'shippingZoneCreate')
        self.assertNotIn('addWarehouses', create)
        self.assertEqual(provider.zone['warehouses'], [{'id': 'w'}])
        self.assertEqual(provider.zone['shippingMethods'][0]['channelListings'][0]['price']['amount'], '0')

    def test_resume_existing_warehouse_from_reported_failure(self):
        provider = ShippingProvider(self.schema)
        provider.warehouse = {'id': 'w', 'slug': SLUG}
        self.ensure(provider)
        self.assertNotIn('createWarehouse', [c[0] for c in provider.calls])
        self.assertEqual(provider.channel_warehouses, ['w'])

    def test_repeat_fully_configured_setup_performs_no_mutations(self):
        provider = ShippingProvider(self.schema)
        self.ensure(provider)
        provider.calls.clear()
        self.ensure(provider)
        self.assertEqual(provider.writes(), [])

    def test_zone_missing_channel_is_repaired_before_warehouse_assignment(self):
        provider = ShippingProvider(self.schema)
        provider.warehouse = {'id': 'w', 'slug': SLUG}
        provider.zone = {'id': 'z', 'name': ZONE, 'channels': [{'id': 'other-channel'}],
                         'warehouses': [{'id': 'other-warehouse'}], 'shippingMethods': []}
        self.ensure(provider)
        updates = [v['input'] for f, v in provider.calls if f == 'shippingZoneUpdate']
        self.assertEqual(updates, [{'addChannels': ['c']}, {'addWarehouses': ['w']}])
        self.assertIn({'id': 'other-channel'}, provider.zone['channels'])
        self.assertIn({'id': 'other-warehouse'}, provider.zone['warehouses'])
        self.assertFalse(any(f == 'shippingZoneCreate' for f, _ in provider.calls))

    def test_lost_response_after_each_write_can_resume_without_duplicate_resources(self):
        for field in ('createWarehouse', 'channelUpdate', 'shippingZoneCreate', 'shippingZoneUpdate',
                      'shippingPriceCreate', 'shippingMethodChannelListingUpdate'):
            with self.subTest(field=field):
                provider = ShippingProvider(self.schema)
                provider.fail_after = field
                with self.assertRaisesMessage(CommandError, 'SALEOR_NETWORK'):
                    self.ensure(provider)
                self.ensure(provider)
                self.assertEqual(len(provider.zone['shippingMethods']), 1)
                self.assertEqual(provider.zone['warehouses'], [{'id': 'w'}])
                self.assertEqual(provider.channel_warehouses, ['w'])

    def test_rejected_channel_assignment_stops_before_zone_mutation(self):
        provider = ShippingProvider(self.schema)
        provider.reject_channel = True
        with self.assertRaisesMessage(CommandError, 'channelUpdate: INVALID at addWarehouses'):
            self.ensure(provider)
        self.assertIsNone(provider.zone)
        self.assertFalse(any(f.startswith('shippingZone') for f, _ in provider.writes()))

    def test_edited_nonzero_shipping_rate_is_preserved(self):
        provider = ShippingProvider(self.schema)
        self.ensure(provider)
        price = provider.zone['shippingMethods'][0]['channelListings'][0]['price']
        price['amount'] = '25000'
        provider.calls.clear()
        with self.assertRaisesMessage(CommandError, 'shipping price was edited'):
            self.ensure(provider)
        self.assertEqual(price['amount'], '25000')
        self.assertEqual(provider.writes(), [])

    def test_old_reserved_shipping_names_are_migrated_without_new_native_ids(self):
        provider=ShippingProvider(self.schema)
        self.ensure(provider)
        provider.warehouse.update(slug='cxtra-license-dispatch', name='CXTRA License dispatch')
        provider.zone['name']='CXTRA License external-carrier VN'
        provider.calls.clear()
        self.ensure(provider)
        self.assertEqual(provider.warehouse['id'],'w');self.assertEqual(provider.zone['id'],'z')
        self.assertEqual(provider.warehouse['slug'],SLUG);self.assertEqual(provider.zone['name'],ZONE)
        self.assertFalse(any(f in ('createWarehouse','shippingZoneCreate','shippingPriceCreate') for f,_ in provider.writes()))

    def test_product_total_is_opt_in_and_uses_public_channel_query(self):
        from apps.catalog.schema import CatalogQuery
        with patch('apps.catalog.schema.saleor_query', return_value={
                'products': {'edges': [], 'pageInfo': {'hasNextPage': False, 'endCursor': None}, 'totalCount': 100}}) as query:
            result = CatalogQuery.resolve_products(None, None, include_total=True)
        self.assertEqual(result['total_count'], 100)
        self.assertIn('totalCount', query.call_args.args[0])
