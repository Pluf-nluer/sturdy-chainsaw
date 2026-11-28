# SPDX-License-Identifier: AGPL-3.0-only
"""Read the packaged fictional brand catalog without account or provider access."""
import json
import re
from pathlib import Path

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET


class BrandCatalogError(ValueError):
    """The packaged catalog cannot provide a complete public brand identity."""


KINDS = frozenset({'platform-wallet', 'bank', 'external-wallet', 'platform-delivery', 'seller-delivery'})
TEXT_FIELDS = ('name', 'kind', 'tagline', 'description', 'specialty', 'display_font', 'design_brief', 'artwork_status')
MAX_LENGTHS = {'description': 2000, 'design_brief': 2000}


def catalog_path():
    """Use the image's bundled data or the source checkout's sibling directory."""
    packaged = settings.BASE_DIR / 'fuzcake-data'
    directory = packaged if packaged.is_dir() else settings.BASE_DIR.parent / 'fuzcake-data'
    return directory / 'catalog' / 'brands.json'


def _text(record, key):
    """Require meaningful bounded text, preserving the author's original wording."""
    value = record.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_LENGTHS.get(key, 300):
        raise BrandCatalogError('Invalid catalog text.')
    return value


def load_catalog(path=None):
    """Return an allowlisted public projection; never return raw catalog records.

    An internal path override supports isolated validation. HTTP inputs cannot
    select files. Unknown source fields are deliberately excluded so future
    source metadata cannot silently become public account or payment data.
    """
    try:
        source = json.loads(Path(path or catalog_path()).read_text(encoding='utf-8'))
        if not isinstance(source, dict) or type(source.get('schema_version')) is not int or source['schema_version'] != 1:
            raise BrandCatalogError('Unsupported catalog.')
        for field in ('collection', 'owner', 'license'):
            _text(source, field)
        rows = source.get('brands')
        if not isinstance(rows, list) or not rows:
            raise BrandCatalogError('Missing brands.')
        brands, seen, descriptions, specialties = [], set(), set(), set()
        for record in rows:
            if not isinstance(record, dict):
                raise BrandCatalogError('Invalid brand.')
            identifier = _text(record, 'id')
            if not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', identifier) or identifier in seen:
                raise BrandCatalogError('Invalid brand identity.')
            seen.add(identifier)
            texts = {field: _text(record, field) for field in TEXT_FIELDS}
            if texts['kind'] not in KINDS or record.get('fictional') is not True:
                raise BrandCatalogError('Unsupported brand kind.')
            description, specialty = texts['description'].strip().casefold(), texts['specialty'].strip().casefold()
            if description in descriptions or specialty in specialties:
                raise BrandCatalogError('Brand descriptions must be distinct.')
            descriptions.add(description)
            specialties.add(specialty)
            icon, palette = record.get('icon'), record.get('palette')
            if not isinstance(icon, dict) or not isinstance(palette, dict):
                raise BrandCatalogError('Missing identity details.')
            library, name = _text(icon, 'library'), _text(icon, 'name')
            if library not in {'Lucide', 'Google Material'} or not re.fullmatch(r'[a-z][a-z0-9_-]*', name):
                raise BrandCatalogError('Unsupported icon identity.')
            colours = {key: _text(palette, key) for key in ('primary', 'surface')}
            if any(not re.fullmatch(r'#[0-9A-Fa-f]{6}', colour) for colour in colours.values()):
                raise BrandCatalogError('Invalid brand palette.')
            brands.append({
                'id': identifier, 'name': texts['name'], 'kind': texts['kind'],
                'description': texts['description'], 'specialty': texts['specialty'],
                'tagline': texts['tagline'], 'fictional': True,
                'icon': {'library': library, 'name': name}, 'palette': colours,
                'displayFont': texts['display_font'], 'designBrief': texts['design_brief'],
                'artworkStatus': texts['artwork_status'],
            })
        return {'collection': source['collection'], 'owner': source['owner'], 'license': source['license'], 'brands': brands}
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        raise BrandCatalogError('Brand information is unavailable.') from error


@require_GET
def catalog(request, brand_id=None):
    """Public, profile-gated list/detail with no database, telemetry or writes."""
    if not settings.FUZCAKE_ENABLED:
        response = JsonResponse({'message': 'Fuzcake brand information is unavailable.'}, status=404)
    else:
        try:
            data = load_catalog()
        except BrandCatalogError:
            response = JsonResponse({'message': 'Brand information is temporarily unavailable. Please try again later.'}, status=503)
        else:
            if brand_id is None:
                response = JsonResponse(data)
            else:
                brand = next((row for row in data['brands'] if row['id'] == brand_id), None)
                response = JsonResponse({'brand': brand} if brand else {'message': 'This brand could not be found.'}, status=200 if brand else 404)
    response['Cache-Control'] = 'no-store'
    return response
