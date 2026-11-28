"""Regression tests for history naming, classification and generated documentation."""
# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
import tempfile
import shutil
import unittest
from unittest.mock import patch
import zipfile
import check_docs
import build_documentation

NAV = '[Navigation](../../NAVIGATION.md)'
SECTIONS = {
    'updates': ['Nội dung cập nhật', 'Lý do và nguyên nhân', 'Hướng cập nhật và lý do lựa chọn', 'Kiểm chứng và giới hạn'],
    'reports': ['Phạm vi và tác động', 'Tổng hợp và đánh giá', 'Kiểm chứng và giới hạn', 'Kết luận và khuyến nghị'],
    'releases': ['Phạm vi phát hành', 'Thay đổi và tương thích', 'Nâng cấp và khôi phục', 'Kiểm chứng và giới hạn', 'Xác nhận ổn định'],
}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve() / 'source'
        self.root.mkdir()
        (self.root / 'NAVIGATION.md').write_text('[Navigation](NAVIGATION.md)\n\n# Navigation\n\n[Navigation](NAVIGATION.md)\n')
        for group in SECTIONS:
            directory = self.root / 'documents' / group
            directory.mkdir(parents=True)
            (directory / 'INDEX.md').write_text(f'{NAV}\n\n# Index\n\n{NAV}\n')
        self.source = self.write('updates', '1')

    def write(self, group, version, date='07-11-2026', slug='record', exceptional=False, stable=True):
        name = f'v{version} {date} {slug}.md'
        path = self.root / 'documents' / group / name
        display = date.replace('-', '/')
        metadata = f'Software version: {version}\nRelease status: {"STABLE" if stable else "DRAFT"}' if group == 'releases' else f'Documentation version: {version}'
        if exceptional:
            metadata += '\nReport timing: EXCEPTIONAL'
        content = f'{NAV}\n\n# v{version} {display} Record\n\n{metadata}\nDate: {display}\n'
        for section in SECTIONS[group] + (['Lý do ngoài chu kỳ'] if exceptional else []):
            content += f'\n## {section}\n\nRecorded scope and evidence, with limitations.\n'
        if group != 'updates':
            content += f'\n[Source](<../updates/{self.source.name}>)\n'
        path.write_text(content + '\n' + NAV + '\n')
        index = path.parent / 'INDEX.md'
        index.write_text(index.read_text().replace('\n# Index\n', f'\n# Index\n\n[Record](<{name}>)\n'))
        return path

    def errors(self):
        with patch.object(check_docs, 'ROOT', self.root):
            return check_docs.check()[1]

    def test_valid_update_and_three_indexes(self):
        self.assertEqual(self.errors(), [])

    def test_distributed_source_can_validate_version_without_excluded_history(self):
        (self.root/'VERSION').write_text('1.0.0\n')
        for group in SECTIONS:shutil.rmtree(self.root/'documents'/group)
        self.assertEqual(self.errors(), [])

    def write_checklist(self):
        directory = self.root / 'documents/updates/checklists'
        directory.mkdir(exist_ok=True)
        name = 'v1 07-11-2026 completion-checklist.md'
        path = directory / name
        nav = '[Navigation](../../../NAVIGATION.md)'
        path.write_text(f'{nav}\n\n# v1 07/11/2026 Completion checklist\n\nDocumentation version: 1\nDate: 07/11/2026\nChecklist for: {self.source.name}\n\n'
                        '## Cách sử dụng checklist\n\nCheck the complete task.\n\n'
                        '## Danh sách công việc\n\n- [ ] An observable complete outcome.\n\n'
                        f'## Phụ lục: lịch sử hoàn thành\n\n[Source](<../{self.source.name}>)\n\n{nav}\n')
        return path

    def test_versioned_checklist_is_history_and_stays_out_of_stable_chapters(self):
        path = self.write_checklist()
        self.assertEqual(self.errors(), [])
        destination = Path(self.directory.name) / 'docs'
        archive = Path(self.directory.name) / 'docs.zip'
        with patch.object(build_documentation, 'ROOT', self.root):
            build_documentation.build(destination, archive)
        self.assertNotIn('An observable complete outcome.', (self.root / 'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn('fuzzy-pancake/' + path.relative_to(self.root).as_posix(), zipped.namelist())

    def test_checklist_requires_existing_matching_source_and_completion_history(self):
        path = self.write_checklist()
        path.write_text(path.read_text().replace(self.source.name, 'v2 07-11-2026 missing.md').replace('## Phụ lục: lịch sử hoàn thành', '## Other'))
        errors = self.errors()
        self.assertTrue(any('checklist source must exist' in error for error in errors))
        self.assertTrue(any('missing or empty section Phụ lục:' in error for error in errors))

    def test_arbitrary_nested_history_is_not_a_checklist(self):
        path = self.root / 'documents/updates/other' / self.source.name
        path.parent.mkdir()
        path.write_text(self.source.read_text())
        self.assertTrue(any('expected v<version>' in error for error in self.errors()))

    def test_old_date_only_name_rejected(self):
        path = self.root / 'documents/updates/2026-11-07-record.md'
        path.write_text(self.source.read_text())
        self.assertTrue(any('expected v<version>' in e for e in self.errors()))

    def test_invalid_calendar_date_rejected(self):
        self.write('updates', '2', date='31-02-2026')
        self.assertTrue(any('invalid calendar' in e for e in self.errors()))

    def test_mismatched_metadata_and_title_rejected(self):
        self.source.write_text(self.source.read_text().replace('Documentation version: 1', 'Documentation version: 9').replace('# v1 ', '# v2 '))
        errors = self.errors()
        self.assertTrue(any('H1 must match' in e for e in errors))
        self.assertTrue(any('metadata must match' in e for e in errors))

    def test_missing_reason_section_rejected(self):
        self.source.write_text(self.source.read_text().replace('## Lý do và nguyên nhân', '## Other'))
        self.assertTrue(any('missing or empty section Lý do' in e for e in self.errors()))

    def test_duplicate_version_rejected(self):
        self.write('updates', '1', slug='duplicate')
        self.assertTrue(any('duplicate version' in e for e in self.errors()))

    def test_version_gap_rejected(self):
        self.write('updates', '3')
        self.assertTrue(any('continuous sequence' in e for e in self.errors()))

    def test_three_number_epoch_preserves_legacy_and_checks_new_steps(self):
        old=self.source.read_bytes()
        self.write('updates','1.0.0')
        self.write('updates','1.1.0')
        self.write('updates','2.0.0')
        self.assertEqual(self.errors(),[])
        self.assertEqual(self.source.read_bytes(),old)
        self.write('updates','2.0.2')
        self.assertTrue(any('invalid version step' in error for error in self.errors()))

    def test_three_number_history_must_start_at_one_and_reject_two_positions(self):
        self.write('updates','1.0.1')
        self.assertTrue(any('start at v1.0.0' in error for error in self.errors()))
        self.write('updates','1.2')
        self.assertTrue(any('three-number version' in error for error in self.errors()))

    def test_semantic_report_uses_count_of_updates_and_real_closing_version(self):
        self.write('updates','1.0.0')
        report=self.write('reports','1.0.0')
        self.assertTrue(any('off-cycle report' in error for error in self.errors()))
        report.unlink()
        report=self.write('reports','1.0.0',exceptional=True)
        report.write_text(report.read_text().replace(f'[Source](<../updates/{self.source.name}>)','[Source](<../updates/v1.0.0 07-11-2026 record.md>)'))
        self.assertEqual(self.errors(),[])
        self.write('reports','1.1.0',exceptional=True)
        self.assertTrue(any('closing update v1.1.0' in error for error in self.errors()))

    def test_semantic_regular_report_counts_thirty_updates_not_major_number(self):
        for patch_version in range(30):
            self.write('updates',f'1.0.{patch_version}')
        report=self.write('reports','1.0.29')
        report.write_text(report.read_text().replace(f'[Source](<../updates/{self.source.name}>)','[Source](<../updates/v1.0.29 07-11-2026 record.md>)'))
        self.assertEqual(self.errors(),[])

    def test_unindexed_update_rejected(self):
        index = self.source.parent / 'INDEX.md'
        index.write_text(f'{NAV}\n\n# Index\n\n{NAV}\n')
        self.assertTrue(any('missing member' in e for e in self.errors()))

    def test_off_cycle_report_requires_reason(self):
        self.write('reports', '1')
        self.assertTrue(any('EXCEPTIONAL' in e for e in self.errors()))

    def test_explicit_major_off_cycle_report_accepted(self):
        self.write('reports', '1', exceptional=True)
        self.assertEqual(self.errors(), [])

    def test_report_closing_update_must_exist(self):
        self.write('reports', '30')
        self.assertTrue(any('closing update v30' in e for e in self.errors()))

    def test_report_requires_source_link(self):
        report = self.write('reports', '1', exceptional=True)
        report.write_text(report.read_text().replace(f'[Source](<../updates/{self.source.name}>)', ''))
        self.assertTrue(any('must link to a versioned source' in e for e in self.errors()))

    def test_release_draft_not_allowed(self):
        self.write('releases', '1.0.0', stable=False)
        self.assertTrue(any('STABLE declaration' in e for e in self.errors()))

    def test_zero_major_stable_release_supported(self):
        self.write('releases', '0.1.0')
        self.assertEqual(self.errors(), [])

    def test_generator_keeps_history_separate_and_copies_space_names(self):
        release = self.write('releases', '1.0.0')
        release.write_text(release.read_text().replace('## Xác nhận ổn định', 'HistoryOnlyMarker\n\n## Xác nhận ổn định'))
        destination = Path(self.directory.name) / 'docs'
        archive = Path(self.directory.name) / 'docs.zip'
        with patch.object(build_documentation, 'ROOT', self.root):
            build_documentation.build(destination, archive)
        self.assertNotIn('HistoryOnlyMarker', (self.root / 'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        self.assertNotIn(release.name, (self.root / 'DOCUMENTATION_INDEX.md').read_text())
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn('fuzzy-pancake/' + release.relative_to(self.root).as_posix(), zipped.namelist())
            self.assertEqual(zipped.read('fuzzy-pancake/' + self.source.relative_to(self.root).as_posix()), self.source.read_bytes())

    def test_root_project_rule_tree_is_excluded_but_public_errors_still_fail(self):
        rules = self.root / '.local'
        rules.mkdir()
        (rules / 'PRINCIPLES.md').write_text('---\nname: sample\n---\nRuleOnlyMarker\n[Private](missing.md)\n')
        self.assertEqual(self.errors(), [])
        public = self.root / 'documents/BROKEN.md'
        public.write_text(f'{NAV}\n\n# Broken\n\n[Missing](missing.md)\n\n{NAV}\n')
        self.assertTrue(any('broken/out-of-project link' in error for error in self.errors()))

    def test_nested_or_similarly_named_folders_do_not_receive_exemption(self):
        for folder in ('documents/local-rules', 'local-rules-extra'):
            path = self.root / folder / 'lowercase.md'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('# Invalid public document\n')
        errors = self.errors()
        self.assertTrue(any('documents/local-rules/lowercase.md' in error for error in errors))
        self.assertTrue(any('local-rules-extra/lowercase.md' in error for error in errors))

    def test_generator_excludes_rule_content_and_linked_resources(self):
        rules = self.root / '.local'
        rules.mkdir()
        (rules / 'PRINCIPLES.md').write_text('RuleOnlyMarker\n')
        (rules / 'data.json').write_text('{"private": "RuleOnlyMarker"}\n')
        nav = self.root / 'NAVIGATION.md'
        nav.write_text(nav.read_text().replace('# Navigation', '# Navigation\n\n[Rules](.local/PRINCIPLES.md)\n[Data](.local/data.json)\n[Folder](.local/)'))
        destination = Path(self.directory.name) / 'docs'
        archive = Path(self.directory.name) / 'docs.zip'
        with patch.object(build_documentation, 'ROOT', self.root):
            build_documentation.build(destination, archive)
        self.assertNotIn('RuleOnlyMarker', (self.root / 'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        self.assertNotIn('.local/PRINCIPLES.md', (self.root / 'DOCUMENTATION_INDEX.md').read_text())
        self.assertFalse((destination / 'fuzzy-pancake/.local').exists())
        with zipfile.ZipFile(archive) as zipped:
            self.assertFalse(any(name.startswith('fuzzy-pancake/.local/') for name in zipped.namelist()))

    def test_generator_keeps_public_same_named_nested_folder(self):
        path = self.root / 'documents/local-rules/PUBLIC.md'
        path.parent.mkdir()
        path.write_text('[Navigation](../../NAVIGATION.md)\n\n# Public\n\nPublicNestedMarker\n\n[Navigation](../../NAVIGATION.md)\n')
        destination = Path(self.directory.name) / 'docs'
        archive = Path(self.directory.name) / 'docs.zip'
        with patch.object(build_documentation, 'ROOT', self.root):
            build_documentation.build(destination, archive)
        self.assertIn('PublicNestedMarker', (self.root / 'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn('fuzzy-pancake/documents/local-rules/PUBLIC.md', zipped.namelist())

    def test_rule_file_alias_does_not_reenter_public_docs(self):
        rules = self.root / '.local'
        rules.mkdir()
        (rules / 'PRINCIPLES.md').write_text('AliasRuleOnlyMarker\n')
        alias = self.root / 'documents/RULE_ALIAS.md'
        try:
            alias.symlink_to(rules / 'PRINCIPLES.md')
        except (OSError, NotImplementedError):
            self.skipTest('Symlink creation unavailable')
        self.assertEqual(self.errors(), [])
        destination = Path(self.directory.name) / 'docs'
        archive = Path(self.directory.name) / 'docs.zip'
        with patch.object(build_documentation, 'ROOT', self.root):
            build_documentation.build(destination, archive)
        self.assertNotIn('AliasRuleOnlyMarker', (self.root / 'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        with zipfile.ZipFile(archive) as zipped:
            self.assertNotIn('fuzzy-pancake/documents/RULE_ALIAS.md', zipped.namelist())

    def test_release_has_no_work_documents_or_aliases_but_keeps_product_assets(self):
        self.write_checklist()
        self.write('reports','1',exceptional=True)
        self.write('releases','1.0.0')
        (self.root/'AGENTS.md').write_text('AgentOnlyMarker')
        (self.root/'DOCUMENTATION_GUIDE.md').write_text('WorkGuideMarker')
        (self.root/'documents/PROJECT_PRINCIPLES.md').write_text('RuleGuideMarker')
        asset=self.root/'documents/references/ICON.txt';asset.parent.mkdir();asset.write_text('PublicAsset')
        nav=self.root/'NAVIGATION.md';nav.write_text(nav.read_text().replace('# Navigation','# Navigation\n\n[Asset](documents/references/ICON.txt)'))
        destination=Path(self.directory.name)/'release';archive=Path(self.directory.name)/'release.zip'
        with patch.object(build_documentation,'ROOT',self.root):build_documentation.build(destination,archive,release=True)
        with zipfile.ZipFile(archive) as zipped:
            names=zipped.namelist()
            self.assertIn('fuzzy-pancake/documents/references/ICON.txt',names)
            self.assertFalse(any('/updates/' in n or '/reports/' in n or '/releases/' in n or n.endswith(('AGENTS.md','DOCUMENTATION_GUIDE.md','PROJECT_PRINCIPLES.md')) for n in names))
            self.assertNotIn(b'AgentOnlyMarker',zipped.read('fuzzy-pancake/FUZZY_PANCAKE_DOCUMENTATION.md'))

    def test_release_rejects_dependency_before_replacing_previous_archive(self):
        nav=self.root/'NAVIGATION.md';nav.write_text(nav.read_text().replace('# Navigation',f'# Navigation\n\n[Needed](<documents/updates/{self.source.name}>)'))
        destination=Path(self.directory.name)/'release';archive=Path(self.directory.name)/'release.zip';archive.write_bytes(b'previous artifact')
        with patch.object(build_documentation,'ROOT',self.root),self.assertRaisesRegex(ValueError,'excluded document'):
            build_documentation.build(destination,archive,release=True)
        self.assertEqual(archive.read_bytes(),b'previous artifact')

    def test_release_refuses_stale_output_tree(self):
        destination=Path(self.directory.name)/'release';destination.mkdir();(destination/'PRIVATE.md').write_text('Do not remove')
        with patch.object(build_documentation,'ROOT',self.root),self.assertRaisesRegex(ValueError,'new or empty'):
            build_documentation.build(destination,Path(self.directory.name)/'release.zip',release=True)
        self.assertEqual((destination/'PRIVATE.md').read_text(),'Do not remove')

    def test_release_alias_cannot_reintroduce_history(self):
        alias=self.root/'documents/ALIAS.md'
        try:alias.symlink_to(self.source)
        except (OSError,NotImplementedError):self.skipTest('Symlink creation unavailable')
        destination=Path(self.directory.name)/'release';archive=Path(self.directory.name)/'release.zip'
        with patch.object(build_documentation,'ROOT',self.root):build_documentation.build(destination,archive,release=True)
        with zipfile.ZipFile(archive) as zipped:self.assertNotIn('fuzzy-pancake/documents/ALIAS.md',zipped.namelist())
        nav=self.root/'NAVIGATION.md';nav.write_text(nav.read_text().replace('# Navigation','# Navigation\n\n[Alias](documents/ALIAS.md)'))
        with patch.object(build_documentation,'ROOT',self.root),self.assertRaisesRegex(ValueError,'excluded document'):
            build_documentation.build(Path(self.directory.name)/'other',Path(self.directory.name)/'other.zip',release=True)

    def test_product_guide_cannot_depend_on_work_documents(self):
        public=self.root/'documents/CONFIGURATION.md'
        public.write_text(f'{NAV}\n\n# Configuration\n\n[Required](<updates/{self.source.name}>)\n\n{NAV}\n')
        self.assertTrue(any('excluded document dependency' in error for error in self.errors()))

    def test_contributor_testing_guide_and_alias_stay_out_of_product_distribution(self):
        guide=self.root/'TESTING.md'
        guide.write_text('[Navigation](NAVIGATION.md)\n\n# Contributor tests\n\nContributorTestingOnlyMarker\n\n[Navigation](NAVIGATION.md)\n')
        alias=self.root/'documents/TEST_REFERENCE.md'
        try:alias.symlink_to(guide)
        except (OSError,NotImplementedError):self.skipTest('Symlink creation unavailable')
        destination=Path(self.directory.name)/'development';archive=Path(self.directory.name)/'development.zip'
        with patch.object(build_documentation,'ROOT',self.root):build_documentation.build(destination,archive)
        with zipfile.ZipFile(archive) as zipped:self.assertIn('fuzzy-pancake/TESTING.md',zipped.namelist())
        self.assertNotIn('ContributorTestingOnlyMarker',(self.root/'FUZZY_PANCAKE_DOCUMENTATION.md').read_text())
        self.assertNotIn('TESTING.md',(self.root/'DOCUMENTATION_INDEX.md').read_text())
        destination=Path(self.directory.name)/'product';archive=Path(self.directory.name)/'product.zip'
        with patch.object(build_documentation,'ROOT',self.root):build_documentation.build(destination,archive,release=True)
        with zipfile.ZipFile(archive) as zipped:
            self.assertNotIn('fuzzy-pancake/TESTING.md',zipped.namelist())
            self.assertNotIn('fuzzy-pancake/documents/TEST_REFERENCE.md',zipped.namelist())
        nav=self.root/'NAVIGATION.md';nav.write_text(nav.read_text().replace('# Navigation','# Navigation\n\n[Tests](TESTING.md)'))
        with patch.object(build_documentation,'ROOT',self.root),self.assertRaisesRegex(ValueError,'excluded document'):
            build_documentation.build(Path(self.directory.name)/'invalid',Path(self.directory.name)/'invalid.zip',release=True)


if __name__ == '__main__':
    unittest.main()
