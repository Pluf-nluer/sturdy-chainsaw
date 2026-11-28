# SPDX-License-Identifier: AGPL-3.0-only
"""Project-owned three-number versions; dependency and data formats are independent."""
import json
import re

PATTERN = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
# The integer documentation history ended at v44 when the new epoch began.
LEGACY_LAST_DOCUMENTATION_VERSION = 44


def parse_version(value):
    match = PATTERN.fullmatch(value)
    if not match:
        raise ValueError('Expected a three-number version such as 1.0.0')
    return tuple(map(int, match.groups()))


def next_version(previous, current):
    major, minor, patch = parse_version(previous)
    return parse_version(current) in ((major+1, 0, 0), (major, minor+1, 0), (major, minor, patch+1))


def project_errors(root, updates):
    """Validate owned release metadata when present; fixtures may omit packages."""
    errors = []
    has_history = updates is not None
    updates = updates or set()
    versions = sorted((v for v in updates if PATTERN.fullmatch(v)), key=parse_version)
    if versions and any(v.isdecimal() and int(v) > LEGACY_LAST_DOCUMENTATION_VERSION for v in updates):
        errors.append('documents/updates: integer history is frozen at v44; new versions require three numbers')
    if versions and versions[0] != '1.0.0':
        errors.append('documents/updates: three-number history must start at v1.0.0')
    for previous, current in zip(versions, versions[1:]):
        if not next_version(previous, current):
            errors.append(f'documents/updates: invalid version step v{previous} to v{current}')
    path = root / 'VERSION'
    if not path.exists():
        return errors
    value = path.read_text(encoding='utf-8').strip()
    try:
        parse_version(value)
    except ValueError:
        return errors + ['VERSION: expected a three-number version']
    if has_history and (not versions or value != versions[-1]):
        errors.append('VERSION must match the latest three-number source update')
    frontends = sorted(path.name for path in root.iterdir() if path.is_dir() and re.fullmatch(
        r'frontend-(?:builtin|fuzcake)(?:-v[0-9]+(?:\.[0-9]+){0,2})?', path.name))
    for frontend in frontends:
        package, lock = root / frontend / 'package.json', root / frontend / 'package-lock.json'
        try:
            if package.is_file() and json.loads(package.read_text())['version'] != value:
                errors.append(f'{frontend}/package.json: version must match VERSION')
            if lock.is_file():
                data = json.loads(lock.read_text())
                if data.get('version') != value or data.get('packages', {}).get('', {}).get('version') != value:
                    errors.append(f'{frontend}/package-lock.json: root versions must match VERSION')
        except (ValueError, KeyError, TypeError, AttributeError):
            errors.append(f'{frontend}: invalid package version metadata')
    return errors
