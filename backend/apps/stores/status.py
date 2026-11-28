# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned owner availability and independent administrator suspension, with minimal atomic audit."""
import hashlib
import json
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.catalog.schema import page_size
from apps.core.errors import DomainError, ErrorCode
from .models import Store, StoreStatusEvent as Event

ADMIN_REASONS = ('POLICY_VIOLATION', 'SECURITY_REVIEW', 'ADMIN_CORRECTION', 'APPEAL_ACCEPTED')


def config():
    return settings.POLICY['stores']


def cutoff():
    return timezone.now() - timedelta(days=config()['status_retention_days'])


def actor(request, source, lock=False):
    current = require_user(request)
    user = (User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if source in ('ADMIN', 'LEGACY_ADMIN'):
        permission = 'stores.manage_store_status' if source == 'ADMIN' else 'catalog.manage_all_products'
        if user.role != 'ADMIN' or not user.has_perm(permission):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    elif source != 'OWNER_READ':
        from apps.catalog.management import platform_admin
        if user.role != 'SELLER' and not platform_admin(user):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def project(store):
    """Only status facts; no profile text, owner contact or audit identity."""
    return dict(id=store.pk, active=store.is_active, suspended=store.is_suspended, revision=store.status_revision,
                locally_available=store.is_active and not store.is_suspended and store.owner.is_active)


def budget(user):
    now = timezone.now()
    key = hashlib.sha256(f'store-status:{user.pk}'.encode()).hexdigest()
    row, _ = RateBucket.objects.get_or_create(key=key, defaults={
        'resets_at': now + timedelta(seconds=config()['status_window_seconds'])})
    if row.resets_at <= now:
        row.count, row.resets_at = 0, now + timedelta(seconds=config()['status_window_seconds'])
    if row.count >= config()['status_updates_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count += 1
    row.save(update_fields=['count', 'resets_at'])


def record(user, store, source, reason, active=None, suspended=None, nonce=None, digest=''):
    """Caller holds actor then store locks inside an atomic transaction, including legacy profile patches."""
    next_active = store.is_active if active is None else active
    next_suspended = store.is_suspended if suspended is None else suspended
    from .models import StoreClosure
    if next_active and StoreClosure.objects.filter(store=store).exists():
        raise DomainError(ErrorCode.CONFLICT, 'active')
    if (next_active, next_suspended) == (store.is_active, store.is_suspended):
        return False
    if not config()['status_updates_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    budget(user)
    previous_active, previous_suspended = store.is_active, store.is_suspended
    store.is_active, store.is_suspended = next_active, next_suspended
    store.status_revision += 1
    store.save(update_fields=['is_active', 'is_suspended', 'status_revision', 'updated_at'])
    Event.objects.create(store=store, actor=user, source=source, reason=reason, client_reference=nonce, digest=digest,
                         previous_active=previous_active, previous_suspended=previous_suspended,
                         active=next_active, suspended=next_suspended, revision=store.status_revision)
    return True


@transaction.atomic
def change(request, value, expected_revision, client_reference, store_id=None, reason='USER_REQUEST'):
    """Canonical CAS and nonce operation; owners change only active, admins change only suspended."""
    source = 'OWNER' if store_id is None else 'ADMIN'
    user = actor(request, source, lock=True)
    if type(value) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'active' if source == 'OWNER' else 'suspended')
    if type(expected_revision) is not int or expected_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    if source == 'ADMIN' and reason not in ADMIN_REASONS:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'reason')
    if source == 'OWNER':
        reason = 'USER_REQUEST'
    try:
        nonce = uuid.UUID(str(client_reference))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference') from None
    rows = Store.objects.select_related('owner').select_for_update(of=('self',))
    store = rows.filter(owner=user).first() if source == 'OWNER' else rows.filter(pk=identifier(store_id)).first()
    if store is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'storeId')
    if source == 'ADMIN' and store.owner_id == user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    digest = hashlib.sha256(json.dumps([source, store.pk, value, expected_revision, reason], separators=(',', ':')).encode()).hexdigest()
    old = Event.objects.filter(actor=user, client_reference=nonce).first()
    if old:
        if old.digest != digest or old.created_at < cutoff():
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return project(store), False
    if store.status_revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if source == 'OWNER' and value and store.is_suspended:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    changed = record(user, store, source, reason, active=value if source == 'OWNER' else None,
                     suspended=value if source == 'ADMIN' else None, nonce=nonce, digest=digest)
    if not changed:
        raise DomainError(ErrorCode.CONFLICT, 'active' if source == 'OWNER' else 'suspended')
    return project(store), True


@transaction.atomic
def legacy_suspend(request, store_id, suspended):
    """Preserve the legacy catalog-admin permission; serialize and audit without claiming CAS or nonce semantics."""
    user = actor(request, 'LEGACY_ADMIN', lock=True)
    if type(suspended) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'suspended')
    store = Store.objects.select_for_update().filter(pk=identifier(store_id)).first()
    if store is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if store.owner_id == user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    record(user, store, 'LEGACY_ADMIN', 'ADMIN_CORRECTION', suspended=suspended)
    return True


def history(request, store_id=None, first=None, before_id=None):
    """Owner-safe history or a dedicated admin projection; read access remains available with updates disabled."""
    staff = store_id is not None
    user = actor(request, 'ADMIN' if staff else 'OWNER_READ')
    store = Store.objects.select_related('owner').filter(pk=identifier(store_id)).first() if staff else Store.objects.select_related('owner').filter(owner=user).first()
    if store is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'storeId')
    if staff and store.owner_id == user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    size = page_size(first)
    rows = Event.objects.filter(store=store, created_at__gte=cutoff())
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id, 'beforeId'))
    values = list(rows.order_by('-id')[:size+1]); batch = values[:size]
    fields = ('id','source','reason','previous_active','previous_suspended','active','suspended','revision','created_at')
    events = [{**{field: getattr(event, field) for field in fields}, **({'actor_id': event.actor_id} if staff else {})} for event in batch]
    return dict(status=project(store), events=events, has_next_page=len(values)>size, end_id=batch[-1].pk if batch else None)


def prune():
    count = 0
    while True:
        ids = list(Event.objects.filter(created_at__lt=cutoff()).order_by('id').values_list('pk', flat=True)[:500])
        if not ids:
            return count
        deleted, _ = Event.objects.filter(pk__in=ids, created_at__lt=cutoff()).delete()
        count += deleted
