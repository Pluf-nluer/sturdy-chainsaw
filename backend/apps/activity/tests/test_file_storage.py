# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise real file locking and multi-process dedupe, without business DB access."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class FileStorageTests(unittest.TestCase):
    def test_real_file_concurrent_retry_busy_backup_and_namespace_guard(self):
        root = Path(__file__).resolve().parents[4]
        backend = root / 'backend'
        python = sys.executable
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'activity.sqlite3'
            env = dict(os.environ, CXTRA_ENV_FILE=str(root / '.env.template'), DJANGO_SECRET_KEY='activity-file-test',
                       DJANGO_TEST_SQLITE='1', ACTIVITY_SQLITE_PATH=str(path), ACTIVITY_SQLITE_BUSY_TIMEOUT_MS='100',
                       ACTIVITY_ACCOUNT_NAMESPACE='00000000-0000-4000-8000-000000000001',
                       POLICY_ACTIVITY_COLLECTION_ENABLED='true', POLICY_ACTIVITY_SEARCH_HISTORY_ENABLED='true')

            def command(*args):
                return subprocess.run([python, 'manage.py', *args], cwd=backend, env=env, capture_output=True, text=True, timeout=30)

            initialized = command('activity_storage', 'init')
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            self.assertEqual(command('activity_storage', 'init').returncode, 0)
            source = '''import os,json
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
import django;django.setup()
from types import SimpleNamespace
from apps.activity.collector import record,consent_scope,subject
from apps.activity.models import ActivityPreference
from apps.core.errors import DomainError
request=SimpleNamespace(user=SimpleNamespace(is_authenticated=True,is_active=True,pk=42,role='CUSTOMER',date_joined=__import__('datetime').datetime(2026,1,1,tzinfo=__import__('datetime').timezone.utc)))
try:
 result=record(request,dict(eventId='11111111-1111-4111-8111-111111111111',type='SEARCH_HISTORY',searchText='Cards'))
 print(json.dumps(result))
except DomainError as error:
 print(json.dumps({'error':error.code.value}))
'''
            # Provision consent directly for the isolated storage test, not a public API bypass.
            setup = source[:source.index('try:')] + "ActivityPreference.objects.create(subject_id=subject(request.user),consent=True,scope=consent_scope())\n"
            result = subprocess.run([python, '-c', setup], cwd=backend, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            with sqlite3.connect(path) as locked:
                locked.execute('BEGIN IMMEDIATE')
                busy = subprocess.run([python, '-c', source], cwd=backend, env=env, capture_output=True, text=True, timeout=30)
                self.assertEqual(json.loads(busy.stdout)['error'], 'ACTIVITY_STORAGE_BUSY', busy.stderr)
                locked.rollback()
            env['ACTIVITY_SQLITE_BUSY_TIMEOUT_MS'] = '2000'
            jobs = [subprocess.Popen([python, '-c', source], cwd=backend, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
            values = []
            for job in jobs:
                out, err = job.communicate(timeout=30)
                self.assertEqual(job.returncode, 0, err)
                values.append(json.loads(out))
            self.assertEqual(sorted(v['created'] for v in values), [False, True])
            with sqlite3.connect(path) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM activity_activityevent').fetchone()[0], 1)
                self.assertEqual(connection.execute('SELECT count FROM activity_activityquota').fetchone()[0], 1)
                tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertFalse(any(name.startswith('accounts_') for name in tables))
                self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0], 'delete')
            backup = Path(directory) / 'backup.sqlite3'
            self.assertEqual(command('activity_storage', 'backup', '--output', str(backup)).returncode, 0)
            with sqlite3.connect(backup) as copied:
                self.assertEqual(copied.execute('SELECT COUNT(*) FROM activity_activityevent').fetchone()[0], 1)
            self.assertNotEqual(command('activity_storage', 'backup', '--output', str(backup)).returncode, 0)
            env['ACTIVITY_ACCOUNT_NAMESPACE'] = '22222222-2222-4222-8222-222222222222'
            self.assertNotEqual(command('activity_storage', 'init').returncode, 0)
