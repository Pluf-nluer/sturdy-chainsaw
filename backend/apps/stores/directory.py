# SPDX-License-Identifier: AGPL-3.0-only
"""Stable, scope-bound public directory pages, without owner contacts or fake metrics."""
import hashlib
import json
import unicodedata
from django.conf import settings
from django.core import signing
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.dateparse import parse_datetime
from apps.core.countries import COUNTRY_CODES
from apps.core.errors import DomainError, ErrorCode
from .models import Store

ORDERS = {'DIRECTORY':('id',), 'NAME_ASC':('sort_name','id'), 'NAME_DESC':('-sort_name','-id'), 'NEWEST':('-created_at','-id')}
SALT = 'fuzzy-pancake.public-store-directory.v1'


def term(value, field):
    value = unicodedata.normalize('NFC', value or '').strip()
    if len(value)>settings.CATALOG_SEARCH_MAX_LENGTH or any(unicodedata.category(c) in ('Cc','Cs') for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return value


def visible_stores(search='', seller='', country=None):
    """Match only public profile/display-name fields, never username/contact."""
    search=term(search,'search');seller=term(seller,'seller')
    country=(country or '').strip().upper()
    if country and country not in COUNTRY_CODES:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'country')
    rows=Store.objects.select_related('owner').filter(is_active=True,is_suspended=False,owner__is_active=True)
    if search:rows=rows.filter(Q(name__icontains=search)|Q(description__icontains=search))
    if seller:rows=rows.filter(owner__display_name__icontains=seller)
    if country:rows=rows.filter(country__iexact=country)
    return rows, [search,seller,country]


def scope_key(filters, order):
    return hashlib.sha256(json.dumps([filters,order],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def cursor_error():
    return DomainError(ErrorCode.CONFLICT,'after','These results need a fresh start. Open the first page and try again.')


def page(limit, search='', seller='', country=None, order='DIRECTORY', after=None, after_id=None, include_total=False):
    """Count the full filtered set, then apply a signed keyset and one lookahead.

    Cursors bind to normalized search/seller/location/order. They contain only a
    public sort value and store ID, never contacts or a bearer capability. Store
    edits between requests can still move rows; this is not a database snapshot.
    """
    rows,filters=visible_stores(search,seller,country)
    if order not in ORDERS or after_id is not None and (after is not None or order!='DIRECTORY' or after_id<0):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'afterId')
    total=rows.count() if include_total else None
    scope=scope_key(filters,order)
    rows=rows.annotate(sort_name=Lower('name'))
    if after is not None:
        try:
            if not isinstance(after,str) or not 1<=len(after)<=2048:raise ValueError()
            value=signing.loads(after,salt=SALT)
            pk=value['id'];key=value['key']
            if value['version']!=1 or value['scope']!=scope or type(pk) is not int or not 1<=pk<2**63:raise ValueError()
            if order=='DIRECTORY':
                if key is not None:raise ValueError()
                rows=rows.filter(id__gt=pk)
            elif order in ('NAME_ASC','NAME_DESC'):
                if not isinstance(key,str) or len(key)>150:raise ValueError()
                comparison='gt' if order=='NAME_ASC' else 'lt'
                rows=rows.filter(Q(**{'sort_name__'+comparison:key})|Q(sort_name=key,**{'id__'+comparison:pk}))
            else:
                stamp=parse_datetime(key)
                if stamp is None or stamp.tzinfo is None:raise ValueError()
                rows=rows.filter(Q(created_at__lt=stamp)|Q(created_at=stamp,id__lt=pk))
        except (signing.BadSignature,ValueError,TypeError,KeyError):
            raise cursor_error() from None
    elif after_id is not None:
        rows=rows.filter(id__gt=after_id)
    batch=list(rows.order_by(*ORDERS[order])[:limit+1]);visible=batch[:limit]
    last=visible[-1] if visible else None
    key=last.sort_name if last and order.startswith('NAME_') else last.created_at.isoformat() if last and order=='NEWEST' else None
    end=signing.dumps({'version':1,'scope':scope,'id':last.pk,'key':key},salt=SALT,compress=True) if last else None
    return {'stores':visible,'has_next_page':len(batch)>limit,'end_id':last.pk if last else None,'end_cursor':end,'total_count':total}


def countries():
    """Only actual public store locations; these do not promise delivery coverage."""
    rows,_=visible_stores()
    return sorted({code.upper() for code in rows.exclude(country='').values_list('country',flat=True).distinct() if code.upper() in COUNTRY_CODES})
