# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit owner-scoped intake. No dependency on catalog, search or article models."""
import hashlib
import json
import unicodedata
import uuid
import re
from datetime import timedelta, timezone as utc
from django.conf import settings
from django.db.models import Count, Sum, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from .contract import TYPES
from .models import ActivityEvent, ActivityPreference, ActivityQuota
from .storage import storage


def subject(user):
    """Bind to the account incarnation so restored/reused numeric IDs cannot inherit history.

    date_joined is server-owned identity data. This hash is a storage key, not
    encryption or anonymization; it is never accepted from a client.
    """
    joined = user.date_joined.astimezone(utc.utc).isoformat()
    return hashlib.sha256(f'{settings.ACTIVITY_ACCOUNT_NAMESPACE}:{user.pk}:{joined}'.encode()).hexdigest()


def policy():
    return settings.POLICY['activity']


def enabled_types():
    return sorted(name for name, enabled in policy()['types'].items() if enabled)


def consent_scope():
    return hashlib.sha256((policy()['consent_version'] + ':' + ','.join(enabled_types())).encode()).hexdigest()


def role_allowed(user, name):
    return user.role in {v.strip() for v in policy()[name + '_allowed_roles'].split(',') if v.strip()}


def gate(user, name):
    if not policy()[name + '_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if not role_allowed(user, name):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)


def retained(user):
    return ActivityEvent.objects.filter(subject_id=subject(user), received_at__gte=timezone.now() - timedelta(days=policy()['retention_days']))


def config_for(request):
    user = require_user(request)
    with storage():
        preference = ActivityPreference.objects.filter(subject_id=subject(user)).first()
        consent = bool(preference and preference.consent and preference.scope == consent_scope())
    return dict(collectionEnabled=policy()['collection_enabled'], collectionAllowed=policy()['collection_enabled'] and role_allowed(user, 'collection'),
                statisticsEnabled=policy()['statistics_enabled'], statisticsAllowed=policy()['statistics_enabled'] and role_allowed(user, 'statistics'),
                enabledTypes=enabled_types(), collectionConsent=consent, consentScope=consent_scope(),
                retentionDays=policy()['retention_days'], durationMaxMs=policy()['duration_max_ms'], requestMaxBytes=policy()['request_max_bytes'])


def preferences(request, payload):
    user = require_user(request)
    if set(payload) - {'collectionConsent', 'consentScope'}:
        raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
    consent = payload.get('collectionConsent')
    if type(consent) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'collectionConsent')
    if consent:
        gate(user, 'collection')
        if not enabled_types():
            raise DomainError(ErrorCode.ACTIVITY_TYPE_DISABLED)
        if payload.get('consentScope') != consent_scope():
            raise DomainError(ErrorCode.CONFLICT, 'consentScope')
    with storage(write=True):
        ActivityPreference.objects.update_or_create(subject_id=subject(user), defaults={'consent': consent, 'scope': consent_scope() if consent else ''})
    return dict(collectionConsent=consent, consentScope=consent_scope())


def uuid_value(value, field):
    try:
        if not isinstance(value, str):
            raise ValueError('Expected UUID string')
        return str(uuid.UUID(value))
    except ValueError:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field) from None


def text(value, maximum, field):
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    result = unicodedata.normalize('NFC', value).strip()
    if not result or len(result) > maximum or any(unicodedata.category(c) in ('Cc', 'Cs') for c in result):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    if field == 'pageKey' and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}', result):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    if field == 'targetId' and (result.startswith(('http:', 'https:', '/')) or '?' in result or '#' in result):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return result


def timestamp(value, field):
    try:
        result = parse_datetime(value) if isinstance(value, str) and len(value) <= 40 else None
        if result is None or timezone.is_naive(result) or result.utcoffset() != timedelta(0):
            raise ValueError('Expected UTC timestamp')
        return result.astimezone(utc.utc)
    except ValueError:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field) from None


def normalize(payload):
    name = payload.get('type')
    if not isinstance(name, str) or name not in TYPES:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'type')
    fields = {'eventId', 'type', 'occurredAt'}
    if name != 'SEARCH_HISTORY':
        fields.add('viewId')
    if name.startswith(('PRODUCT_', 'ARTICLE_')):
        fields.add('targetId')
    if name.startswith('PAGE_'):
        fields.add('pageKey')
    if name == 'SEARCH_HISTORY':
        fields.add('searchText')
    if name.endswith('TIME'):
        fields.add('durationMs')
    if set(payload) - fields:
        raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
    value = {'type': name, 'eventId': uuid_value(payload.get('eventId'), 'eventId')}
    for field in fields - {'type', 'eventId', 'occurredAt'}:
        raw = payload.get(field)
        if field == 'viewId':
            value[field] = uuid_value(raw, field)
        elif field == 'durationMs':
            if type(raw) is not int or not 1 <= raw <= policy()['duration_max_ms']:
                raise DomainError(ErrorCode.VALIDATION_INVALID, field)
            value[field] = raw
        else:
            value[field] = text(raw, {'targetId': 255, 'pageKey': 100, 'searchText': 200}[field], field)
    if 'occurredAt' in payload:
        value['occurredAt'] = timestamp(payload['occurredAt'], 'occurredAt').isoformat()
    return value


