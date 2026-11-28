# SPDX-License-Identifier: AGPL-3.0-only
"""Contract-checked native import, interrupted writes and preservation of seller edits."""
import copy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from django.conf import settings
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.catalog.models import ManagedProduct
from apps.catalog.management import scoped_product
from apps.core.errors import DomainError
from .accounts import seed_accounts
from .importer import FuzcakeImporter, import_catalog, preflight, LOOKUP, opening_inventory
from .models import CatalogImport, Persona
from .source_images import canonical_image, cached_image


class ContractNative(FuzcakeImporter):
    schema = None

    def __init__(self, report=None):
        super().__init__(report)
        self.node = None
        self.calls = []
        self.lose_product_response = False
        self.lose_variant_response = False
        self.lose_price_response = False
        self.fail_media_before_write = False
        self.bad_product_response = False

    def check(self):
        return '3.23.44'

    def prepare(self, records):
        return 'channel', 'type', {'First collection': 'category'}

    def request(self, query, variables, image=None):
        document = parse(query)
        errors = validate(self.schema, document)
        if errors:
            raise AssertionError(str(errors))
        if document.definitions[0].variable_definitions:
            checked = get_variable_values(self.schema, document.definitions[0].variable_definitions, variables)
            if isinstance(checked, list):
                raise AssertionError(str(checked))
        name = document.definitions[0].selection_set.selections[0].name.value
        if not query.startswith('mutation'):
            return {'product': copy.deepcopy(self.node)}
        self.calls.append(name)
        v = variables['input']
        if name == 'productCreate':
            self.node = {'id': 'native-product', 'slug': v['slug'], 'externalReference': v['externalReference'],
                         'metadata': v['metadata'], 'variants': [], 'media': [], 'channelListings': []}
            if self.lose_product_response:
                self.lose_product_response = False
                raise CommandError('SALEOR_TIMEOUT')
            result = {key:self.node[key] for key in ('id','externalReference','metadata')}
            if self.bad_product_response:
                self.bad_product_response=False
                result['externalReference']='another-listing'
            return {name: {'errors': [], 'product': result}}
        if name == 'productVariantCreate':
            row = {'id': 'native-variant', 'sku': v['sku'], 'externalReference': v['externalReference'], 'trackInventory': v['trackInventory'],
                   'stocks': [{'warehouse': {'id': row['warehouse']}, 'quantity': row['quantity']} for row in v.get('stocks', [])], 'channelListings': []}
            self.node['variants'].append(row)
            if self.lose_variant_response:
                self.lose_variant_response = False
                raise CommandError('SALEOR_TIMEOUT')
            return {name: {'errors': [], 'productVariant': copy.deepcopy(row)}}
        if name == 'productMediaCreate':
            if self.fail_media_before_write:
                raise CommandError('SALEOR_TIMEOUT')
            self.node['media'].append({'id': 'media', 'alt': v['alt']})
            return {name: {'errors': [], 'media': {'id': 'media'}}}
        if name == 'productChannelListingUpdate':
            listing = self.node['channelListings']
            if not listing:
                listing.append({'channel': {'id': 'channel'}, 'isPublished': False, 'visibleInListings': False, 'isAvailableForPurchase': False})
                self.node['variants'][0]['channelListings'].append({'channel': {'id': 'channel'}, 'price': None})
            update = v['updateChannels'][0]
            for key in ('isPublished', 'visibleInListings', 'isAvailableForPurchase'):
                if key in update:listing[0][key] = update[key]
            return {name: {'errors': [], 'product': {'id': self.node['id']}}}
        if name == 'productVariantChannelListingUpdate':
            self.node['variants'][0]['channelListings'][0]['price'] = {'amount': v[0]['price'], 'currency': 'VND'}
            if self.lose_price_response:
                self.lose_price_response = False
                raise CommandError('SALEOR_TIMEOUT')
            return {name: {'errors': [], 'variant': {'id': 'native-variant'}}}
        raise AssertionError(name)


