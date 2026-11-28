# SPDX-License-Identifier: AGPL-3.0-only
"""Verify source snapshot integrity and cold-cache seeding without external HTTP."""
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from apps.catalog.demo import SaleorSeeder, build_dataset
from apps.catalog.demo_images import BUNDLE_ROOT, bundled_image


class DemoBundleTests(SimpleTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        self.enterContext(self.settings(DEMO_IMAGE_MODE='PACKAGED_FIRST', DEMO_IMAGE_CACHE_DIR=str(self.cache)))

    def test_all_reviewed_sources_work_with_empty_cache_and_no_network(self):
        records = {row['image_url']: row for row in build_dataset()}
        manifest = json.loads((BUNDLE_ROOT / 'manifest.json').read_text())
        self.assertEqual(len(manifest['assets']), 5)
        self.assertEqual({row['image_url'] for row in manifest['assets']}, set(records))
        with patch('apps.catalog.demo_images.urlopen', side_effect=AssertionError('External network is disabled')) as network:
            importer = SaleorSeeder()
            for entry in manifest['assets']:
                url = entry['image_url']
                content = importer.image(url)
                self.assertEqual(hashlib.sha256(content).hexdigest(), entry['sha256'])
                for key in ('image_source', 'image_author', 'image_license', 'image_license_url'):
                    self.assertEqual(entry[key], records[url][key])
            # A second process reuses the persisted cache even without its bundle.
            with patch('apps.catalog.demo_images.bundled_image', side_effect=AssertionError('Cache must be used')):
                for url in records:
                    SaleorSeeder().image(url)
        network.assert_not_called()
        self.assertEqual(len(list(self.cache.glob('*.jpg'))), 5)

    def test_missing_snapshot_fails_without_network_fallback(self):
        with patch('apps.catalog.demo_images.BUNDLE_ROOT', self.cache / 'missing'), patch('apps.catalog.demo_images.urlopen') as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_BUNDLE_INVALID'):
                SaleorSeeder().image(build_dataset()[0]['image_url'])
        network.assert_not_called()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_valid_jpeg_with_wrong_digest_is_rejected(self):
        manifest = json.loads((BUNDLE_ROOT / 'manifest.json').read_text())
        manifest['assets'][0]['sha256'] = '0' * 64
        original_read = Path.read_text

        def read(path, *args, **kwargs):
            if path == BUNDLE_ROOT / 'manifest.json':
                return json.dumps(manifest)
            return original_read(path, *args, **kwargs)

        with patch.object(Path, 'read_text', read), patch('apps.catalog.demo_images.urlopen') as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_BUNDLE_INVALID'):
                SaleorSeeder().image(manifest['assets'][0]['image_url'])
        network.assert_not_called()

    def test_bundle_respects_configured_size_limit(self):
        with self.settings(DEMO_IMAGE_MAX_BYTES=100):
            with self.assertRaisesMessage(CommandError, 'IMAGE_BUNDLE_INVALID'):
                bundled_image(build_dataset()[0]['image_url'])