def record(request, payload):
    """Commit one event and budget atomically; serialize with consent withdrawal."""
    user = require_user(request)
    gate(user, 'collection')
    value = normalize(payload)
    if value['type'] not in enabled_types():
        raise DomainError(ErrorCode.ACTIVITY_TYPE_DISABLED, 'type')
    fingerprint = hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with storage(write=True):
        preference = ActivityPreference.objects.filter(subject_id=subject(user)).first()
        if not preference or not preference.consent or preference.scope != consent_scope():
            raise DomainError(ErrorCode.ACTIVITY_CONSENT_REQUIRED)
        row = ActivityEvent.objects.filter(subject_id=subject(user), event_id=value['eventId']).first()
        cutoff = timezone.now() - timedelta(days=policy()['retention_days'])
        if row:
            if row.received_at < cutoff or row.fingerprint != fingerprint:
                raise DomainError(ErrorCode.CONFLICT, 'eventId')
            return dict(stored=True, created=False, eventId=str(row.event_id), receivedAt=row.received_at.isoformat())
        now = timezone.now()
        occurred = timestamp(value['occurredAt'], 'occurredAt') if 'occurredAt' in value else now
        if not now - timedelta(hours=24) <= occurred <= now + timedelta(minutes=5):
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'occurredAt')
        minute = int(now.timestamp()) // 60
        quota, _ = ActivityQuota.objects.get_or_create(subject_id=subject(user), defaults={'minute': minute})
        if quota.minute != minute:
            quota.minute, quota.count = minute, 0
        if quota.count >= policy()['events_per_minute']:
            raise DomainError(ErrorCode.RATE_LIMITED, params={'retryAfter': 60 - int(now.timestamp()) % 60})
        quota.count += 1
        quota.save(update_fields=['minute', 'count'])
        row = ActivityEvent.objects.create(subject_id=subject(user), event_id=value['eventId'], type=value['type'], fingerprint=fingerprint,
            view_id=value.get('viewId'), target_id=value.get('targetId'), page_key=value.get('pageKey'),
            search_text=value.get('searchText'), duration_ms=value.get('durationMs'), occurred_at=occurred)
        return dict(stored=True, created=True, eventId=str(row.event_id), receivedAt=row.received_at.isoformat())


def delete_history(request):
    """Revoke and delete atomically; retain the current-minute anti-abuse counter."""
    user = require_user(request)
    with storage(write=True):
        ActivityPreference.objects.update_or_create(subject_id=subject(user), defaults={'consent': False, 'scope': ''})
        count, _ = ActivityEvent.objects.filter(subject_id=subject(user)).delete()
    return dict(deleted=count, collectionConsent=False)


def integer(value, field, maximum):
    if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 19 or not 1 <= int(value) <= maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return int(value)


def filter_type(rows, name):
    if name is None:
        return rows
    if name not in TYPES:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'type')
    return rows.filter(type=name)


def history(request, args):
    user = require_user(request)
    gate(user, 'statistics')
    if set(args) - {'type', 'first', 'beforeId'}:
        raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
    size = integer(args['first'], 'first', 100) if 'first' in args else policy()['page_size']
    with storage():
        rows = filter_type(retained(user), args.get('type'))
        if 'beforeId' in args:
            rows = rows.filter(id__lt=integer(args['beforeId'], 'beforeId', 9223372036854775807))
        batch = list(rows.order_by('-id')[:size + 1])
    return dict(items=[dict(id=row.pk, eventId=str(row.event_id), type=row.type,
        viewId=str(row.view_id) if row.view_id else None, targetId=row.target_id, pageKey=row.page_key,
        searchText=row.search_text, durationMs=row.duration_ms, occurredAt=row.occurred_at.isoformat(), receivedAt=row.received_at.isoformat()) for row in batch[:size]],
        hasNextPage=len(batch) > size, endId=batch[min(size, len(batch)) - 1].pk if batch else None)


def statistics(request, args):
    user = require_user(request)
    gate(user, 'statistics')
    if set(args) - {'from', 'to', 'type'}:
        raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
    now = timezone.now()
    start = timestamp(args['from'], 'from') if 'from' in args else max(now - timedelta(days=7), now - timedelta(days=policy()['retention_days']))
    end = timestamp(args['to'], 'to') if 'to' in args else now
    if start >= end or end > now + timedelta(minutes=5) or start < now - timedelta(days=policy()['retention_days']) or end - start > timedelta(days=31):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'from')
    with storage():
        source = filter_type(retained(user), args.get('type'))
        window = Q(received_at__gte=start, received_at__lt=end)
        rows = list(source.values('type').annotate(recordedCount=Count('id', filter=window), recordedActiveMs=Sum('duration_ms', filter=window)))
        if not rows:
            raise DomainError(ErrorCode.ACTIVITY_DATA_UNAVAILABLE)
        values = {row['type']: dict(recordedCount=row['recordedCount'], recordedActiveMs=(row['recordedActiveMs'] or 0) if row['type'].endswith('TIME') else None) for row in rows}
    names = [args['type']] if 'type' in args else list(TYPES)
    metrics = {name: values.get(name) for name in names}
    return dict(metrics=metrics, coverage='RECORDED_EVENTS_ONLY', **{'from': start.isoformat(), 'to': end.isoformat()})


def prune():
    count = 0
    cutoff = timezone.now() - timedelta(days=policy()['retention_days'])
    while True:
        with storage(write=True):
            ids = list(ActivityEvent.objects.filter(received_at__lt=cutoff).order_by('id').values_list('id', flat=True)[:500])
            if not ids:
                break
            deleted, _ = ActivityEvent.objects.filter(id__in=ids).delete()
            count += deleted
    while True:
        with storage(write=True):
            ids = list(ActivityQuota.objects.filter(minute__lt=int(timezone.now().timestamp()) // 60).values_list('subject_id', flat=True)[:500])
            if not ids:
                return count
            ActivityQuota.objects.filter(subject_id__in=ids).delete()
