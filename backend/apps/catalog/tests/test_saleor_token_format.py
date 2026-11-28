# SPDX-License-Identifier: AGPL-3.0-only
"""Reproduce native token-length rejection using the pinned upstream gate."""
from pathlib import Path
import runpy
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from apps.catalog.demo import SaleorSeeder


class SaleorTokenFormatTests(SimpleTestCase):
    def test_native_gate_ignores_the_old_64_character_token(self):
        function = runpy.run_path(str(Path(__file__).parent / 'fixtures/saleor_app_token_gate.py'))['promise_app']
        promise = MagicMock()
        promise.resolve.return_value = 'anonymous'
        loader = MagicMock()
        loader.return_value.load.return_value = 'authenticated-app'
        with patch.dict(function.__globals__, {'get_token_from_request': lambda context: context.token,
                                              'Promise': promise, 'AppByTokenLoader': loader}):
            self.assertEqual(function(SimpleNamespace(token='a' * 64)), 'anonymous')
            loader.assert_not_called()
            self.assertEqual(function(SimpleNamespace(token='b' * 30)), 'authenticated-app')
            loader.return_value.load.assert_called_once_with('b' * 30)

    def test_check_reports_format_before_http_without_exposing_token(self):
        with self.settings(SALEOR_APP_TOKEN='a' * 64), patch('apps.catalog.demo.urlopen') as network:
            with self.assertRaisesMessage(CommandError, 'SALEOR_TOKEN_FORMAT') as failure:
                SaleorSeeder().check()
        self.assertNotIn('a' * 64, str(failure.exception))
        self.assertIn('Restore a matching valid 30-character native app credential', str(failure.exception))
        network.assert_not_called()
