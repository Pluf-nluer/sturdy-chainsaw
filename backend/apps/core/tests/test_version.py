# SPDX-License-Identifier: AGPL-3.0-only
"""Packaged version must work in checkout and flattened backend containers."""
from pathlib import Path
import tempfile
from unittest.mock import patch
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from config import version


class SoftwareVersionTests(SimpleTestCase):
    def test_source_and_container_layout_read_the_packaged_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            for relative in ('backend/config/version.py','app/config/version.py'):
                module=root/relative;module.parent.mkdir(parents=True,exist_ok=True);module.touch()
                owner=root if relative.startswith('backend/') else root/'app'
                (owner/'VERSION').write_text('1.0.0\n')
                with patch.object(version,'__file__',str(module)):
                    self.assertEqual(version.software_version(),'1.0.0')
                (owner/'VERSION').unlink()
            with patch.object(version,'__file__',str(module)),self.assertRaises(ImproperlyConfigured):
                version.software_version()

    def test_invalid_deployment_override_is_rejected(self):
        for value in ('1', '1.0', 'v1.0.0', '01.0.0', '1.0.0\n', '', None):
            with self.assertRaises(ImproperlyConfigured):version.validate_version(value)
        self.assertEqual(version.validate_version('1.0.0'),'1.0.0')
