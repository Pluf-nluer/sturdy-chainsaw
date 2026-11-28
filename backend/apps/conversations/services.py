# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-bound product discussion, independent of ratings, chat and activity tracking."""
import hashlib
import unicodedata
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.catalog.models import ManagedProduct
from apps.catalog.schema import CatalogQuery, page_size
from apps.core.errors import DomainError, ErrorCode
from .models import ProductComment, CommentModerationEvent

MODERATION_REASONS = ('SPAM', 'ABUSE', 'OFF_TOPIC', 'PERSONAL_DATA', 'OTHER')


def enabled():
    if not settings.POLICY['comments']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def identity(value, field='id'):
    value = str(value)
    if len(value) > 19 or not value.isascii() or not value.isdigit() or not 0 < int(value) <= 9223372036854775807:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return int(value)


def product_reference(value):
    if not value or len(value) > 255:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'productId')
    return value


def current_user(request, lock=False):
    actor = require_user(request)
    rows = User.objects.select_for_update() if lock else User.objects
    actor = rows.get(pk=actor.pk)
    if not actor.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    return actor


def moderator(request):
    actor = current_user(request)
    if actor.role != 'ADMIN' or not actor.has_perm('conversations.moderate_product_comments'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return actor


def visible_product(info, product_id, lock=False):
    """Require authoritative ownership and current anonymous Saleor visibility."""
    rows = ManagedProduct.objects.select_related('store__owner')
    if lock:
        rows = rows.select_for_update(of=('self',))
    row = rows.filter(
        saleor_id=product_reference(product_id), sync_status='READY', desired_published=True,
        store__is_active=True, store__is_suspended=False, store__owner__is_active=True).first()
    if row is None:
        raise DomainError(ErrorCode.COMMENT_PRODUCT_UNAVAILABLE, 'productId')
    upstream = CatalogQuery.resolve_product(None, info, id=product_id)
    if upstream is None:
        raise DomainError(ErrorCode.COMMENT_PRODUCT_UNAVAILABLE, 'productId')
    if upstream.get('id') != product_id:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return row


def normalized_body(value):
    """Bound raw input before NFC/line-ending normalization; no HTML rendering."""
    maximum = settings.POLICY['comments']['body_max_length']
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'body')
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    if not value or len(value) > maximum or any(unicodedata.category(char) == 'Cc' and char not in '\n\t' for char in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'body')
    return value


def public_root(product, parent_id, lock=False):
    rows = ProductComment.objects.select_for_update(of=('self',)) if lock else ProductComment.objects
    root = rows.filter(pk=identity(parent_id, 'parentId'), product=product, parent__isnull=True,
                       status='PUBLISHED', author__is_active=True).first()
    if root is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'parentId')
    return root


