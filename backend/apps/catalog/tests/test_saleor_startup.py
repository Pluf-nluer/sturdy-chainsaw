# SPDX-License-Identifier: AGPL-3.0-only
"""Validate Compose's bootstrap URL against the pinned upstream settings function."""
import os
from pathlib import Path
import re
import runpy
from unittest import TestCase
from unittest.mock import patch
from django.core.exceptions import ValidationError


class SaleorStartupTests(TestCase):
    """An empty optional host URL must never become an empty upstream PUBLIC_URL."""

    def setUp(self):
        root = Path(__file__).resolve().parents[4]
        self.compose = (root / 'backend/compose.yaml').read_text()
        self.validator = runpy.run_path(str(Path(__file__).parent / 'fixtures/saleor_url_setting.py'))['get_url_from_env']
        self.expression = re.search(r'^    PUBLIC_URL: (.+)$', self.compose, re.M)[1]

    def expanded_url(self, value):
        """Expand the single Compose default expression; not a Compose integration test."""
        match = re.fullmatch(r'\$\{SALEOR_PUBLIC_URL:-(.+)\}', self.expression)
        self.assertIsNotNone(match)
        return value or match[1]

    def test_original_blank_value_fails_before_database_operations(self):
        with patch.dict(os.environ, {'PUBLIC_URL': ''}, clear=True):
            with self.assertRaises(ValidationError):
                self.validator('PUBLIC_URL', schemes=['http', 'https'])

    def test_fresh_bootstrap_and_existing_blank_env_are_valid(self):
        for value in (None, ''):
            url = self.expanded_url(value)
            with patch.dict(os.environ, {'PUBLIC_URL': url}, clear=True):
                self.assertEqual(self.validator('PUBLIC_URL', schemes=['http', 'https']), url)

    def test_dashboard_origin_is_preserved(self):
        url = 'http://127.0.0.1:49177'
        self.assertEqual(self.expanded_url(url), url)
        with patch.dict(os.environ, {'PUBLIC_URL': url}, clear=True):
            self.assertEqual(self.validator('PUBLIC_URL', schemes=['http', 'https']), url)


class ActiveDemoStartupTests(TestCase):
    """Provisioning inherits the working runtime instead of inventing separate JWT/settings requirements."""

    def setUp(self):
        root = Path(__file__).resolve().parents[4]
        sample = (root / 'backend/compose.builtin.yaml').read_text()
        setup = sample.split('  builtin-saleor-setup:', 1)[1].split('  builtin-sync-env:', 1)[0]
        self.setup = setup
        self.environment = dict(re.findall(r'^      ([A-Z_]+): (.+)$', setup, re.M))
        base = (root / 'backend/compose.yaml').read_text().split('  environment: &saleor-env', 1)[1].split('  volumes:', 1)[0]
        self.runtime_environment = dict(re.findall(r'^    ([A-Z_]+): (.+)$', base, re.M))
        self.validator = runpy.run_path(str(Path(__file__).parent / 'fixtures/saleor_url_setting.py'))['get_url_from_env']

    def test_job_inherits_runtime_without_overriding_startup_settings(self):
        self.assertRegex(self.setup, r"(?m)^    extends:\n      file: compose.yaml\n      service: saleor$")
        root = Path(__file__).resolve().parents[4]
        referenced = root / 'backend/compose.yaml'
        self.assertTrue(referenced.is_file())
        self.assertRegex(referenced.read_text(), r'(?m)^  saleor:$')
        # These must follow the referenced service, including any configured JWT keys.
        startup_keys = {
            'DEBUG', 'RSA_PRIVATE_KEY', 'JWT_MANAGER_PATH', 'SECRET_KEY',
            'DATABASE_URL', 'CACHE_URL', 'CELERY_BROKER_URL', 'ALLOWED_HOSTS',
            'ALLOWED_CLIENT_HOSTS', 'PUBLIC_URL', 'MEDIA_URL', 'DEFAULT_CHANNEL_SLUG',
        }
        self.assertFalse(startup_keys.intersection(self.environment))
        self.assertNotRegex(self.setup, r'(?m)^    image:')
        self.assertEqual(self.environment['PLAYGROUND_ENABLED'].strip("\"'"), 'False')
        self.assertEqual(self.environment['ENABLE_DEBUG_TOOLBAR'].strip("\"'"), 'False')

    def test_job_replaces_http_process_and_healthcheck_with_management_command(self):
        self.assertIn('command: [python, manage.py, shell, -c,', self.setup)
        self.assertIn("exec(open('/ops/provision_builtin_saleor.py').read())", self.setup)
        self.assertIn('../scripts:/ops:ro', self.setup)
        self.assertIn('healthcheck:\n      test: [NONE]', self.setup)
        self.assertIn("restart: 'no'", self.setup)
        root = Path(__file__).resolve().parents[4]
        for script in ('devctl.sh', 'devctl.ps1'):
            source = (root / 'scripts' / script).read_text()
            self.assertIn('run --rm --no-deps builtin-saleor-setup', source)
            self.assertNotIn('--service-ports', source)

    def test_provisioning_public_url_never_becomes_blank_and_preserves_configured_origin(self):
        expression = self.runtime_environment['PUBLIC_URL']
        match = re.fullmatch(r'\$\{SALEOR_PUBLIC_URL:-(.+)\}', expression)
        self.assertIsNotNone(match)
        for configured in (None, '', 'https://saleor.example.test'):
            expected = configured or match[1]
            with patch.dict(os.environ, {'PUBLIC_URL': expected}, clear=True):
                self.assertEqual(self.validator('PUBLIC_URL', schemes=['http','https']), expected)
