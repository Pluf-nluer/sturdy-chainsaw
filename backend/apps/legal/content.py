# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded policy file validation; documents are plain text with fixed sections."""
import hashlib
import json
import re
from datetime import date
from pathlib import Path

FUZCAKE_SLUGS = frozenset({'terms','privacy','buying-selling','shipping','returns-cancellations','auctions','grading','community-guidelines'})


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',',':')).encode()).hexdigest()


def text(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError('Policy text must be nonempty, bounded plain text without control characters.')
    return value


def document(value):
    """Validate and copy only known fields, so the fingerprint covers all displayed text."""
    if not isinstance(value,dict) or set(value) != {'slug','version','title','effectiveOn','summary','sections'}:
        raise ValueError('A policy needs slug, version, title, effectiveOn, summary and sections.')
    slug, version = text(value['slug'],48), text(value['version'],64)
    if not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', slug) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', version):
        raise ValueError('Use a stable policy slug and a version made of letters, numbers, dots, hyphens or underscores.')
    effective = date.fromisoformat(value['effectiveOn'])
    if effective.isoformat() != value['effectiveOn']:
        raise ValueError('Use an ISO calendar date for effectiveOn.')
    sections = value['sections']
    if not isinstance(sections,list) or not 1 <= len(sections) <= 40:
        raise ValueError('A policy needs between 1 and 40 sections.')
    result, seen = [], set()
    for section in sections:
        if not isinstance(section,dict) or set(section) != {'id','title','paragraphs'}:
            raise ValueError('Each section needs an id, title and paragraphs.')
        identifier = text(section['id'],48)
        if identifier in seen or not re.fullmatch(r'[a-z][a-z0-9-]*',identifier):
            raise ValueError('Section identifiers must be unique, stable slugs.')
        seen.add(identifier)
        paragraphs = section['paragraphs']
        if not isinstance(paragraphs,list) or not 1 <= len(paragraphs) <= 15:
            raise ValueError('Each section needs between 1 and 15 paragraphs.')
        result.append({'id':identifier,'title':text(section['title'],180),'paragraphs':[text(p,5000) for p in paragraphs]})
    cleaned = {'slug':slug,'version':version,'title':text(value['title'],180),'effectiveOn':effective.isoformat(),
               'summary':text(value['summary'],600),'sections':result}
    if len(json.dumps(cleaned).encode()) > 100000:
        raise ValueError('A policy cannot exceed 100 KB.')
    return cleaned


def collection(value, scope):
    if scope not in ('FUZCAKE','DEPLOYMENT') or not isinstance(value,dict) or set(value) != {'schemaVersion','scope','documents'} or type(value['schemaVersion']) is not int or value['schemaVersion'] != 1 or value['scope'] != scope:
        raise ValueError('Choose the matching scope and collection schemaVersion 1.')
    rows = value['documents']
    if not isinstance(rows,list) or not 2 <= len(rows) <= 32:
        raise ValueError('Publish a complete collection of between 2 and 32 policies.')
    docs = [document(row) for row in rows]
    slugs = [row['slug'] for row in docs]
    required = FUZCAKE_SLUGS if scope == 'FUZCAKE' else {'terms','privacy'}
    if len(slugs) != len(set(slugs)) or not required.issubset(slugs):
        raise ValueError('Policy slugs must be unique and include every required policy.')
    return sorted(docs,key=lambda d:d['slug'])


def load(path, scope):
    """Only operator-supplied paths are read; HTTP never accepts a filename."""
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:raise ValueError('Duplicate JSON keys are not allowed.')
            result[key]=value
        return result
    source = Path(path)
    if source.stat().st_size > 2000000:
        raise ValueError('The policy collection cannot exceed 2 MB.')
    return collection(json.loads(source.read_text(encoding='utf-8'),object_pairs_hook=unique),scope)