def post_budget(actor):
    """Called under the author's row lock; only committed new posts consume budget."""
    config = settings.POLICY['comments']
    now = timezone.now()
    key = hashlib.sha256(f'product-comments:{actor.pk}'.encode()).hexdigest()
    bucket, _ = RateBucket.objects.get_or_create(key=key, defaults={'resets_at': now + timedelta(seconds=config['window_seconds'])})
    if bucket.resets_at <= now:
        bucket.count = 0
        bucket.resets_at = now + timedelta(seconds=config['window_seconds'])
    if bucket.count >= config['posts_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    bucket.count += 1
    bucket.save(update_fields=['count', 'resets_at'])


@transaction.atomic
def post(info, product_id, body, client_reference, parent_id=None):
    """Persist a root or an owned seller reply; repeat identities cannot duplicate it."""
    enabled()
    actor = current_user(info.context)
    body = normalized_body(body)
    product_id = product_reference(product_id)
    parent_key = identity(parent_id, 'parentId') if parent_id is not None else None
    from . import blocking
    participants = blocking.lock_post_participants(actor, product_id, parent_key)
    actor = current_user(info.context)
    existing = ProductComment.objects.select_for_update(of=('self',)).select_related('product', 'author').filter(
        author=actor, client_reference=client_reference).first()
    if existing:
        if existing.status == 'DELETED':
            raise DomainError(ErrorCode.COMMENT_REMOVED, 'clientReference')
        if existing.product.saleor_id != product_id or existing.parent_id != parent_key or existing.body != body:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return existing, False
    post_budget(actor)
    product = visible_product(info, product_id, lock=True)
    if product.store.owner_id not in participants:
        raise DomainError(ErrorCode.CONFLICT, 'productId')
    blocking.require_interaction(actor.pk, product.store.owner_id)
    parent = None
    if parent_key is not None:
        from apps.catalog.management import platform_admin
        if product.store.owner_id != actor.pk or actor.role != 'SELLER' and not platform_admin(actor):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        parent = public_root(product, parent_key, lock=True)
        if parent.author_id not in participants:
            raise DomainError(ErrorCode.CONFLICT, 'parentId')
        blocking.require_interaction(actor.pk, parent.author_id)
    row = ProductComment.objects.create(product=product, author=actor, parent=parent, body=body,
        client_reference=client_reference, status='PENDING' if settings.POLICY['comments']['moderation_required'] else 'PUBLISHED')
    return row, True


def project(row):
    """Public and owner-safe projection; never expose identities, retry keys or reasons."""
    return dict(id=row.pk, product_id=row.product.saleor_id, parent_id=row.parent_id,
                body=row.body if row.status != 'DELETED' else None,
                author_label=row.author.display_name if row.author.is_active else 'Unavailable account',
                seller_reply=row.parent_id is not None, status=row.status, revision=row.revision,
                created_at=row.created_at, updated_at=row.updated_at)


def page(rows, first, direction='before', cursor=None):
    size = page_size(first)
    if cursor is not None:
        rows = rows.filter(**{'id__gt' if direction == 'after' else 'id__lt': identity(cursor, 'afterId' if direction == 'after' else 'beforeId')})
    batch = list(rows.order_by('id' if direction == 'after' else '-id')[:size + 1])
    return batch[:size], len(batch) > size


@transaction.atomic
def remove(request, id, expected_revision):
    """Redact the caller's comment locally, even if posting is disabled or Saleor is down."""
    actor = current_user(request, lock=True)
    row = ProductComment.objects.select_for_update(of=('self',)).select_related('product', 'author').filter(pk=identity(id), author=actor).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    return transition(row, actor, 'DELETED', expected_revision, 'AUTHOR_REMOVAL')


def check_revision(row, expected_revision):
    """Reject stale decisions before any upstream visibility request."""
    if expected_revision < 1:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    if row.revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')


def transition(row, actor, status, expected_revision, reason):
    """Apply one revision-checked decision inside the caller's transaction."""
    check_revision(row, expected_revision)
    if row.status == status:
        return row, False
    if row.status == 'DELETED':
        raise DomainError(ErrorCode.COMMENT_REMOVED, 'id')
    previous = row.status
    row.status = status
    row.revision += 1
    if status == 'DELETED':
        row.body = ''
    row.save(update_fields=['status', 'revision', 'body', 'updated_at'])
    CommentModerationEvent.objects.create(comment=row, actor=actor, previous_status=previous,
                                         status=status, revision=row.revision, reason=reason)
    return row, True


@transaction.atomic
def moderate(info, id, status, expected_revision, reason):
    actor = moderator(info.context)
    if status not in ('PUBLISHED', 'HIDDEN', 'DELETED'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
    if reason not in (('APPROVED',) if status == 'PUBLISHED' else MODERATION_REASONS):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'reason')
    comment_id = identity(id)
    if status == 'PUBLISHED':
        enabled()
        # Keep product -> comment lock order consistent with seller replies.
        # A preliminary revision check avoids remote work for already stale input.
        preview = ProductComment.objects.select_related('product').filter(pk=comment_id).first()
        if preview is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        check_revision(preview, expected_revision)
        if preview.status == 'DELETED':
            raise DomainError(ErrorCode.COMMENT_REMOVED, 'id')
        visible_product(info, preview.product.saleor_id, lock=True)
    row = ProductComment.objects.select_for_update(of=('self',)).select_related('product', 'author', 'parent__author').filter(pk=comment_id).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    check_revision(row, expected_revision)
    if status == 'PUBLISHED':
        enabled()
        if row.status == 'DELETED':
            raise DomainError(ErrorCode.COMMENT_REMOVED, 'id')
        if not row.author.is_active:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
        if row.parent_id and (row.parent.status != 'PUBLISHED' or not row.parent.author.is_active):
            raise DomainError(ErrorCode.NOT_FOUND, 'parentId')
    return transition(row, actor, status, expected_revision, reason)
