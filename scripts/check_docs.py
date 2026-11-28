"""Validate Markdown navigation, stable filenames and repository-relative links."""
# SPDX-License-Identifier: AGPL-3.0-only
from pathlib import Path
from datetime import datetime
import re
import sys
from urllib.parse import unquote, urlsplit
from documentation_scope import is_project_rules_path, is_internal_documentation_path, release_documentation_errors
from versioning import PATTERN as SOFTWARE_VERSION, parse_version, project_errors

ROOT = Path(__file__).resolve().parents[1]
SKIP = {'.venv', '__pycache__', 'staticfiles', '.git', '.local', 'node_modules', 'dist'}
HISTORY_GROUPS = {'updates', 'reports', 'releases'}
HISTORY_NAME = re.compile(r'v((?:0|[1-9]\d*)(?:\.\d+){0,2}) (\d{2}-\d{2}-\d{4}) ([a-z0-9]+(?:-[a-z0-9]+)*)\.md')


def check_history(path, text, root):
    """Check history metadata and structure, without certifying runtime stability."""
    rel = path.relative_to(root)
    group = rel.parts[1]
    if path.name == 'INDEX.md':
        return []
    errors = []
    match = HISTORY_NAME.fullmatch(path.name)
    checklist = group == 'updates' and len(rel.parts) == 4 and rel.parts[2] == 'checklists'
    if (len(rel.parts) != 3 and not checklist) or not match:
        return [f'{rel}: expected v<version> dd-mm-yyyy <english-slug>.md']
    version, date, _ = match.groups()
    try:
        datetime.strptime(date, '%d-%m-%Y')
    except ValueError:
        errors.append(f'{rel}: invalid calendar date')
    display = date.replace('-', '/')
    if not re.search(rf'^# v{re.escape(version)} {re.escape(display)} \S.+$', text, re.M):
        errors.append(f'{rel}: H1 must match filename version/date')
    if f'Date: {display}' not in text.splitlines():
        errors.append(f'{rel}: Date metadata must match filename')
    if group == 'releases':
        if not SOFTWARE_VERSION.fullmatch(version):
            errors.append(f'{rel}: release requires a software major.minor.patch version')
        if f'Software version: {version}' not in text.splitlines() or 'Release status: STABLE' not in text.splitlines():
            errors.append(f'{rel}: release requires matching software version and STABLE declaration')
        required = ['Phạm vi phát hành', 'Thay đổi và tương thích', 'Nâng cấp và khôi phục', 'Kiểm chứng và giới hạn', 'Xác nhận ổn định']
    else:
        if not (version.isdecimal() and int(version) >= 1 or SOFTWARE_VERSION.fullmatch(version) and parse_version(version) >= (1, 0, 0)):
            errors.append(f'{rel}: update/report requires a legacy positive integer or three-number version starting at 1.0.0')
        if f'Documentation version: {version}' not in text.splitlines():
            errors.append(f'{rel}: Documentation version metadata must match filename')
        if checklist:
            required = ['Cách sử dụng checklist', 'Danh sách công việc', 'Phụ lục: lịch sử hoàn thành']
            if 'Checklist for: ' not in text:
                errors.append(f'{rel}: checklist must identify its source update')
            source_name = re.search(r'^Checklist for: (.+)$', text, re.M)
            source_path = path.parent.parent / source_name[1] if source_name else None
            if not source_path or not source_path.is_file() or not source_path.name.startswith(f'v{version} '):
                errors.append(f'{rel}: checklist source must exist and match its version')
        elif group == 'updates':
            required = ['Nội dung cập nhật', 'Lý do và nguyên nhân', 'Hướng cập nhật và lý do lựa chọn', 'Kiểm chứng và giới hạn']
        else:
            required = ['Phạm vi và tác động', 'Tổng hợp và đánh giá', 'Kiểm chứng và giới hạn', 'Kết luận và khuyến nghị']
            if (version.isdecimal() and int(version) % 30) or (not version.isdecimal() and 'Report timing: EXCEPTIONAL' in text.splitlines()):
                if 'Report timing: EXCEPTIONAL' not in text.splitlines():
                    errors.append(f'{rel}: off-cycle report requires EXCEPTIONAL timing and rationale')
                required.append('Lý do ngoài chu kỳ')
    for section in required:
        match = re.search(rf'^## {re.escape(section)}\s*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
        if not match or not match[1].strip():
            errors.append(f'{rel}: missing or empty section {section}')
    if group in {'reports', 'releases'}:
        sources = []
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', text):
            parsed = urlsplit(target.strip().strip('<>'))
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            source = (path.parent / unquote(parsed.path)).resolve()
            if source.is_relative_to(root) and source.exists():
                parts = source.relative_to(root).parts
                if len(parts) == 3 and parts[0] == 'documents' and parts[1] in {'updates', 'reports'} and HISTORY_NAME.fullmatch(source.name):
                    sources.append(source)
        if not sources:
            errors.append(f'{rel}: must link to a versioned source update/report')
        if group == 'reports' and SOFTWARE_VERSION.fullmatch(version) and not any(
                source.parent.name == 'updates' and source.name.startswith(f'v{version} ') for source in sources):
            errors.append(f'{rel}: report must link to its closing update v{version}')
    return errors

def check():
    errors = []
    count = 0
    for path in sorted(ROOT.rglob('*.md')):
        if set(path.relative_to(ROOT).parts) & SKIP or is_project_rules_path(path, ROOT):
            continue
        count += 1
        text = path.read_text(encoding='utf-8')
        rel = path.relative_to(ROOT)
        lines = text.strip().splitlines()
        for position, line in [('first', lines[0] if lines else ''), ('last', lines[-1] if lines else '')]:
            match = re.search(r'\]\(([^)]+NAVIGATION\.md|NAVIGATION\.md)\)', line)
            if not match or (path.parent / match[1]).resolve() != ROOT / 'NAVIGATION.md':
                errors.append(f'{rel}: {position} line must link to root NAVIGATION.md')
        in_archive = len(rel.parts) >= 3 and rel.parts[0] == 'documents' and rel.parts[1] in HISTORY_GROUPS
        if in_archive:
            errors.extend(check_history(path, text, ROOT))
        if not in_archive and not re.fullmatch(r'[A-Z0-9]+(?:_[A-Z0-9]+)*\.md', path.name):
            errors.append(f'{rel}: stable filename must use UPPER_SNAKE_CASE English naming')
        if not is_internal_documentation_path(path, ROOT):
            errors.extend(release_documentation_errors(ROOT, [path]))
        # Inline links outside fenced code; anchors are allowed, URL fragments are not filesystem names.
        outside = re.sub(r'```.*?```', '', text, flags=re.S)
        for link in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', outside):
            target = link.strip().split(' "', 1)[0].strip('<>')
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            resolved = (path.parent / unquote(parsed.path)).resolve()
            if not resolved.is_relative_to(ROOT) or not resolved.exists():
                errors.append(f'{rel}: broken/out-of-project link {target}')
    versions = {}
    for group in HISTORY_GROUPS:
        directory = ROOT / 'documents' / group
        if not directory.exists():
            continue
        index = directory / 'INDEX.md'
        if not index.exists():
            errors.append(f'documents/{group}: missing INDEX.md')
            index_text = ''
        else:
            index_text = index.read_text(encoding='utf-8')
        seen = set()
        for path in sorted(directory.glob('*.md')):
            match = HISTORY_NAME.fullmatch(path.name)
            if not match:
                continue
            version = match[1]
            if version in seen:
                errors.append(f'documents/{group}: duplicate version {version}')
            seen.add(version)
            if f'](<{path.name}>)' not in index_text:
                errors.append(f'documents/{group}/INDEX.md: missing member {path.name}')
        versions[group] = seen
    update_versions = {int(v) for v in versions.get('updates', set()) if v.isdecimal()}
    if update_versions and sorted(update_versions) != list(range(1, len(update_versions) + 1)):
        errors.append('documents/updates: versions must form a continuous sequence starting at v1')
    for version in versions.get('reports', set()):
        if version not in versions.get('updates', set()):
            errors.append(f'documents/reports: closing update v{version} does not exist')
        if SOFTWARE_VERSION.fullmatch(version):
            sequence = sorted((v for v in versions.get('updates', set()) if SOFTWARE_VERSION.fullmatch(v)), key=parse_version)
            if version in sequence and (sequence.index(version)+1) % 30:
                for path in (ROOT / 'documents/reports').glob(f'v{version} *.md'):
                    text = path.read_text(encoding='utf-8')
                    if 'Report timing: EXCEPTIONAL' not in text.splitlines():
                        errors.append(f'{path.name}: off-cycle report requires EXCEPTIONAL timing and rationale')
    errors.extend(project_errors(ROOT, versions.get('updates')))
    return count, errors

if __name__ == '__main__':
    count, errors = check()
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        raise SystemExit(1)
    print(f'PASS: {count} Markdown files; navigation, filenames and local links')
