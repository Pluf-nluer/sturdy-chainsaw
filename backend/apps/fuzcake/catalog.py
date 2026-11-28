# SPDX-License-Identifier: AGPL-3.0-only
"""Validate source cards as data and derive repeatable, domain-neutral listings."""
import json
import unicodedata
from decimal import Decimal
from urllib.parse import urlsplit
from django.core.management.base import CommandError


def load_cards(path):
    """Parse a bounded operator-supplied file; never execute embedded descriptions."""
    if path.stat().st_size > 16 * 1024 * 1024:
        raise CommandError('The fuzcake catalog exceeds the supported file size.')
    source = json.loads(path.read_text(encoding='utf-8'))
    rows = source.get('cardList') if isinstance(source, dict) else None
    if not isinstance(rows, list) or not rows:
        raise CommandError('The source must contain a nonempty cardList array.')
    seen, result = set(), []
    for row in rows:
        if not isinstance(row, dict):
            raise CommandError('Every card must be an object.')
        index = row.get('card_idx')
        name = row.get('card_name')
        if isinstance(name,str):
            name=name.strip()
        url = row.get('card_image')
        if type(index) is not int or not 1 <= index <= 2147483647 or index in seen:
            raise CommandError('Card identities must be unique positive integers.')
        if not isinstance(name,str) or not name.strip() or len(name)>250:
            raise CommandError('Every card needs a valid product name.')
        if not isinstance(url, str) or len(url)>2048:
            raise CommandError('Every card needs a valid source image URL.')
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.hostname != 'cookierunbraverse.com' or parsed.port not in (None,443) or parsed.username or parsed.password:
            raise CommandError('The catalog image must use the reviewed HTTPS source host.')
        category = row.get('card_product_title') or None
        if isinstance(category,str):
            category=category.strip() or None
        if category is not None and (not isinstance(category,str) or len(category)>250):
            raise CommandError('The source category must be a short name.')
        artist = row.get('card_artist_title') or ''
        if isinstance(artist,str):
            artist=artist.strip()
        if not isinstance(artist,str) or len(artist)>1000:
            raise CommandError('The source artist credit must be plain text.')
        if any(unicodedata.category(c) in ('Cc','Cs') for value in (name,category or '',artist) for c in value):
            raise CommandError('Product names and credits contain unsupported characters.')
        attributes = {key:row[key] for key in ('card_no','card_type','card_rare','card_level','card_hp','card_energy_type','card_grade','card_color') if row.get(key) not in (None,'')}
        if any(type(value) not in (str,int,float,bool) or len(str(value))>1000 for value in attributes.values()):
            raise CommandError('Source attributes must be short text or numbers.')
        seen.add(index)
        # Source flags control import eligibility, not inventory or transaction truth.
        if row.get('delete_dt') or str(row.get('card_enable')) != '1' or str(row.get('card_is_hidden')) != '0':
            continue
        result.append({'source_id':index,'sku':f'FUZCAKE-CARD-{index}', 'slug':f'fuzcake-card-{index}',
            'name':name.strip(),'price':Decimal(index)*10,'currency':'VND','image_url':url,
            'category':category,
            'description':'\n'.join(str(row.get(key) or '') for key in ('card_skill_name','card_skill_text','card_attack_text','card_flip')).strip(),
            'attributes':attributes,
            'attribution':artist, 'source_record':row})
    return result
