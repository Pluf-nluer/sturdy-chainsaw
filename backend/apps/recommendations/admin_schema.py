# SPDX-License-Identifier: AGPL-3.0-only
"""Admin-facing GraphQL extension: view any user's browsing activity and recommendations.

Adds to AccountAdministrationQuery (in accounts.administration):
  adminUserActivity(userId, type, first, beforeId)
  adminUserRecommendations(userId, limit)

Both require role=ADMIN and accounts.view_platform_accounts permission.
subject_id is derived via collector.subject() so the raw user PK never reaches
the activity database, and subject_id is never returned in responses.
"""
import graphene
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from apps.core.errors import DomainError, ErrorCode
from apps.accounts.models import User
from apps.activity.contract import TYPES


# ── GraphQL types ─────────────────────────────────────────────────────────────

class AdminActivityEventType(graphene.ObjectType):
    """Projected activity row for admin inspection; subject_id is intentionally absent."""
    id = graphene.ID(required=True)
    event_id = graphene.String(required=True)
    type = graphene.String(required=True)
    target_id = graphene.String()       # product / article ID
    page_key = graphene.String()
    search_text = graphene.String()
    duration_ms = graphene.Int()
    occurred_at = graphene.DateTime(required=True)
    received_at = graphene.DateTime(required=True)


class AdminActivityPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(AdminActivityEventType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AdminRecommendationItem(graphene.ObjectType):
    product_id = graphene.String(required=True)
    score = graphene.Float(required=True)
    view_count = graphene.Int(required=True)
    total_viewing_ms = graphene.Int(required=True)
    reason = graphene.String(required=True)
    computed_at = graphene.String(required=True)


class AdminRecommendationPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(AdminRecommendationItem), required=True)
    count = graphene.Int(required=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _resolve_target(user_id: str) -> User:
    """Validate user_id and return the User object; raise DomainError if not found."""
    from apps.accounts.administration import identifier
    target_id = identifier(user_id, 'userId')
    target = User.objects.filter(pk=target_id).first()
    if target is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'userId')
    return target


# ── Query resolvers (mixed into AccountAdministrationQuery) ───────────────────

def resolve_admin_user_activity(root, info, user_id, type=None, first=None, before_id=None):
    """Admin: paginated activity event log for a given user."""
    from apps.accounts.administration import administrator, identifier
    administrator(info.context)  # re-reads actor from DB; raises if not ADMIN

    from apps.activity.collector import subject as make_subject
    from apps.activity.storage import storage
    from apps.activity.models import ActivityEvent

    target = _resolve_target(user_id)
    subject_id = make_subject(target)

    if type is not None and type not in TYPES:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'type')

    policy = settings.POLICY['activity']
    size = int(first) if first is not None else policy['page_size']
    if not 1 <= size <= 100:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')

    cutoff = timezone.now() - timedelta(days=policy['retention_days'])

    with storage():
        rows_qs = ActivityEvent.objects.filter(
            subject_id=subject_id,
            received_at__gte=cutoff,
        )
        if type is not None:
            rows_qs = rows_qs.filter(type=type)
        if before_id is not None:
            rows_qs = rows_qs.filter(id__lt=identifier(before_id, 'beforeId'))

        batch = list(rows_qs.order_by('-id')[:size + 1])

    items = [
        AdminActivityEventType(
            id=row.pk,
            event_id=str(row.event_id),
            type=row.type,
            target_id=row.target_id,
            page_key=row.page_key,
            search_text=row.search_text,
            duration_ms=row.duration_ms,
            occurred_at=row.occurred_at,
            received_at=row.received_at,
        )
        for row in batch[:size]
    ]
    end = batch[min(size, len(batch)) - 1].pk if batch else None
    return AdminActivityPage(items=items, has_next_page=len(batch) > size, end_id=end)


def resolve_admin_user_recommendations(root, info, user_id, limit=10):
    """Admin: view the cached recommendation list for a given user."""
    from apps.accounts.administration import administrator
    administrator(info.context)

    from apps.activity.collector import subject as make_subject
    from apps.recommendations.services import fetch_for_subject

    target = _resolve_target(user_id)
    subject_id = make_subject(target)

    if not 1 <= limit <= 20:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'limit')

    data = fetch_for_subject(subject_id, limit=limit)
    items = [
        AdminRecommendationItem(
            product_id=i['productId'],
            score=i['score'],
            view_count=i['viewCount'],
            total_viewing_ms=i['totalViewingMs'],
            reason=i['reason'],
            computed_at=i['computedAt'],
        )
        for i in data['items']
    ]
    return AdminRecommendationPage(items=items, count=data['count'])