@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CatalogImportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ContractNative.schema = build_schema((Path(__file__).parents[1] / 'catalog/tests/fixtures/saleor-3.23.44.graphql').read_text())

    def setUp(self):
        self.record = {'source_id': 56345, 'sku': 'FUZCAKE-CARD-56345', 'slug': 'fuzcake-card-56345',
            'name': 'Wizard Cookie', 'price': 563450, 'currency': 'VND', 'image_url': 'https://cookierunbraverse.com/card.webp',
            'category': 'First collection', 'description': '<Discard 1 card.>', 'attributes': {'card_rare': 'Rare'},
            'attribution': 'Source artist', 'source_record': {'card_idx': 56345}}
        seed_accounts({'CUSTOMER': 'Customer-password-537!', 'SELLER': 'Seller-password-629!', 'ADMIN': 'Admin-password-918!'})
        self.native = ContractNative()
        self.enterContext(patch('apps.fuzcake.importer.FuzcakeImporter', return_value=self.native))
        self.enterContext(patch('apps.fuzcake.importer.cached_image', return_value=b'verified-jpeg'))
        policy = copy.deepcopy(settings.POLICY);policy['seller_delivery']['enabled'] = False
        self.enterContext(override_settings(POLICY=policy))

    def run_import(self):
        return import_catalog([self.record], lambda message: None)

    def test_opening_stock_reconciles_lost_variant_response_without_replenishing(self):
        policy = copy.deepcopy(settings.POLICY); policy['seller_delivery']['enabled'] = True
        self.native.lose_variant_response = True
        with override_settings(POLICY=policy), patch('apps.catalog.builtin_shipping.ShippingSeeder.ensure', return_value='warehouse'):
            with self.assertRaises(CommandError): self.run_import()
            entry = CatalogImport.objects.get()
            self.assertEqual(entry.pending_step, 'VARIANT')
            self.assertEqual(entry.inventory_plan, opening_inventory(self.record['source_id'], 'warehouse'))
            stock = self.native.node['variants'][0]['stocks'][0]
            original = stock['quantity']; stock['quantity'] = original + 1
            with self.assertRaisesRegex(CommandError, 'No mutation was repeated'): self.run_import()
            self.assertEqual(self.native.calls.count('productVariantCreate'), 1)
            stock['quantity'] = original
            self.run_import()
            stock['quantity'] = 1
            self.run_import()
            self.assertEqual(stock['quantity'], 1)
            self.assertEqual(self.native.calls.count('productVariantCreate'), 1)

    def test_opening_stock_distribution_and_legacy_no_warehouse(self):
        quantities = {opening_inventory(index, 'warehouse')['quantity'] for index in range(1, 101)}
        self.assertIn(0, quantities); self.assertIn(4, quantities)
        self.assertTrue(any(value > 10 for value in quantities))
        self.assertEqual(opening_inventory(12, None), {})
        self.run_import()
        self.assertEqual(CatalogImport.objects.get().inventory_plan, {})
        policy = copy.deepcopy(settings.POLICY); policy['seller_delivery']['enabled'] = True
        with override_settings(POLICY=policy), patch('apps.catalog.builtin_shipping.ShippingSeeder.ensure', return_value='warehouse'):
            self.run_import()
        self.assertEqual(CatalogImport.objects.get().inventory_plan, {})

    def test_catalog_preparation_uses_valid_native_documents_and_fixed_vnd_prices(self):
        observed=[]
        def transport(query,values,image=None):
            document=parse(query)
            self.assertEqual(validate(ContractNative.schema,document),[])
            checked=get_variable_values(ContractNative.schema,document.definitions[0].variable_definitions,values)
            self.assertIsInstance(checked,dict)
            field=document.definitions[0].selection_set.selections[0].name.value
            if field=='channels':return {'channels':[]}
            if field=='productTypes':return {'productTypes':{'edges':[]}}
            if field=='category':return {'category':None}
            observed.append((field,values['input']))
            shape={'channelCreate':('channel',{'id':'channel','slug':settings.SALEOR_CHANNEL,'currencyCode':'VND','isActive':True}),
                   'productTypeCreate':('productType',{'id':'type'}),'categoryCreate':('category',{'id':'category'})}
            key,result=shape[field]
            return {field:{'errors':[],key:result}}
        with patch.object(self.native,'request',side_effect=transport):
            result=FuzcakeImporter.prepare(self.native,[self.record])
        self.assertEqual(result,('channel','type',{'First collection':'category'}))
        self.assertEqual(observed[0][1]['currencyCode'],'VND')
        with patch.object(self.native,'channels',return_value=[{'id':'channel','slug':settings.SALEOR_CHANNEL,'currencyCode':'USD','isActive':True}]),patch.object(self.native,'mutate') as write:
            with self.assertRaises(CommandError):FuzcakeImporter.prepare(self.native,[self.record])
            write.assert_not_called()

    def test_published_import_has_owned_binding_and_rerun_preserves_edits(self):
        self.assertEqual(self.run_import(), 1)
        entry = CatalogImport.objects.select_related('product').get()
        self.assertTrue(entry.ready);self.assertEqual(entry.product.sync_status, 'READY')
        self.assertEqual(entry.product.price, 563450)
        self.assertEqual(entry.product.store.owner.persona.index, 185)
        self.assertEqual(entry.product.saleor_id, 'native-product')
        entry.product.name = 'Seller edited title';entry.product.price = 900000;entry.product.revision = 2;entry.product.save()
        count = len(self.native.calls)
        self.run_import()
        entry.product.refresh_from_db()
        self.assertEqual(entry.product.name, 'Seller edited title');self.assertEqual(entry.product.price, 900000)
        self.assertEqual(len(self.native.calls), count)

    def test_lost_create_and_price_responses_are_reconciled_without_duplicate_writes(self):
        self.native.lose_product_response = True
        with self.assertRaises(CommandError):self.run_import()
        self.assertEqual(CatalogImport.objects.get().pending_step, 'PRODUCT')
        self.native.lose_price_response = True
        with self.assertRaises(CommandError):self.run_import()
        self.assertEqual(CatalogImport.objects.get().pending_step, 'PRICE')
        self.run_import()
        self.assertEqual(self.native.calls.count('productCreate'), 1)
        self.assertEqual(self.native.calls.count('productVariantChannelListingUpdate'), 1)
        self.assertTrue(CatalogImport.objects.get().ready)

    def test_unconfirmed_media_stops_without_retry_and_locks_product_edits(self):
        self.native.fail_media_before_write = True
        with self.assertRaises(CommandError):self.run_import()
        product = CatalogImport.objects.get().product
        with self.assertRaises(DomainError):scoped_product(product.store.owner, product.pk)
        from types import SimpleNamespace
        from apps.catalog.management import admin_edit
        admin=Persona.objects.get(index=200).user
        with self.assertRaises(DomainError):admin_edit(SimpleNamespace(user=admin),product.saleor_id,{'name':'Manual edit'},1)
        from django.core.management import call_command
        from io import StringIO
        output=StringIO()
        call_command('fuzcake_import_status',source_id=self.record['source_id'],stdout=output)
        self.assertIn('MEDIA',output.getvalue())
        count = len(self.native.calls)
        with self.assertRaisesRegex(CommandError, 'No mutation was repeated'):self.run_import()
        self.assertEqual(len(self.native.calls), count)
        self.record['source_record']['card_idx'] = 9
        with self.assertRaisesRegex(CommandError, 'source record changed'):self.run_import()

    def test_wrong_native_create_reference_needs_read_reconciliation(self):
        self.native.bad_product_response=True
        with self.assertRaisesRegex(CommandError,'reference did not match'):self.run_import()
        self.assertIsNone(CatalogImport.objects.get().product.saleor_id)
        self.assertNotIn('productVariantCreate',self.native.calls)
        self.run_import()
        self.assertTrue(CatalogImport.objects.get().ready)
        self.assertEqual(self.native.calls.count('productCreate'),1)

    def test_preflight_never_adopts_a_foreign_local_listing(self):
        owner = Persona.objects.get(index=161).user
        ManagedProduct.objects.create(store=owner.store, name='Another listing', slug=self.record['slug'],
            sku='FOREIGN', price=1, product_type_id='type', created_by=owner, updated_by=owner)
        with self.assertRaises(CommandError):preflight([self.record])
        self.assertEqual(CatalogImport.objects.count(), 0)
        self.assertEqual(self.native.calls, [])


class SourceImageTests(TestCase):
    def image(self):
        data = BytesIO();Image.new('RGBA', (12, 10), (20, 30, 40, 100)).save(data, format='PNG');return data.getvalue()

    def test_decode_normalize_cache_and_no_external_redirect_fetch(self):
        content = canonical_image(self.image())
        self.assertTrue(content.startswith(b'\xff\xd8\xff'))
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=Path(directory)):
            with patch('apps.fuzcake.source_images.opener.open') as remote:
                remote.return_value.__enter__.return_value.read.return_value = self.image()
                first = cached_image('https://cookierunbraverse.com/card.png')
                self.assertEqual(cached_image('https://cookierunbraverse.com/card.png'), first)
                self.assertEqual(remote.call_count, 1)
                with self.assertRaises(CommandError):cached_image('https://cookierunbraverse.com.evil.test/card.png')
                self.assertEqual(remote.call_count, 1)
            self.assertEqual(len(list(Path(directory).rglob('*.jpg'))), 1)
        with self.assertRaises(ValueError):canonical_image(b'<svg>not an image</svg>')
