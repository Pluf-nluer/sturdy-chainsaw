# SPDX-License-Identifier: AGPL-3.0-only
"""Run native PowerShell regression checks when a supported shell is installed."""
from pathlib import Path
import shutil
import subprocess
import unittest


class PowerShellFrontendTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('pwsh') or shutil.which('powershell'), 'PowerShell required')
    def test_optional_frontend_url_probe_does_not_abort_startup(self):
        shell = shutil.which('pwsh') or shutil.which('powershell')
        script = Path(__file__).with_name('test_frontend_urls.ps1')
        result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                                 '-File', str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS:', result.stdout)

    @unittest.skipUnless(shutil.which('pwsh') or shutil.which('powershell'), 'PowerShell required')
    def test_native_lifecycle_and_destroy_contracts(self):
        shell = shutil.which('pwsh') or shutil.which('powershell')
        script = Path(__file__).with_name('test_lifecycle.ps1')
        result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                                 '-File', str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS:', result.stdout)
