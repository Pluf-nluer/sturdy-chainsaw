# SPDX-License-Identifier: AGPL-3.0-only
"""Private address-book reads with bounded filters and owner-bound cursors.

No checkout, activity, consent or address mutation occurs during these reads.
Cursors contain only an ID/default flag and a digest of owner/query scope.
"""
import hashlib
import json
import re
import unicodedata

from django.conf import settings
from django.core import signing
from django.db.models import Q

from apps.core.errors import DomainError, ErrorCode
from .models import Address
from .services import address_owner

ORDERS = {'DEFAULT_FIRST': ('-is_default', 'id'), 'NEWEST': ('-id',), 'OLDEST': ('id',)}
CURSOR_SALT = 'fuzzy-pancake.address-book.v1'


def page(request, first=None, after=None, search='', country=None, is_default=None, order='DEFAULT_FIRST'):
    """Return an owner-only page/count and default, independent of page filters.

    first uses the published catalog pagination policy. Search uses the published
    CATALOG_SEARCH_MAX_LENGTH; changing these values cannot bypass ownership.
    Editing/default changes between reads can move rows; this is not a snapshot.
    """
    user = address_owner(request)
    first = settings.POLICY['catalog']['default_page_size'] if first is None else first
    if type(first) is not int or not 1 <= first <= settings.POLICY['catalog']['max_page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    search = unicodedata.normalize('NFC', search or '').strip()
    if len(search) > settings.CATALOG_SEARCH_MAX_LENGTH or any(unicodedata.category(c) in ('Cc', 'Cs') for c in search):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
    country = (country or '').strip().upper()
    if country and not re.fullmatch('[A-Z]{2}', country):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'country')
    if order not in ORDERS or is_default is not None and type(is_default) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'order' if order not in ORDERS else 'isDefault')
    rows = Address.objects.filter(user=user)
    default = rows.filter(is_default=True).first()
    if search:
        match = Q()
        for field in ('label', 'recipient', 'company', 'street_line1', 'street_line2', 'city', 'district', 'region', 'postal_code', 'country'):
            match |= Q(**{field+'__icontains': search})
        rows = rows.filter(match)
    if country:
        rows = rows.filter(country=country)
    if is_default is not None:
        rows = rows.filter(is_default=is_default)
    total = rows.count()
    scope = hashlib.sha256(json.dumps([user.pk, user.password, search, country, is_default, order], separators=(',', ':')).encode()).hexdigest()
    if after is not None:
        try:
            if not isinstance(after, str) or not 1 <= len(after) <= 2048:
                raise ValueError()
            value = signing.loads(after, salt=CURSOR_SALT)
            if not isinstance(value, dict) or value.get('version') != 1 or value.get('scope') != scope:
                raise ValueError()
            pk, flag = value['id'], value['default']
            if type(pk) is not int or not 1 <= pk < 2**63 or type(flag) is not bool:
                raise ValueError()
            if order == 'DEFAULT_FIRST':
                rows = rows.filter(Q(is_default=flag, id__gt=pk) | Q(is_default=False)) if flag else rows.filter(is_default=False, id__gt=pk)
            else:
                rows = rows.filter(**{'id__lt' if order == 'NEWEST' else 'id__gt': pk})
        except (signing.BadSignature, ValueError, TypeError, KeyError):
            raise DomainError(ErrorCode.CONFLICT, 'after', 'Open the first address page and try again.') from None
    batch = list(rows.order_by(*ORDERS[order])[:first+1])
    visible = batch[:first]
    last = visible[-1] if visible else None
    cursor = signing.dumps({'version': 1, 'scope': scope, 'id': last.pk, 'default': last.is_default}, salt=CURSOR_SALT, compress=True) if last else None
    return {'addresses': visible, 'default_address': default, 'total_count': total, 'has_next_page': len(batch) > first, 'end_cursor': cursor}


def get(request, address_id):
    """Return the current owner's entry; foreign and absent IDs look identical."""
    user = address_owner(request)
    row = Address.objects.filter(user=user, pk=address_id).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    return row
