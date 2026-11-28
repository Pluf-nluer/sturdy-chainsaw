# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit private comment-author blocking; never hides public seller ratings or notifies peers."""
import hashlib
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from .models import CommentAuthorBlock as Block, ProductComment
from . import services


def config():
    return settings.POLICY['comment_blocking']


def reference(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference') from None


def expired(row):
    return row.expires_at is not None and row.expires_at <= timezone.now()


def project(row):
    return dict(id=row.pk, source_comment_id=row.source_comment_id_snapshot, status=row.status,
        revision=row.revision, author_label=row.target.display_name if row.target.is_active else 'Unavailable account',
        created_at=row.created_at, withdrawn_at=row.withdrawn_at, expires_at=row.expires_at,
        scope='PRODUCT_COMMENTS', is_account_suspension=False)


def lock_users(ids):
    """All writers take participant user rows in PK order before product/comment locks."""
    return {u.pk for u in User.objects.select_for_update().filter(pk__in=ids).order_by('pk')}


def lock_post_participants(actor, product_id, parent_id):
    """Read immutable ownership/author references before taking ordered user locks.

    The writer checks these identities again after locking the product/root. A
    missing public resource still follows the ordinary visibility error path.
    """
    ids = {actor.pk}
    owner_id = ManagedProduct.objects.filter(saleor_id=product_id).values_list('store__owner_id', flat=True).first()
    if owner_id is not None:
        ids.add(owner_id)
    if parent_id is not None:
        parent_author = ProductComment.objects.filter(pk=parent_id, product__saleor_id=product_id,
            parent__isnull=True, status='PUBLISHED', author__is_active=True).values_list('author_id', flat=True).first()
        if parent_author is not None:
            ids.add(parent_author)
    return lock_users(ids)


def require_interaction(actor_id, peer_id):
    """Enforce active preferences even when creation is disabled; do not reveal which side blocked."""
    if actor_id == peer_id:
        return
    # Two exact pair lookups use the conditional unique index without an OR plan.
    if (Block.objects.filter(status='ACTIVE', owner_id=actor_id, target_id=peer_id).exists()
        or Block.objects.filter(status='ACTIVE', owner_id=peer_id, target_id=actor_id).exists()):
        raise DomainError(ErrorCode.COMMENT_INTERACTION_UNAVAILABLE)


def visible_to(request, rows):
    """Only the caller's outbound blocks filter their authenticated public-discussion view."""
    if not request.user.is_authenticated:
        return rows
    user = services.current_user(request)
    targets = Block.objects.filter(owner=user, status='ACTIVE').values('target_id')
    return rows.exclude(author_id__in=targets)


def source_rows():
    return ProductComment.objects.filter(status='PUBLISHED', author__is_active=True).filter(
        Q(parent__isnull=True) | Q(parent__status='PUBLISHED', parent__author__is_active=True))


def budget(owner):
    p = config();now = timezone.now()
    key = hashlib.sha256(f'comment-author-blocks:{owner.pk}'.encode()).hexdigest()
    row, _ = RateBucket.objects.get_or_create(key=key, defaults={'resets_at':now + timedelta(seconds=p['window_seconds'])})
    if row.resets_at <= now:
        row.count = 0;row.resets_at = now + timedelta(seconds=p['window_seconds'])
    if row.count >= p['blocks_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count += 1;row.save(update_fields=['count', 'resets_at'])


@transaction.atomic
def block(info, comment_id, client_reference):
    """Resolve a target only through a currently public product comment, not arbitrary user IDs."""
    user = services.current_user(info.context)
    comment_id = services.identity(comment_id, 'commentId')
    nonce = reference(client_reference)
    preview = source_rows().filter(pk=comment_id).select_related('product').first()
    # Include the author lock for cross-product reply/block serialization.
    lock_users({user.pk, preview.author_id} if preview else {user.pk})
    user = services.current_user(info.context)
    old = Block.objects.select_related('target').filter(owner=user, client_reference=nonce).first()
    if old:
        if expired(old):
            raise DomainError(ErrorCode.COMMENT_BLOCK_EXPIRED)
        if old.source_comment_id_snapshot != comment_id:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return project(old), False
    if not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    services.enabled()
    if preview is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'commentId')
    product = services.visible_product(info, preview.product.saleor_id, lock=True)
    source = source_rows().select_for_update(of=('self',)).filter(pk=comment_id, product=product).first()
    if source is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'commentId')
    if source.author_id != preview.author_id:
        raise DomainError(ErrorCode.CONFLICT, 'commentId')
    if source.author_id == user.pk:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'commentId')
    if Block.objects.filter(owner=user, target_id=source.author_id, status='ACTIVE').exists():
        raise DomainError(ErrorCode.CONFLICT, 'commentId')
    if Block.objects.filter(owner=user, status='ACTIVE').count() >= config()['max_active'] or Block.objects.filter(owner=user).count() >= config()['max_retained']:
        raise DomainError(ErrorCode.COMMENT_BLOCK_LIMIT)
    budget(user)
    row = Block.objects.create(owner=user, target_id=source.author_id, source_comment=source,
        source_comment_id_snapshot=comment_id, client_reference=nonce)
    return project(row), True


@transaction.atomic
def withdraw(request, id, expected_revision):
    """Terminal withdrawal works without posting/creation gates or an upstream call."""
    user = services.current_user(request, lock=True)
    row = Block.objects.select_for_update(of=('self',)).select_related('target').filter(pk=services.identity(id), owner=user).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if expired(row):
        raise DomainError(ErrorCode.COMMENT_BLOCK_EXPIRED)
    if type(expected_revision) is not int or expected_revision < 1:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    if row.status == 'WITHDRAWN':
        if expected_revision not in (1, 2):
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        return project(row), False
    if expected_revision != row.revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    row.status = 'WITHDRAWN';row.revision = 2;row.withdrawn_at = timezone.now()
    row.expires_at = row.withdrawn_at + timedelta(days=config()['withdrawn_retention_days'])
    row.save(update_fields=['status', 'revision', 'withdrawn_at', 'expires_at'])
    return project(row), True


def listing(request, before_id=None, include_withdrawn=False):
    user = services.current_user(request)
    if type(include_withdrawn) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'includeWithdrawn')
    rows = Block.objects.filter(owner=user).select_related('target')
    if include_withdrawn:
        rows = rows.filter(Q(status='ACTIVE') | Q(expires_at__gt=timezone.now()))
    else:
        rows = rows.filter(status='ACTIVE')
    if before_id is not None:
        rows = rows.filter(pk__lt=services.identity(before_id, 'beforeId'))
    size = config()['page_size'];batch = list(rows.order_by('-pk')[:size+1])
    return dict(items=[project(r) for r in batch[:size]], has_next_page=len(batch)>size,
        end_id=batch[min(size, len(batch))-1].pk if batch else None)


def prune():
    """Bounded owner-first cleanup of withdrawn preferences, never active blocks or comments."""
    candidates = list(Block.objects.filter(status='WITHDRAWN', expires_at__lte=timezone.now()).order_by('expires_at')
        .values_list('pk', 'owner_id')[:config()['cleanup_batch_size']])
    count = 0
    for id, owner_id in candidates:
        with transaction.atomic():
            lock_users({owner_id})
            row = Block.objects.select_for_update().filter(pk=id, owner_id=owner_id, status='WITHDRAWN', expires_at__lte=timezone.now()).first()
            if row:
                row.delete();count += 1
    return count
