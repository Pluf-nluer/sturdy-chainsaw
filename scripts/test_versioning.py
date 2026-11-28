# SPDX-License-Identifier: AGPL-3.0-only
"""Three-number epochs, owned metadata and deployment layout regressions."""
import json
from pathlib import Path
import tempfile
import unittest

from versioning import next_version, parse_version, project_errors


class VersioningTests(unittest.TestCase):
    def test_new_function_minor_update_and_bugfix_reset_lower_numbers(self):
        for current in ('3.0.0', '2.5.0', '2.4.8'):
            self.assertTrue(next_version('2.4.7', current))
        for current in ('2.4.7', '2.4.9', '3.4.7', '2.6.0', '1.0.0'):
            self.assertFalse(next_version('2.4.7', current))
        for value in ('1', '1.0', '01.0.0', '1.00.0', '1.0.01', 'v1.0.0', '1.0.0-rc1', '1.0.0\n'):
            with self.assertRaises(ValueError):parse_version(value)

    def test_epoch_start_history_steps_and_owned_package_root_versions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'VERSION').write_text('1.0.0\n')
            history={'1', '2', '1.0.0'}
            self.assertEqual(project_errors(root, history), [])
            self.assertEqual(project_errors(root, None), [])
            self.assertTrue(project_errors(root, set()))
            self.assertTrue(any('frozen at v44' in error for error in project_errors(root, history|{'45'})))
            self.assertTrue(project_errors(root, {'1.0.1'}))
            self.assertTrue(project_errors(root, history|{'1.0.2'}))
            folder=root/'frontend-fuzcake-v1';folder.mkdir()
            package=folder/'package.json';lock=folder/'package-lock.json'
            package.write_text(json.dumps({'version':'1.0.0'}))
            lock.write_text(json.dumps({'version':'1.0.0','packages':{'':{'version':'1.0.0'},'node_modules/provider':{'version':'9.2.1'}}}))
            self.assertEqual(project_errors(root,history), [])
            lock.write_text(lock.read_text().replace('"version": "1.0.0"','"version": "0.1.0"',1))
            self.assertTrue(project_errors(root,history))
            package.write_text('{broken')
            self.assertTrue(any('invalid package' in error for error in project_errors(root,history)))
            future=root/'frontend-fuzcake-v1.0.0';future.mkdir()
            (future/'package.json').write_text('{"version":"0.1.0"}')
            self.assertTrue(any('frontend-fuzcake-v1.0.0/package.json' in error for error in project_errors(root,history)))
            (root/'VERSION').write_text('v1.0.0')
            self.assertTrue(project_errors(root,history))


if __name__ == '__main__':unittest.main()
