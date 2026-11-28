# SPDX-License-Identifier: AGPL-3.0-only
"""Build and verify a complete source ZIP with individually reviewed project rules."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import zipfile
from documentation_scope import is_internal_documentation_path, release_documentation_errors

ROOT = Path(__file__).resolve().parents[1]
STATIC_MEDIA_SOURCES = {'media/fuzcake/datas/cardList_en.json'}
CORE_LOCAL_DOCS = {'INDEX.md', 'DEVELOPMENT_PRINCIPLES.md', 'LESSONS_LEARNED.md', 'REVIEW_CHECKLIST.md'}
SKIP_DIRS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.vite', '.vitest'}
RUNTIME_ROOTS = {'backups', 'backend/media', 'backend/staticfiles', 'backend/.activity', 'frontend-builtin/dist', 'frontend-builtin/coverage'}


def source_file(root, relative):
    """Reject traversal, symlinks, and private payloads even in an allowlist."""
    if not isinstance(relative, str) or not relative or '\\' in relative or ':' in relative:
        raise ValueError('Invalid portable source path')
    parts = PurePosixPath(relative)
    if parts.is_absolute() or '..' in parts.parts:
        raise ValueError('Source path must remain relative to the source root')
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise ValueError(f'Source path escapes root: {relative}')
    for parent in (path, *path.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError(f'Symlinks cannot enter a source delivery: {relative}')
    if not path.is_file():
        raise ValueError(f'Required source file missing: {relative}')
    if any(part in SKIP_DIRS or part in {'config-migration', 'backups'} for part in parts.parts) or ('media' in parts.parts and relative not in STATIC_MEDIA_SOURCES):
        raise ValueError(f'Private or runtime path cannot enter a source delivery: {relative}')
    if any(part.startswith('.env') and not part.endswith('.template') for part in parts.parts):
        raise ValueError(f'Runtime environment cannot enter a source delivery: {relative}')
    if path.suffix.lower() in {'.pyc', '.pyo', '.log', '.sqlite', '.sqlite3'} or any(str(path).endswith(suffix) for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError(f'Runtime data cannot enter a source delivery: {relative}')
    return path


def collect(root, release=False):
    """Use Git ignore semantics plus explicit reviewed exceptions, not git archive."""
    root = root.resolve()
    policy = json.loads((root / 'scripts/source_package_allowlist.json').read_text(encoding='utf-8'))
    if policy.get('schema_version') != 2 or 'agent_files' in policy:
        raise ValueError('Unsupported source package allowlist schema')
    local = policy.get('local_documents', [])
    if (not isinstance(local, list) or len(set(local)) != len(local) or
            not {'.local/' + name for name in CORE_LOCAL_DOCS}.issubset(local) or
            any(not isinstance(name, str) or not re.fullmatch(r'\.local/[A-Z][A-Z0-9_]*\.md', name) for name in local)):
        raise ValueError('Reviewed local Markdown documents require an explicit root-local allowlist')
    exceptions = local
    if release:
        exceptions=[]
    else:
        for name in exceptions:
            source_file(root, name)
    candidates = []
    for directory, folders, files in os.walk(root, followlinks=False):
        current = Path(directory)
        kept = []
        for name in folders:
            path = current / name
            relative = path.relative_to(root).as_posix()
            if release and is_internal_documentation_path(path,root):
                continue
            if name in SKIP_DIRS or relative in RUNTIME_ROOTS or relative == '.local':
                continue
            if (relative=='media' or relative.startswith('media/')) and not any(item.startswith(relative+'/') for item in STATIC_MEDIA_SOURCES):
                continue
            if path.is_symlink():
                raise ValueError(f'Symlink directory cannot enter a source delivery: {relative}')
            kept.append(name)
        folders[:] = kept
        for name in files:
            if name == '.git':  # A linked worktree stores its Git metadata pointer in a file.
                continue
            relative = (current / name).relative_to(root)
            if 'media' not in relative.parts or relative.as_posix() in STATIC_MEDIA_SOURCES:
                candidates.append(relative.as_posix())
    # A disposable Git repository avoids changing the delivered source checkout.
    with tempfile.TemporaryDirectory(prefix='fuzzy-pancake-source-ignore-') as temporary:
        repository = Path(temporary)
        subprocess.run(['git', 'init', '-q', str(repository)], check=True, capture_output=True)
        for name in candidates:
            if PurePosixPath(name).name == '.gitignore':
                target = repository / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_file(root, name), target)
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        result = subprocess.run(['git', '-c', 'core.excludesFile=' + os.devnull, '-C', str(repository), 'check-ignore', '--no-index', '-z', '--stdin'],
                                input=''.join(name + '\0' for name in candidates).encode('utf-8'), capture_output=True, env=env)
        if result.returncode not in (0, 1):
            raise RuntimeError('Git ignore validation failed')
        ignored = set(result.stdout.decode('utf-8').strip('\0').split('\0')) if result.stdout else set()
    selected = sorted((set(candidates) - ignored) | set(exceptions))
    if release:
        selected=[name for name in selected if not is_internal_documentation_path(root/name,root)]
        errors=release_documentation_errors(root,[root/name for name in selected if name.endswith('.md')],set(selected))
        if errors:raise ValueError('\n'.join(errors))
    return {name: source_file(root, name) for name in selected}


def build(root, output, release=False):
    """Verify the exact member set and every byte before publishing the archive."""
    root, output = root.resolve(), output.resolve()
    if output.is_relative_to(root):
        raise ValueError('Write the source ZIP outside the source root')
    selected = collect(root,release=release)
    expected = {f'fuzzy-pancake/{name}': path.read_bytes() for name, path in selected.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.fuzzy-pancake-source-', suffix='.zip', dir=output.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in expected.items():
                archive.writestr(name, data)
        with zipfile.ZipFile(temporary) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or set(names) != set(expected) or archive.testzip() is not None:
                raise RuntimeError('Source ZIP member or CRC verification failed')
            if any(archive.read(name) != data for name, data in expected.items()):
                raise RuntimeError('Source ZIP content verification failed')
        os.replace(temporary, output)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return dict(file_count=len(expected), sha256=hashlib.sha256(output.read_bytes()).hexdigest(), bytes=output.stat().st_size)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--release',action='store_true',help='Exclude work documents and validate product documentation dependencies.')
    args = parser.parse_args()
    print(json.dumps(build(ROOT, args.output,release=args.release), indent=2))
