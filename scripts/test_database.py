# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise database preflight without exposing credentials or requiring Docker."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DatabasePreflightTests(unittest.TestCase):
    """Check TCP probe behavior with a controlled psql executable."""

    def run_probe(self, rejected=''):
        """Return script result and logged psql arguments for optional failed DB."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stub = root / 'psql'
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$PROBE_LOG"\ncase "$*" in *"-d $REJECTED "*) [ -z "$REJECTED" ] || exit 1;; esac\n')
            stub.chmod(0o755)
            log = root / 'calls'
            env = dict(os.environ, PATH=str(root)+os.pathsep+os.environ['PATH'],
                       PROBE_LOG=str(log), REJECTED=rejected, PGPASSWORD='private-test-password')
            result = subprocess.run(['sh', str(ROOT/'scripts/check-db.sh')], env=env, capture_output=True, text=True)
            return result, log.read_text()

    def test_checks_both_databases_without_password_arguments(self):
        """Require both databases and never put secrets in argv or output."""
        result, calls = self.run_probe()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('-d cxtra', calls)
        self.assertIn('-d saleor', calls)
        self.assertNotIn('private-test-password', calls+result.stdout+result.stderr)

    def test_rejection_stops_and_explains_password_persistence(self):
        """Fail before migration and explain nondestructive recovery first."""
        result, calls = self.run_probe('cxtra')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DB_CONNECTION_REJECTED', result.stderr)
        self.assertIn('original password', result.stderr)
        self.assertNotIn('-d saleor', calls)
