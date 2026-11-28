# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise reviewed-rule inclusion without leaking private/runtime files."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import package_source


class SourcePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source with spaces'
        self.root.mkdir()
        self.write('.gitignore', '/.local/\n.env\n.env.*\n!/.env.template\n*.sqlite3*\n*.log\nnode_modules/\n')
        self.write('backend/app.py', '# Original application source.\n')
        self.write('frontend-builtin/package-lock.json', '{}\n')
        self.write('.env.template', 'SECRET=__GENERATE__\n')
        self.write('.env', 'SECRET=private\n')
        self.write('runtime.sqlite3-wal', 'Private database sidecar.\n')
        self.write('node_modules/private.json', '{}\n')
        self.write('.local/config-migration/private.md', 'Private configuration backup.\n')
        self.write('.local/PRIVATE_NOTES.md', 'Unreviewed private note.\n')
        self.write('.local/FRONTEND.md', 'Reviewed frontend principles.\n')
        self.locals = ['.local/' + name for name in sorted(package_source.CORE_LOCAL_DOCS)] + ['.local/FRONTEND.md']
        for name in self.locals:
            self.write(name, '# Reviewed local principles.\n')
        self.policy = dict(schema_version=2, local_documents=self.locals)
        self.save_policy()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def save_policy(self):
        self.write('scripts/source_package_allowlist.json', json.dumps(self.policy))

    def test_complete_source_and_curated_ignored_files_are_included(self):
        output = Path(self.temp.name) / 'complete.zip'
        result = package_source.build(self.root, output)
        with zipfile.ZipFile(output) as archive:
            names = set(archive.namelist())
            for name in ['backend/app.py', 'frontend-builtin/package-lock.json', '.env.template'] + self.locals:
                self.assertIn('fuzzy-pancake/' + name, names)
                self.assertEqual(archive.read('fuzzy-pancake/' + name), (self.root / name).read_bytes())
            for name in ['.env', 'runtime.sqlite3-wal', 'node_modules/private.json', '.local/config-migration/private.md', '.local/PRIVATE_NOTES.md']:
                self.assertNotIn('fuzzy-pancake/' + name, names)
            self.assertEqual(result['file_count'], len(names))
            self.assertIsNone(archive.testzip())
        self.assertFalse((self.root / '.git').exists())

    def test_linked_worktree_metadata_pointer_is_excluded(self):
        self.write('.git', 'gitdir: /private/repository/.git/worktrees/source\n')
        for release in (False, True):
            with self.subTest(release=release):
                selected = package_source.collect(self.root, release=release)
                self.assertNotIn('.git', selected)
                self.assertIn('backend/app.py', selected)

    def test_source_json_is_packaged_but_uploads_are_never_included(self):
        self.write('media/fuzcake/datas/cardList_en.json','{"cardList":[]}')
        self.write('media/fuzcake/uploads/private.jpg','Private upload')
        self.write('media/uploads/private.jpg','Private upload')
        self.write('media/fuzcake/datas/private.json','Private runtime payload')
        selected=package_source.collect(self.root)
        self.assertIn('media/fuzcake/datas/cardList_en.json',selected)
        self.assertFalse(any('private' in name for name in selected))

    def test_unreviewed_local_file_is_excluded_but_public_names_are_not(self):
        self.write('documents/local-rules/EXAMPLE.md', '# Public nested guide.\n')
        selected = package_source.collect(self.root)
        self.assertIn('documents/local-rules/EXAMPLE.md', selected)
        self.assertNotIn('.local/PRIVATE_NOTES.md', selected)
        self.assertFalse(any(name.startswith('.git/') for name in selected))

    def test_missing_reviewed_file_fails_before_replacing_existing_zip(self):
        output = Path(self.temp.name) / 'complete.zip'
        output.write_bytes(b'previous artifact')
        (self.root / self.locals[0]).unlink()
        with self.assertRaises(ValueError):
            package_source.build(self.root, output)
        self.assertEqual(output.read_bytes(), b'previous artifact')

    def test_runtime_or_private_paths_cannot_be_added_to_allowlist(self):
        for name in ['.local/.env', '.local/config-migration/private.md', '.local/runtime.sqlite3', '.local/__pycache__/private.pyc']:
            self.write(name, 'Private payload.\n')
            self.policy['local_documents'] = self.locals + [name]
            self.save_policy()
            with self.assertRaises(ValueError):
                package_source.collect(self.root)

    def test_missing_core_rule_and_retired_schema_are_rejected(self):
        self.policy['local_documents'] = ['.local/FRONTEND.md']
        self.save_policy()
        with self.assertRaisesRegex(ValueError, 'explicit root-local'):
            package_source.collect(self.root)
        self.policy = dict(schema_version=1, local_documents=self.locals, agent_files=[])
        self.save_policy()
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            package_source.collect(self.root)

    def test_traversal_and_symlink_escape_are_rejected(self):
        self.policy['local_documents'].append('.local/../../outside.md')
        self.save_policy()
        with self.assertRaises(ValueError):
            package_source.collect(self.root)
        self.policy['local_documents'] = self.locals[:-1]
        self.save_policy()
        outside = Path(self.temp.name) / 'private.md'
        outside.write_text('External private content.\n')
        path = self.root / self.locals[0]
        path.unlink()
        try:
            path.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest('Symlink creation unavailable')
        with self.assertRaises(ValueError):
            package_source.collect(self.root)

    def test_output_cannot_be_inside_source(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            package_source.build(self.root, self.root / 'complete.zip')

    def test_release_excludes_work_documents_and_does_not_require_rule_files(self):
        for name in ('AGENTS.md','DOCUMENTATION_GUIDE.md','documents/PROJECT_PRINCIPLES.md','documents/updates/ITEM.md','documents/reports/ITEM.md','documents/releases/ITEM.md','documents/checklists/ITEM.md'):
            self.write(name,'WorkOnlyMarker')
        self.write('documents/CONFIGURATION.md','# Product configuration\n')
        for name in self.locals:(self.root/name).unlink()
        output=Path(self.temp.name)/'release.zip'
        package_source.build(self.root,output,release=True)
        with zipfile.ZipFile(output) as archive:
            self.assertIn('fuzzy-pancake/backend/app.py',archive.namelist())
            self.assertIn('fuzzy-pancake/documents/CONFIGURATION.md',archive.namelist())
            self.assertFalse(any('/.local/' in n or '/updates/' in n or '/reports/' in n or '/releases/' in n or '/checklists/' in n for n in archive.namelist()))
            self.assertFalse(any(b'WorkOnlyMarker' in archive.read(n) for n in archive.namelist()))

    def test_release_dependency_rejection_preserves_previous_zip(self):
        self.write('documents/CONFIGURATION.md','[Rules](../.local/INDEX.md)\n')
        output=Path(self.temp.name)/'release.zip';output.write_bytes(b'previous artifact')
        with self.assertRaisesRegex(ValueError,'excluded document'):
            package_source.build(self.root,output,release=True)
        self.assertEqual(output.read_bytes(),b'previous artifact')

    def test_testing_instructions_are_development_only_and_cannot_be_a_product_dependency(self):
        self.write('TESTING.md','# Contributor instructions\n\nContributorTestingOnlyMarker\n')
        self.write('STARTUP_RECOVERY.md','# Operational recovery\n\nKeep data and diagnose the failing service.\n')
        self.assertIn('TESTING.md',package_source.collect(self.root))
        selected=package_source.collect(self.root,release=True)
        self.assertNotIn('TESTING.md',selected)
        self.assertIn('STARTUP_RECOVERY.md',selected)
        self.write('documents/CONFIGURATION.md','[Required test history](../TESTING.md)\n')
        output=Path(self.temp.name)/'release.zip';output.write_bytes(b'previous artifact')
        with self.assertRaisesRegex(ValueError,'excluded document'):
            package_source.build(self.root,output,release=True)
        self.assertEqual(output.read_bytes(),b'previous artifact')

    def test_release_rejects_links_to_excluded_runtime_files(self):
        self.write('documents/CONFIGURATION.md','[Private config](../.env)\n')
        with self.assertRaisesRegex(ValueError,'missing from the distribution'):
            package_source.collect(self.root,release=True)
