# SPDX-License-Identifier: AGPL-3.0-only
"""Rebuild documentation entry points and an archive with one fuzzy-pancake/ root.

Source Markdown files remain authoritative. The main frontend integration guide
is consolidated; all frontend guides live in documents/frontend. Historical
Reports, updates and releases remain separate. No database, upstream call or runtime secret is read.
"""
import argparse
import re
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlsplit,unquote
from documentation_scope import is_project_rules_path, is_internal_documentation_path, release_documentation_errors

ROOT=Path(__file__).resolve().parents[1]
GENERATED={'FUZZY_PANCAKE_DOCUMENTATION.md','DOCUMENTATION_INDEX.md'}
SKIP={'.git','.local','.venv','node_modules','dist','__pycache__'}


def build(destination,archive,release=False):
    if release and (destination.is_relative_to(ROOT) or archive.is_relative_to(ROOT)):
        raise ValueError('Write release documentation outside the source root.')
    if release and destination.exists() and any(destination.iterdir()):
        raise ValueError('Release documentation requires a new or empty output directory.')
    files=sorted(p for p in ROOT.rglob('*.md') if not set(p.relative_to(ROOT).parts)&SKIP and not is_project_rules_path(p, ROOT) and not (p.parent==ROOT and p.name in GENERATED))
    stable=[p for p in files if not is_internal_documentation_path(p, ROOT)]
    if release:
        errors=release_documentation_errors(ROOT,stable)
        if errors:raise ValueError('\n'.join(errors))
        files=stable
    sections={p:f'document-{i+1:03d}' for i,p in enumerate(stable)}
    merged=['[Navigation](NAVIGATION.md)\n\n# fuzzy-pancake platform documentation\n\n',
        f'This reference contains {len(stable)} platform documents, including all module contracts. Each chapter identifies its source path. All frontend guides are included from documents/frontend/. Examples are reference material, not instructions to execute operations.\n\n## Contents\n\n']
    for p,key in sections.items():merged.append(f'- [{p.relative_to(ROOT).as_posix()}](#{key})\n')
    for p,key in sections.items():
        lines=p.read_text().strip().splitlines()
        if lines and re.search(r'\]\([^)]*NAVIGATION\.md\)',lines[0]):lines=lines[1:]
        if lines and re.search(r'\]\([^)]*NAVIGATION\.md\)',lines[-1]):lines=lines[:-1]
        merged.append(f'\n\n## {key}\n\nSource: `{p.relative_to(ROOT).as_posix()}`\n\n')
        fenced=False
        for line in lines:
            if line.lstrip().startswith('```'):fenced=not fenced
            if not fenced:
                if line.startswith('#') and len(line)-len(line.lstrip('#'))<5:line='##'+line
                def rewrite(match):
                    label,target=match.group(1),match.group(2)
                    url=urlsplit(target.strip().split(' "',1)[0].strip('<>'))
                    if url.scheme or url.netloc:return match.group(0)
                    if not url.path:return f'[{label}](#{sections[p]})' if url.fragment else match.group(0)
                    source=(p.parent/unquote(url.path)).resolve()
                    if source in sections:return f'[{label}](#{sections[source]})'
                    if source.is_relative_to(ROOT):return f'{label} (`{source.relative_to(ROOT).as_posix()}`)'
                    return match.group(0)
                line=re.sub(r'\[([^\]]*)\]\(([^)]+)\)',rewrite,line)
            merged.append(line+'\n')
    merged.append('\n[Navigation](NAVIGATION.md)\n')
    (ROOT/'FUZZY_PANCAKE_DOCUMENTATION.md').write_text(''.join(merged))
    index=['[Navigation](NAVIGATION.md)\n\n# Documentation index\n\n',
        f'{len(stable)} product documents are listed below. FUZZY_PANCAKE_DOCUMENTATION.md consolidates their current contracts and guides. Generated entry points live inside the fuzzy-pancake source root.\n\n']
    for heading,predicate in (
        ('Module contracts',lambda p:p.parent==ROOT/'documents/modules'),
        ('Frontend documentation',lambda p:p.parent == ROOT/'documents/frontend'),
        ('Other documentation',lambda p:p.parent!=ROOT/'documents/modules' and p.parent != ROOT/'documents/frontend')):
        index.append(f'## {heading}\n\n')
        for p in stable:
            if predicate(p):index.append(f'- [{p.relative_to(ROOT).as_posix()}](<{p.relative_to(ROOT).as_posix()}>)\n')
        index.append('\n')
    index.append('[Navigation](NAVIGATION.md)\n')
    (ROOT/'DOCUMENTATION_INDEX.md').write_text(''.join(index))
    complete=files+[ROOT/name for name in sorted(GENERATED)]
    copied=set()
    def copy(source):
        if is_project_rules_path(source, ROOT):return
        if release and is_internal_documentation_path(source, ROOT):return
        target=destination/'fuzzy-pancake'/source.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        copied.add(target)
    for p in complete:copy(p)
    for p in (ROOT/'documents').rglob('*'):
        if p.is_file() and p.suffix in ('.txt','.graphql'):copy(p)
    for p in complete:
        text=re.sub(r'```.*?```','',p.read_text(),flags=re.S)
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',text):
            url=urlsplit(target.strip().split(' "',1)[0].strip('<>'))
            if url.scheme or url.netloc or not url.path:continue
            source=(p.parent/unquote(url.path)).resolve()
            if not source.is_relative_to(ROOT) or not source.exists():continue
            if is_project_rules_path(source, ROOT):continue
            if source.is_dir():(destination/'fuzzy-pancake'/source.relative_to(ROOT)).mkdir(parents=True,exist_ok=True)
            elif not source.name.startswith('.env') or source.name.endswith('.template'):copy(source)
    if release:
        content_root=destination/'fuzzy-pancake'
        included={p.relative_to(content_root).as_posix() for p in copied}
        errors=release_documentation_errors(content_root,[p for p in copied if p.suffix=='.md'],included)
        if errors:raise ValueError('\n'.join(errors))
    archive.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as output:
        for p in sorted(copied):
            output.write(p,p.relative_to(destination))
    with zipfile.ZipFile(archive) as output:
        if output.testzip() is not None or not all(p.startswith('fuzzy-pancake/') for p in output.namelist()):raise RuntimeError('Invalid documentation archive')
    print(f'Documentation ready: {len(files)} source documents, {len(stable)} platform chapters, one fuzzy-pancake/ archive root.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-directory',type=Path,default=ROOT.parent/'fuzzy-pancake-documentation')
    parser.add_argument('--archive',type=Path,default=ROOT.parent/'fuzzy-pancake-documentation.zip')
    parser.add_argument('--release',action='store_true',help='Export product documentation without work-document dependencies.')
    args=parser.parse_args()
    build(args.output_directory.resolve(),args.archive.resolve(),release=args.release)
