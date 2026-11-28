# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise selection failures without starting Docker or changing runtime data."""
import tempfile
import unittest
from pathlib import Path
from frontend_version import select_frontend


class FrontendVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def version(self, number):
        path = self.root / f'frontend-builtin-v{number}'
        for name in ('package.json', 'package-lock.json', 'Dockerfile', 'index.html', 'src/main.jsx'):
            file = path / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('{}')
        return path

    def test_numeric_latest_and_pinned_profile(self):
        for n in (1, 2, 10): self.version(n)
        self.assertEqual(select_frontend(self.root), 'frontend-builtin-v10')
        (self.root/'.env.fuzcake').write_text('FUZCAKE_FRONTEND_VERSION="v2"\n')
        self.assertEqual(select_frontend(self.root), 'frontend-builtin-v2')

    def test_broken_latest_does_not_fall_back(self):
        self.version(1)
        self.version(2).joinpath('Dockerfile').unlink()
        with self.assertRaisesRegex(ValueError, 'incomplete'): select_frontend(self.root)

    def test_old_frontend_is_never_selected(self):
        (self.root/'frontend-builtin').mkdir()
        with self.assertRaisesRegex(ValueError, 'No numbered'): select_frontend(self.root)

    def test_invalid_pins_and_missing_version(self):
        self.version(1)
        for value in ('../v1', 'v01', '1', 'v0', 'v2'):
            with self.subTest(value=value), self.assertRaises(ValueError): select_frontend(self.root, value)

    def test_symlink_does_not_escape(self):
        actual = self.version(1)
        (self.root/'frontend-builtin-v2').symlink_to(actual, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'non-symlink'): select_frontend(self.root)
