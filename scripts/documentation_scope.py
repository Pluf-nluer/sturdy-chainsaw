# SPDX-License-Identifier: AGPL-3.0-only
"""Keep project rules and private local resources outside product documentation."""
from pathlib import Path


def is_project_rules_path(path: Path, root: Path) -> bool:
    """Match .local and aliases into it without exempting other rule-like names."""
    rules = root / '.local'
    return (path.absolute().is_relative_to(rules.absolute()) or
            path.resolve().is_relative_to(rules.resolve()))


INTERNAL_ROOT_DOCUMENTS = {'AGENTS.md', 'DOCUMENTATION_GUIDE.md', 'TESTING.md'}
INTERNAL_DOCUMENT_GROUPS = {'updates', 'reports', 'releases', 'checklists'}


def is_internal_documentation_path(path: Path, root: Path) -> bool:
    """Exclude exact work-document trees and aliases, not unrelated folder names.

    Operational .local runtime paths are not documents. They remain valid in
    recovery instructions; the rulebook itself is never a product dependency.
    """
    for candidate in (path.absolute(), path.resolve()):
        if not candidate.is_relative_to(root.resolve()):
            continue
        parts = candidate.relative_to(root.resolve()).parts
        if (parts and parts[0] == '.local' or
                len(parts) == 1 and parts[0] in INTERNAL_ROOT_DOCUMENTS or
                parts[:2] == ('documents', 'PROJECT_PRINCIPLES.md') or
                len(parts) >= 2 and parts[0] == 'documents' and parts[1] in INTERNAL_DOCUMENT_GROUPS):
            return True
    return False


def release_documentation_errors(root, documents, included=None):
    """Find links or written document paths which depend on excluded work files."""
    import re
    from urllib.parse import unquote, urlsplit
    errors = []
    for path in documents:
        text = path.read_text(encoding='utf-8')
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', text):
            parsed = urlsplit(target.strip().split(' "', 1)[0].strip('<>'))
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            resolved = (path.parent / unquote(parsed.path)).resolve()
            if is_internal_documentation_path(resolved, root):
                errors.append(f'{path.relative_to(root)}: excluded document dependency {target}')
            elif included is not None:
                if not resolved.is_relative_to(root.resolve()):
                    errors.append(f'{path.relative_to(root)}: link outside the distribution {target}')
                    continue
                relative=resolved.relative_to(root.resolve()).as_posix()
                if relative not in included and not any(name.startswith(relative.rstrip('/')+'/') for name in included):
                    errors.append(f'{path.relative_to(root)}: link missing from the distribution {target}')
        if re.search(r'(?:documents/|\.\./)(?:updates|reports|releases|checklists)(?:/|\b)|\.local/[A-Z_]+\.md', text):
            errors.append(f'{path.relative_to(root)}: work-document path in product content')
    return errors
