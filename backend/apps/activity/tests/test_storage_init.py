# SPDX-License-Identifier: AGPL-3.0-only
"""Activity bootstrap must work before the business database exists."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from django.test import SimpleTestCase


class ActivityBootstrapTests(SimpleTestCase):
    def test_fresh_init_and_retry_without_business_database(self):
        with tempfile.TemporaryDirectory() as directory:
            code = '''
import django, sqlite3
from django.conf import settings
from django.core.management import call_command
from pathlib import Path
import os

path = Path(os.environ['ISOLATED_ACTIVITY_TEST_PATH'])
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.dummy'},
                      'activity': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(path)}}
django.setup()
call_command('activity_storage', 'init', verbosity=0)
call_command('activity_storage', 'init', verbosity=0)
with sqlite3.connect(path) as connection:
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert 'activity_activitynamespace' in tables, tables
    assert not any(name.startswith(('accounts_', 'notifications_', 'auctions_')) for name in tables), tables
    migrations = {row[0] for row in connection.execute('SELECT DISTINCT app FROM django_migrations')}
    assert migrations == {'activity'}, migrations
'''
            result = subprocess.run([sys.executable, '-c', code],
                cwd=Path(__file__).resolve().parents[3], env={**os.environ,
                    'ISOLATED_ACTIVITY_TEST_PATH': str(Path(directory) / 'activity.sqlite3')},
                capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_permission_error_reports_code_without_exception_payload(self):
        import errno
        from types import SimpleNamespace
        from unittest.mock import patch
        from django.core.management import CommandError
        from apps.core.management.commands.activity_storage import Command
        with tempfile.TemporaryDirectory() as directory:
            alias = SimpleNamespace(settings_dict={'NAME': str(Path(directory) / 'activity.sqlite3')})
            with patch('apps.core.management.commands.activity_storage.connections', {'activity': alias}), patch(
                'apps.core.management.commands.activity_storage.call_command',
                side_effect=PermissionError(errno.EACCES, 'private exception payload')):
                with self.assertRaises(CommandError) as error:
                    Command().handle(action='init')
            self.assertIn('EACCES', str(error.exception))
            self.assertNotIn('private exception payload', str(error.exception))
