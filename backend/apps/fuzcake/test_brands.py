# SPDX-License-Identifier: AGPL-3.0-only
"""Public brand projection, malformed-source and profile-isolation regressions."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .brands import BrandCatalogError, catalog_path, load_catalog


@override_settings(FUZCAKE_ENABLED=True)
class BrandCatalogTests(SimpleTestCase):
    """Database access is prohibited so public branding cannot collect activity."""

    def setUp(self):
        self.source = json.loads(catalog_path().read_text(encoding='utf-8'))
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'brands.json'

    def write_source(self):
        self.path.write_text(json.dumps(self.source), encoding='utf-8')
        return self.path

    def test_all_eleven_descriptions_have_distinct_purpose_and_specialty(self):
        brands = load_catalog()['brands']
        self.assertEqual(len(brands), 11)
        self.assertEqual(len({row['description'] for row in brands}), 11)
        self.assertEqual(len({row['specialty'] for row in brands}), 11)
        for row in brands:
            self.assertNotEqual(row['description'], row['designBrief'])
            self.assertNotEqual(row['description'], row['tagline'])
            self.assertNotEqual(row['specialty'], row['tagline'])

    def test_guest_list_and_detail_read_the_same_public_identity(self):
        response = self.client.get('/api/fuzcake/brands/')
        self.assertEqual(response.status_code, 200)
        rows = response.json()['brands']
        for row in rows:
            detail = self.client.get('/api/fuzcake/brands/' + row['id'] + '/')
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()['brand'], row)
        self.assertEqual(response['Cache-Control'], 'no-store')

    def test_unknown_source_fields_never_become_public(self):
        self.source['personas'] = [{'email': 'not-for-public-output'}]
        self.source['brands'][0]['payment_token'] = 'private-value'
        self.source['brands'][0]['icon']['source'] = 'https://private.invalid/secret'
        with patch('apps.fuzcake.brands.catalog_path', return_value=self.write_source()):
            response = self.client.get('/api/fuzcake/brands/?user=200&path=/private/data')
        body = response.content.decode()
        for value in ('payment_token', 'private-value', 'not-for-public-output', 'private.invalid'):
            self.assertNotIn(value, body)
        self.assertEqual(response.status_code, 200)

    @override_settings(FUZCAKE_ENABLED=False)
    def test_disabled_profile_does_not_even_read_the_catalog(self):
        with patch('apps.fuzcake.brands.load_catalog', side_effect=AssertionError('Unexpected source read')):
            for url in ('/api/fuzcake/brands/', '/api/fuzcake/brands/limy/'):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_unknown_brand_and_unsupported_method_do_not_create_records(self):
        response = self.client.get('/api/fuzcake/brands/unknown-brand/')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {'message': 'This brand could not be found.'})
        self.assertEqual(self.client.post('/api/fuzcake/brands/', data={}).status_code, 405)

    def test_missing_corrupt_or_non_object_source_is_not_a_false_empty_success(self):
        with patch('apps.fuzcake.brands.catalog_path', return_value=self.path):
            for data in (None, '{broken', '[]', '{"schema_version": true}'):
                if data is not None:
                    self.path.write_text(data)
                response = self.client.get('/api/fuzcake/brands/')
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {'message': 'Brand information is temporarily unavailable. Please try again later.'})
                self.assertNotIn(str(self.path), response.content.decode())
                self.assertEqual(response['Cache-Control'], 'no-store')

    def test_invalid_or_duplicate_identities_descriptions_and_palettes_fail_closed(self):
        for field, value in [('id', self.source['brands'][0]['id']),
                             ('description', self.source['brands'][0]['description']),
                             ('specialty', self.source['brands'][0]['specialty']),
                             ('description', '  '), ('fictional', False), ('palette', {'primary': 'bad', 'surface': '#FFFFFF'})]:
            original = self.source['brands'][1][field]
            self.source['brands'][1][field] = value
            with self.assertRaises(BrandCatalogError):
                load_catalog(self.write_source())
            self.source['brands'][1][field] = original

    def test_checkout_and_packaged_image_paths_select_their_own_catalog(self):
        base = Path(self.directory.name) / 'backend'
        base.mkdir()
        source = base.parent / 'fuzcake-data/catalog/brands.json'
        source.parent.mkdir(parents=True)
        source.write_text(json.dumps(self.source), encoding='utf-8')
        with override_settings(BASE_DIR=base):
            self.assertEqual(self.client.get('/api/fuzcake/brands/').status_code, 200)
            packaged = base / 'fuzcake-data/catalog/brands.json'
            packaged.parent.mkdir(parents=True)
            # An incomplete image must fail, rather than silently serving checkout data.
            self.assertEqual(self.client.get('/api/fuzcake/brands/').status_code, 503)
            self.source['brands'][0]['description'] = 'A distinct packaged identity for this isolated image-layout test.'
            packaged.write_text(json.dumps(self.source), encoding='utf-8')
            response = self.client.get('/api/fuzcake/brands/')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['brands'][0]['description'], self.source['brands'][0]['description'])
