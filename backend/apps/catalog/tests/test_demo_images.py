# SPDX-License-Identifier: AGPL-3.0-only
"""Official image downloads: bounded retries, safe errors and cross-run cache."""
from io import BytesIO
from pathlib import Path
import socket
import ssl
import tempfile
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from PIL import Image
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from apps.catalog.demo import SaleorSeeder, build_dataset
from apps.catalog.demo_images import NoImageRedirect, retry_after


class DemoImageTests(SimpleTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.enterContext(self.settings(DEMO_IMAGE_CACHE_DIR=self.directory.name, DEMO_IMAGE_MODE="NETWORK_ONLY"))
        self.url = build_dataset()[0]['image_url']
        output = BytesIO()
        Image.new('RGB', (2, 2)).save(output, format='JPEG')
        self.jpeg = output.getvalue()
        self.response = MagicMock()
        self.response.__enter__.return_value.geturl.return_value = self.url
        self.response.__enter__.return_value.read.return_value = self.jpeg
        self.sleep = self.enterContext(patch('apps.catalog.demo_images.time.sleep'))

    def test_timeout_recovers_and_new_importer_uses_disk_cache(self):
        with patch('apps.catalog.demo_images.urlopen', side_effect=[URLError(socket.timeout()), self.response]) as network:
            self.assertEqual(SaleorSeeder().image(self.url), self.jpeg)
            self.assertEqual(SaleorSeeder().image(self.url), self.jpeg)
        self.assertEqual(network.call_count, 2)
        self.sleep.assert_called_once_with(2)
        self.assertEqual(network.call_args.kwargs['timeout'], 30)
        self.assertIsNone(network.call_args.args[0].get_header('Authorization'))

    def test_short_retry_after_is_observed(self):
        error = HTTPError(self.url, 429, 'limited', {'Retry-After': '7'}, None)
        with patch('apps.catalog.demo_images.urlopen', side_effect=[error, self.response]):
            SaleorSeeder().image(self.url)
        self.sleep.assert_called_once_with(7)

    def test_long_retry_after_stops_without_early_retry(self):
        error = HTTPError(self.url, 429, 'private-proxy-password', {'Retry-After': '1000'}, None)
        with patch('apps.catalog.demo_images.urlopen', side_effect=error) as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_HTTP_429') as failure:
                SaleorSeeder().image(self.url)
        self.assertIn('1001s', str(failure.exception))
        self.assertNotIn('private-proxy-password', str(failure.exception))
        self.assertEqual(network.call_count, 1)
        self.sleep.assert_not_called()

    def test_permanent_http_failure_is_specific_and_not_retried(self):
        for status in (403, 404, 302):
            with self.subTest(status=status), patch('apps.catalog.demo_images.urlopen', side_effect=HTTPError(self.url, status, 'secret', {}, None)) as network:
                with self.assertRaisesMessage(CommandError, f'IMAGE_HTTP_{status}'):
                    SaleorSeeder().image(self.url)
                self.assertEqual(network.call_count, 1)
        self.sleep.assert_not_called()

    def test_dns_retries_are_bounded_and_do_not_echo_proxy_credentials(self):
        with patch('apps.catalog.demo_images.urlopen', side_effect=URLError(socket.gaierror('private-proxy-secret'))) as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_DNS') as failure:
                SaleorSeeder().image(self.url)
        self.assertNotIn('private-proxy-secret', str(failure.exception))
        self.assertEqual(network.call_count, 3)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [2, 4])

    def test_tls_failure_does_not_disable_verification_or_retry(self):
        with patch('apps.catalog.demo_images.urlopen', side_effect=URLError(ssl.SSLCertVerificationError('secret'))) as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_TLS_CERTIFICATE'):
                SaleorSeeder().image(self.url)
        self.assertEqual(network.call_count, 1)
        self.sleep.assert_not_called()

    def test_invalid_and_oversized_images_never_enter_cache(self):
        for content, code in ((b'html', 'IMAGE_INVALID_JPEG'), (b'\xff\xd8\xfftruncated', 'IMAGE_INVALID_JPEG'), (b'x' * 1025, 'IMAGE_TOO_LARGE')):
            self.response.__enter__.return_value.read.return_value = content
            with self.subTest(code=code), self.settings(DEMO_IMAGE_MAX_BYTES=1024), patch('apps.catalog.demo_images.urlopen', return_value=self.response) as network:
                with self.assertRaisesMessage(CommandError, code):
                    SaleorSeeder().image(self.url)
                self.assertEqual(network.call_count, 1)
                self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_corrupt_cache_is_replaced_by_valid_download(self):
        with patch('apps.catalog.demo_images.urlopen', return_value=self.response) as network:
            SaleorSeeder().image(self.url)
            next(Path(self.directory.name).glob('*.jpg')).write_bytes(b'bad cache')
            self.assertEqual(SaleorSeeder().image(self.url), self.jpeg)
        self.assertEqual(network.call_count, 2)

    def test_cache_permission_error_is_clear_without_network(self):
        destination = Path(self.directory.name) / 'file'
        destination.write_text('not a directory')
        with self.settings(DEMO_IMAGE_CACHE_DIR=str(destination)), patch('apps.catalog.demo_images.urlopen') as network:
            with self.assertRaisesMessage(CommandError, 'IMAGE_CACHE_IO'):
                SaleorSeeder().image(self.url)
        network.assert_not_called()

    def test_redirects_and_unreviewed_urls_are_rejected_before_request(self):
        self.assertIsNone(NoImageRedirect().redirect_request(None, None, None, None, None))
        with patch('apps.catalog.demo_images.urlopen') as network:
            with self.assertRaises(CommandError):
                SaleorSeeder().image('https://example.test/unreviewed.jpg')
        network.assert_not_called()

    def test_retry_after_http_date_and_malformed_value(self):
        self.assertEqual(retry_after('Thu, 01 Jan 1970 00:00:00 GMT'), 0)
        self.assertIsNone(retry_after('not a date'))
