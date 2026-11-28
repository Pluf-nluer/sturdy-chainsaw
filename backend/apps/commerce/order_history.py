# SPDX-License-Identifier: AGPL-3.0-only
"""Buyer-owned cached order search; reads never contact Saleor or change orders."""
import hashlib
import json
import unicodedata
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.core import signing
from django.utils import timezone

from apps.core.errors import DomainError, ErrorCode
from .models import OrderPlacement

CURSOR_SALT = 'fuzzy-pancake.buyer-order-history.v1'


def search_text(snapshot):
    """Index order number and purchased names/SKUs, excluding contact and money."""
    if not isinstance(snapshot, dict):
        return ''
    values = [snapshot.get('number', '')]
    for line in snapshot.get('lines', []) or []:
        if isinstance(line, dict):
            values.extend(line.get(key, '') for key in ('product_name', 'variant_name', 'sku'))
    return unicodedata.normalize('NFC', '\n'.join(v for v in values if isinstance(v, str)))


def page(request, first=None, before_id=None, after=None, filter=None, order='NEWEST'):
    """Filter local proven orders; count precedes the cursor boundary.

    Pages are a live view, not a frozen snapshot. after binds the account,
    credential, normalized filters and direction; beforeId preserves legacy
    NEWEST navigation. Neither cursor exposes native IDs or customer details.
    """
    from . import orders
    from apps.accounts.administration import identifier

    user = orders.actor(request)
    orders.history_gate()
    first = orders.config()['page_size'] if first is None else first
    if type(first) is not int or not 1 <= first <= orders.config()['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    if order not in ('NEWEST', 'OLDEST'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'order')
    filters = dict(filter or {})
    raw_search = filters.get('search') or ''
    if not isinstance(raw_search, str):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
    search = unicodedata.normalize('NFC', raw_search).strip()
    if len(search) > settings.CATALOG_SEARCH_MAX_LENGTH or any(unicodedata.category(c) in ('Cc', 'Cs') for c in search):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
    statuses = filters.get('statuses')
    if statuses is not None and (not isinstance(statuses, (list, tuple)) or not 1 <= len(statuses) <= len(orders.STATUSES) or any(s not in orders.STATUSES for s in statuses)):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'statuses')
    statuses = sorted(set(statuses or []))
    paid, attention = filters.get('is_paid'), filters.get('needs_attention')
    for field, value in [('isPaid', paid), ('needsAttention', attention)]:
        if value is not None and type(value) is not bool:
            raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    start, end = filters.get('placed_from'), filters.get('placed_until')
    for field, value in [('placedFrom', start), ('placedUntil', end)]:
        if value is not None and (not isinstance(value, datetime) or timezone.is_naive(value)):
            raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    if start is not None and end is not None and start >= end:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'placedUntil')
    rows = OrderPlacement.objects.filter(user=user, state__in=orders.CREATED)
    if search:
        rows = rows.filter(search_text__icontains=search)
    if statuses:
        rows = rows.filter(snapshot__status__in=statuses)
    if paid is not None:
        rows = rows.filter(snapshot__is_paid=paid)
    if attention is not None:
        rows = rows.exclude(attention_reasons=[]) if attention else rows.filter(attention_reasons=[])
    if start is not None:
        rows = rows.filter(created_at__gte=start)
    if end is not None:
        rows = rows.filter(created_at__lt=end)
    total = rows.count()
    scope = hashlib.sha256(json.dumps([user.pk, user.password, search, statuses, paid, attention,
        start.astimezone(dt_timezone.utc).isoformat() if start else None,
        end.astimezone(dt_timezone.utc).isoformat() if end else None, order], separators=(',', ':')).encode()).hexdigest()
    if before_id is not None and (after is not None or order != 'NEWEST'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'beforeId')
    boundary = identifier(before_id, 'beforeId') if before_id is not None else None
    if after is not None:
        try:
            if not isinstance(after, str) or not 1 <= len(after) <= 2048:
                raise ValueError()
            value = signing.loads(after, salt=CURSOR_SALT)
            if not isinstance(value, dict) or value.get('version') != 1 or value.get('scope') != scope:
                raise ValueError()
            boundary = value['id']
            if type(boundary) is not int or not 1 <= boundary < 2**63:
                raise ValueError()
        except (signing.BadSignature, ValueError, KeyError, TypeError):
            raise DomainError(ErrorCode.CONFLICT, 'after', 'Open the first order page and try again.') from None
    if boundary is not None:
        rows = rows.filter(**{'pk__lt' if order == 'NEWEST' else 'pk__gt': boundary})
    batch = list(rows.order_by('-pk' if order == 'NEWEST' else 'pk')[:first+1])
    visible = batch[:first]
    last = visible[-1] if visible else None
    return dict(items=[dict(id=r.pk, payment_method=r.payment_method, number=r.snapshot['number'], status=r.snapshot['status'],
        is_paid=r.snapshot['is_paid'], total=r.snapshot['total'], attention_reasons=r.attention_reasons,
        observed_at=r.observed_at, created_at=r.created_at) for r in visible], total_count=total,
        has_next_page=len(batch)>first, end_id=last.pk if last else None,
        end_cursor=signing.dumps({'version': 1, 'scope': scope, 'id': last.pk}, salt=CURSOR_SALT, compress=True) if last else None)
