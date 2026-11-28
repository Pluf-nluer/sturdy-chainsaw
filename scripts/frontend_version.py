# SPDX-License-Identifier: AGPL-3.0-only
"""Select exactly one numbered frontend without evaluating shell configuration."""
import argparse
import re
from pathlib import Path
from env_files import read_env, literal_value


def select_frontend(root, requested=None):
    """Return a validated root child; a broken latest version never falls back."""
    root = Path(root).resolve()
    if requested is None:
        profile = root / '.env.fuzcake'
        values = read_env(profile) if profile.exists() else {}
        requested = literal_value(values.get('FUZCAKE_FRONTEND_VERSION', ''))
    if requested and not re.fullmatch(r'v[1-9][0-9]*', requested):
        raise ValueError('Frontend version must be empty or v followed by a positive number.')
    found = {}
    for path in root.iterdir():
        match = re.fullmatch(r'frontend-builtin-v([1-9][0-9]*)', path.name)
        if match and path.is_dir():
            if path.is_symlink() or path.resolve().parent != root:
                raise ValueError('Frontend folders must be direct, non-symlink children of the repository.')
            found[int(match[1])] = path
    if not found:
        raise ValueError('No numbered frontend found. Add frontend-builtin-v1 or a later version.')
    number = int(requested[1:]) if requested else max(found)
    if number not in found:
        raise ValueError('The selected frontend is missing. Available: ' + ', '.join('v'+str(n) for n in sorted(found)))
    path = found[number]
    for name in ('package.json', 'package-lock.json', 'Dockerfile', 'index.html', 'src/main.jsx'):
        file = path / name
        if not file.is_file() or not file.resolve().is_relative_to(path):
            raise ValueError(f'{path.name} is incomplete: {name} is missing or outside its folder.')
    return path.name


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--version', default=None)
    args = parser.parse_args()
    try:
        print(select_frontend(args.root, args.version))
    except (ValueError, OSError) as error:
        parser.exit(2, str(error) + '\n')
