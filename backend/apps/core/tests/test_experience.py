# SPDX-License-Identifier: AGPL-3.0-only
"""Public configuration cannot disclose setup bindings or accept malformed limits."""
from django.test import SimpleTestCase
from django.core.exceptions import ImproperlyConfigured
from config.experience import load_experience


class ExperienceTests(SimpleTestCase):
    def test_defaults_and_operator_overrides(self):
        values = load_experience({})
        self.assertEqual(values['DEFAULT_LOW_STOCK_THRESHOLD'], 10)
        self.assertEqual(values['PRODUCT_REVIEW_WINDOW_DAYS'], 14)
        self.assertEqual(values['MESSAGE_MEDIA_RETENTION_DAYS'], 14)
        self.assertEqual(load_experience({'MEDIA_MAX_FILE_SIZE_MB': '80'})['MEDIA_MAX_FILE_SIZE_MB'], 80)

    def test_invalid_configuration_rejected(self):
        for value in ('0', '-1', 'many', '50000'):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                load_experience({'PRODUCT_REVIEW_WINDOW_DAYS': value})

    def test_public_settings_allowlist_and_read_only_method(self):
        result = self.client.get('/api/platform/')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {'name', 'fuzcakeEnabled', 'reviewWindowDays', 'mediaMaxFileSizeMb', 'messageMediaRetentionDays'})
        self.assertEqual(self.client.post('/api/platform/').status_code, 405)

    def test_auction_duration_defaults_and_bounds(self):
        self.assertEqual(load_experience({})['MARKETPLACE_AUCTION_MAX_DAYS'], 30)
        self.assertEqual(load_experience({'MARKETPLACE_AUCTION_MAX_DAYS': '730'})['MARKETPLACE_AUCTION_MAX_DAYS'], 730)
        for value in ('0', '3651', 'many'):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                load_experience({'MARKETPLACE_AUCTION_MAX_DAYS': value})
