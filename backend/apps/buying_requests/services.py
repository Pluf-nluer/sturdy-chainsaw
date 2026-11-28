# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit intent publishing and owner-scoped proposals; never collect activity."""
import hashlib
import unicodedata
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store
from .models import BuyingRequest, SellerProposal


def actor(request, lock=False):
    """Resolve the active session identity; client-supplied actor/store IDs are absent."""
    user = require_user(request)
    rows = User.objects.select_for_update() if lock else User.objects
    user = rows.get(pk=user.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if not settings.POLICY['buying_requests']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def text(value, field, maximum):
    """Normalize plain text without fetching links or accepting control/surrogate characters."""
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    if not value or len(value) > maximum or any(unicodedata.category(c) in ('Cc', 'Cs') and c not in '\n\t' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    if field == 'title' and any(c in value for c in '\n\t'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return value


def budget(user):
    """User row lock serializes the fixed-window budget; failed operations roll it back."""
    config = settings.POLICY['buying_requests']
    now = timezone.now()
    key = hashlib.sha256(f'buying-requests:{user.pk}'.encode()).hexdigest()
    row, _ = RateBucket.objects.get_or_create(key=key, defaults={'resets_at': now + timedelta(seconds=config['window_seconds'])})
    if row.resets_at <= now:
        row.count = 0
        row.resets_at = now + timedelta(seconds=config['window_seconds'])
    if row.count >= config['posts_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count += 1
    row.save(update_fields=['count', 'resets_at'])


def moderation_projection(row):
    """Expose visibility decisions without moderator identity or private report references."""
    return dict(is_hidden=row.is_hidden, moderation_revision=row.moderation_revision, moderation_reason=row.moderation_reason)


def post_projection(row):
    """Publish content without owner ID, email, retry reference or response counts."""
    return dict(**moderation_projection(row), id=row.pk, title=row.title, body=row.body, status=row.status,
                revision=row.revision, created_at=row.created_at, updated_at=row.updated_at)


def proposal_projection(row):
    """A withdrawn proposal exposes only its status, never its original message."""
    return dict(**moderation_projection(row), id=row.pk, request_id=row.request_id, store_id=row.store_id,
                body=row.body if row.status == 'ACTIVE' else None, status=row.status,
                revision=row.revision, created_at=row.created_at, updated_at=row.updated_at)


def page(rows, first=None, before_id=None, project=post_projection):
    config = settings.POLICY['buying_requests']
    size = config['page_size'] if first is None else first
    if type(size) is not int or not 1 <= size <= config['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id, 'beforeId'))
    batch = list(rows.order_by('-pk')[:size + 1])
    return dict(items=[project(row) for row in batch[:size]], has_next_page=len(batch) > size,
                end_id=batch[min(size, len(batch)) - 1].pk if batch else None)


def list_posts(request, mine=False, **values):
    actor_user = actor(request)
    rows = BuyingRequest.objects.filter(owner=actor_user) if mine else BuyingRequest.objects.filter(status='OPEN', is_hidden=False, owner__is_active=True)
    return page(rows, **values)


def get_post(request, id):
    user = actor(request)
    row = BuyingRequest.objects.filter(pk=identifier(id)).first()
    if row is None or (row.owner_id != user.pk and (row.status != 'OPEN' or row.is_hidden or not row.owner.is_active)):
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    return post_projection(row)


def list_proposals(request, request_id=None, mine=False, **values):
    user = actor(request)
    if mine:
        rows = SellerProposal.objects.filter(store__owner=user)
    else:
        post = BuyingRequest.objects.filter(pk=identifier(request_id, 'requestId'), owner=user).first()
        if post is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'requestId')
        # Hide active offers from stores that cannot currently participate. Preserve withdrawn tombstones.
        from django.db.models import Q
        rows = post.proposals.filter(Q(status='WITHDRAWN') | Q(is_hidden=False, store__is_active=True, store__is_suspended=False, store__owner__is_active=True, store__owner__role='SELLER'))
    return page(rows, project=proposal_projection, **values)


@transaction.atomic
def publish(request, title, body, client_reference):
    """Replay the same immutable post without spending quota or reopening a closed post."""
    user = actor(request, lock=True)
    if user.role != 'CUSTOMER':
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    config = settings.POLICY['buying_requests']
    title = text(title, 'title', config['title_max_length'])
    body = text(body, 'body', config['body_max_length'])
    try:
        reference = uuid.UUID(str(client_reference))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference') from None
    row = BuyingRequest.objects.filter(owner=user, client_reference=reference).first()
    if row:
        if (row.title, row.body) != (title, body):
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return post_projection(row), False
    if BuyingRequest.objects.filter(owner=user, status='OPEN').count() >= config['max_open_posts']:
        raise DomainError(ErrorCode.BUYING_REQUEST_LIMIT)
    budget(user)
    row = BuyingRequest.objects.create(owner=user, title=title, body=body, client_reference=reference)
    return post_projection(row), True


@transaction.atomic
def close(request, id, expected_revision):
    """Owner-only terminal transition, serialized with proposals on the post row."""
    user = actor(request, lock=True)
    row = BuyingRequest.objects.select_for_update().filter(pk=identifier(id), owner=user).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    revision(row, expected_revision)
    changed = row.status != 'CLOSED'
    if changed:
        row.status = 'CLOSED'
        row.revision += 1
        row.save(update_fields=['status', 'revision', 'updated_at'])
    return post_projection(row), changed


def revision(row, expected):
    if type(expected) is not int or expected < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    if row.revision != expected:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')


@transaction.atomic
def propose(request, request_id, body):
    """One offer per store/post; repeat identical payload returns current state, including withdrawal."""
    user = actor(request, lock=True)
    if user.role != 'SELLER':
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    # Lock order: actor, post, store; close and withdrawal also lock the post first.
    post = BuyingRequest.objects.select_for_update().filter(pk=identifier(request_id, 'requestId')).first()
    store = Store.objects.select_for_update().filter(owner=user).first()
    if store is None:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    body = text(body, 'body', settings.POLICY['buying_requests']['body_max_length'])
    existing = SellerProposal.objects.filter(request=post, store=store).first() if post else None
    if existing:
        if existing.body != body:
            raise DomainError(ErrorCode.CONFLICT, 'body')
        return proposal_projection(existing), False
    if post is None or post.status != 'OPEN' or post.is_hidden or not post.owner.is_active:
        raise DomainError(ErrorCode.NOT_FOUND, 'requestId')
    if post.owner_id == user.pk or not store.is_active or store.is_suspended:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    budget(user)
    row = SellerProposal.objects.create(request=post, store=store, body=body)
    return proposal_projection(row), True


@transaction.atomic
def withdraw(request, id, expected_revision):
    """A store owner can withdraw even while paused/suspended or after post closure."""
    user = actor(request, lock=True)
    row = SellerProposal.objects.filter(pk=identifier(id), store__owner=user).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    BuyingRequest.objects.select_for_update().get(pk=row.request_id)
    row = SellerProposal.objects.select_for_update().get(pk=row.pk)
    revision(row, expected_revision)
    changed = row.status != 'WITHDRAWN'
    if changed:
        row.status = 'WITHDRAWN'
        row.revision += 1
        row.save(update_fields=['status', 'revision', 'updated_at'])
    return proposal_projection(row), changed
