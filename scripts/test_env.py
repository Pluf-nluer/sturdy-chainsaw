"""Environment initialization must preserve user values and independent secrets."""
from pathlib import Path
import tempfile
import unittest
from init_env import initialize_env


class EnvironmentTests(unittest.TestCase):
    """Protect configuration migrations against secret rotation or lost settings."""

    def test_extend_without_overwriting_or_rotating(self):
        """Missing keys are added once; existing values survive subsequent runs."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env.template').write_text('# Example: FIRST=value\nFIRST=template\nSECOND=__GENERATE__\nTHIRD=__GENERATE__\n')
            (root / '.env').write_text('FIRST=custom\nEXTRA=keep\n')
            self.assertEqual(initialize_env(root), 2)
            content = (root / '.env').read_text()
            self.assertIn('FIRST=custom',content)
            self.assertIn('EXTRA=keep',content)
            values = dict(line.split('=',1) for line in content.splitlines() if '=' in line and not line.startswith('#'))
            self.assertNotEqual(values['SECOND'], values['THIRD'])
            self.assertNotIn('__GENERATE__',content)
            self.assertEqual(initialize_env(root), 0)
            self.assertEqual((root / '.env').read_text(), content)

    def test_builtin_template_is_separate_and_secret_is_not_rotated(self):
        """Write local credentials separately while preserving later custom values."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env.builtin.template').write_text('BUILTIN_ADMIN_PASSWORD=__GENERATE__\n')
            self.assertEqual(initialize_env(root, '.env.builtin.template', '.env.builtin'), 1)
            content = (root / '.env.builtin').read_text()
            self.assertNotIn('__GENERATE__', content)
            self.assertFalse((root / '.env').exists())
            self.assertEqual(initialize_env(root, '.env.builtin.template', '.env.builtin'), 0)
            self.assertEqual((root / '.env.builtin').read_text(), content)

class FuzcakeMigrationTests(unittest.TestCase):
    def test_legacy_credentials_are_preserved_until_initialization_succeeds(self):
        from init_env import migrate_fuzcake_profile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'.env.builtin').write_text('PASSWORD=original-value\n')
            migrate_fuzcake_profile(root)
            self.assertEqual((root/'.env.fuzcake').read_text(), 'PASSWORD=original-value\n')
            self.assertTrue((root/'.env.builtin').exists())
            self.assertFalse((root/'.local/config-migration').exists())
            migrate_fuzcake_profile(root)
            self.assertEqual((root/'.env.fuzcake').read_text(), 'PASSWORD=original-value\n')

    def test_conflicting_files_are_not_overwritten(self):
        from init_env import migrate_fuzcake_profile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'.env.builtin').write_text('PASSWORD=old\n')
            (root/'.env.fuzcake').write_text('PASSWORD=new\n')
            with self.assertRaises(ValueError): migrate_fuzcake_profile(root)
            self.assertEqual((root/'.env.builtin').read_text(), 'PASSWORD=old\n')
            self.assertEqual((root/'.env.fuzcake').read_text(), 'PASSWORD=new\n')

    def test_failed_initialization_keeps_the_original_profile(self):
        from init_env import initialize
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'.env.builtin').write_text('PASSWORD=original-value\n')
            with self.assertRaises(FileNotFoundError):initialize(root)
            self.assertEqual((root/'.env.builtin').read_text(),'PASSWORD=original-value\n')
