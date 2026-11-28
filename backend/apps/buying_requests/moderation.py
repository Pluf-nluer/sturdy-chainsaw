# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit source visibility decisions, separate from report findings and owner lifecycle."""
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
from apps.core.errors import DomainError, ErrorCode
from .models import BuyingRequest, SellerProposal, BuyingMessageModerationEvent as Event
from . import services

REASONS = {True: ('SPAM', 'ABUSE', 'FRAUD', 'PERSONAL_DATA', 'OTHER'),
           False: ('NO_VIOLATION', 'APPEAL_ACCEPTED', 'OTHER')}


def config():
    return settings.POLICY['buying_requests']


def actor(request, lock=False):
    """Recheck active admin and dedicated source-moderation permission, independently of message intake."""
    current = require_user(request)
    user = (User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if user.role != 'ADMIN' or not user.has_perm('buying_requests.moderate_buying_messages'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['moderation_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def cutoff():
    return timezone.now() - timedelta(days=config()['moderation_retention_days'])


def state(row, kind):
    """Never return a source body, participant identity or private report reference from a moderation action."""
    return dict(id=row.pk, kind=kind, status=row.status, **services.moderation_projection(row))


def bound(user, kind, source_id, lock=False):
    """Resolve public post directly, or private proposal only through a retained, consented report.

    Source locks follow actor, post, store, proposal. Private scope is rechecked
    on every read/write/retry; permissions never grant inbox browsing.
    """
    if kind == 'BUYING_REQUEST':
        rows = BuyingRequest.objects.select_for_update() if lock else BuyingRequest.objects
        row = rows.filter(pk=identifier(source_id)).first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        if row.owner_id == user.pk:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        return row
    from apps.moderation import services as reports
    if not user.has_perm('moderation.review_violation_reports') or not user.has_perm('moderation.review_proposal_reports'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    rows = reports.review_scope(user).filter(target_kind='SELLER_PROPOSAL')
    if lock:
        rows = rows.select_for_update()
    report = rows.filter(pk=identifier(source_id, 'reportId')).first()
    if report is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'reportId')
    proposal_id = identifier(report.target_reference, 'reportId')
    source = SellerProposal.objects.filter(pk=proposal_id, request__owner_id=report.reporter_id).values('request_id', 'store_id').first()
    if source is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'reportId')
    posts = BuyingRequest.objects.select_for_update() if lock else BuyingRequest.objects
    post = posts.filter(pk=source['request_id'], owner_id=report.reporter_id).first()
    from apps.stores.models import Store
    stores = Store.objects.select_for_update() if lock else Store.objects
    store = stores.filter(pk=source['store_id'], owner_id=report.subject_id).first()
    proposals = SellerProposal.objects.select_for_update() if lock else SellerProposal.objects
    row = proposals.filter(pk=proposal_id, request=post, store=store).first() if post and store else None
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'reportId')
    context = report.source_context
    if row.status != 'ACTIVE' or context.get('sharing_consent') is not True or context.get('source_revision') != row.revision or context.get('body') != row.body:
        raise DomainError(ErrorCode.CONFLICT, 'reportId')
    return row


def listing(request, first=None, before_id=None, hidden=None):
    """Bounded public-post administration; private proposals have no global queue or direct ID selector."""
    user = actor(request)
    rows = BuyingRequest.objects.exclude(owner=user)
    if hidden is not None:
        if type(hidden) is not bool:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'hidden')
        rows = rows.filter(is_hidden=hidden)
    return services.page(rows, first, before_id)


def history(request, kind, id, first=None, before_id=None):
    user = actor(request)
    row = bound(user, kind, id)
    rows = Event.objects.filter(kind=kind, target_id=row.pk, created_at__gte=cutoff())
    page = services.page(rows, first, before_id, project=lambda event: event)
    return dict(target=state(row, kind), **page)


def budget(user):
    """Independent admin budget using the configured message fixed-window bounds; only committed decisions count."""
    now = timezone.now()
    key = hashlib.sha256(f'buying-moderation:{user.pk}'.encode()).hexdigest()
    row, _ = RateBucket.objects.get_or_create(key=key, defaults={'resets_at': now + timedelta(seconds=config()['window_seconds'])})
    if row.resets_at <= now:
        row.count, row.resets_at = 0, now + timedelta(seconds=config()['window_seconds'])
    if row.count >= config()['posts_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count += 1
    row.save(update_fields=['count', 'resets_at'])


@transaction.atomic
def decide(request, kind, id, expected_moderation_revision, hidden, reason, client_reference):
    """Commit visibility, nonce, admin budget and minimal audit together; never change message text or owner status."""
    user = actor(request, lock=True)
    if kind not in ('BUYING_REQUEST', 'SELLER_PROPOSAL'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'kind')
    if type(expected_moderation_revision) is not int or expected_moderation_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedModerationRevision')
    if type(hidden) is not bool or reason not in REASONS[hidden]:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'hidden' if type(hidden) is not bool else 'reason')
    try:
        nonce = uuid.UUID(str(client_reference))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference') from None
    source_id = identifier(id, 'reportId' if kind == 'SELLER_PROPOSAL' else 'id')
    row = bound(user, kind, source_id, lock=True)
    digest = hashlib.sha256(json.dumps([kind, source_id, expected_moderation_revision, hidden, reason], separators=(',', ':')).encode()).hexdigest()
    old = Event.objects.filter(actor=user, client_reference=nonce).first()
    if old:
        if old.digest != digest or old.created_at < cutoff():
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return state(row, kind), False
    if row.moderation_revision != expected_moderation_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedModerationRevision')
    if row.is_hidden == hidden:
        raise DomainError(ErrorCode.CONFLICT, 'hidden')
    budget(user)
    previous = row.is_hidden
    row.is_hidden, row.moderation_reason = hidden, reason
    row.moderation_revision += 1
    row.save(update_fields=['is_hidden', 'moderation_revision', 'moderation_reason', 'updated_at'])
    Event.objects.create(actor=user, kind=kind, target_id=row.pk, report_reference=source_id if kind == 'SELLER_PROPOSAL' else None,
                         client_reference=nonce, digest=digest, previous_hidden=previous, hidden=hidden, reason=reason, revision=row.moderation_revision)
    return state(row, kind), True


def prune():
    """Remove expired minimal audit/nonce rows in bounded batches, leaving current source visibility untouched."""
    count = 0
    while True:
        ids = list(Event.objects.filter(created_at__lt=cutoff()).order_by('id').values_list('pk', flat=True)[:500])
        if not ids:
            return count
        deleted, _ = Event.objects.filter(pk__in=ids, created_at__lt=cutoff()).delete()
        count += deleted
