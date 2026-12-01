# SPDX-License-Identifier: AGPL-3.0-only
"""Public service layer for the recommendations app.

Responsibilities:
  - refresh(user)  — recompute and persist recommendation cache for one user
  - fetch(user, limit)  — read cached recommendations for one user
  - fetch_for_subject(subject_id, limit) — same but by raw subject hash (for admin use)

All functions that accept a `request` or `user` object derive subject_id via
apps.activity.collector.subject() so that the raw user PK never reaches the
activity database.
"""
from django.utils import timezone
from apps.activity.collector import subject as make_subject
from apps.core.errors import DomainError, ErrorCode
from .engine import compute_scores
from .models import RecommendationCache, UserBrowsingProfile

DEFAULT_LIMIT = 10
MAX_LIMIT = 20


def _clamp_limit(limit):
    if not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'limit')
    return limit


# ── Write path ───────────────────────────────────────────────────────────────

def refresh(user) -> dict:
    """Recompute scores from recent ActivityEvent + Favorites and persist to RecommendationCache.

    Replaces the previous cache for this user atomically (delete + bulk_create).
    Returns a summary dict suitable for returning to the caller.
    """
    subject_id = make_subject(user)
    scored = compute_scores(subject_id, user=user)

    # Persist profile stats snapshot
    UserBrowsingProfile.objects.update_or_create(
        subject_id=subject_id,
        defaults={'product_stats': scored},
    )

    # Atomic replace of the cache rows
    RecommendationCache.objects.filter(subject_id=subject_id).delete()
    if scored:
        RecommendationCache.objects.bulk_create([
            RecommendationCache(
                subject_id=subject_id,
                product_id=item['product_id'],
                score=item['score'],
                view_count=item['view_count'],
                total_viewing_ms=item['total_viewing_ms'],
                reason=item['reason'],
            )
            for item in scored
        ])

    return {
        'refreshed': True,
        'count': len(scored),
        'computedAt': timezone.now().isoformat(),
    }


# ── Read path ────────────────────────────────────────────────────────────────

def fetch(user, limit: int = DEFAULT_LIMIT) -> dict:
    """Return cached recommendations for the authenticated user.

    If no cache exists, triggers a fresh compute on demand.
    """
    limit = _clamp_limit(limit)
    subject_id = make_subject(user)
    return _fetch_by_subject(subject_id, limit, user=user)


def fetch_for_subject(subject_id: str, limit: int = DEFAULT_LIMIT) -> dict:
    """Return cached recommendations by raw subject hash (admin path; no recompute)."""
    limit = _clamp_limit(limit)
    rows = _query_cache(subject_id, limit)
    return _serialize(rows)


def _fetch_by_subject(subject_id: str, limit: int, user=None) -> dict:
    rows = _query_cache(subject_id, limit)
    if not rows and user is not None:
        # Cold start: compute on demand, then read back
        compute_scores_and_cache(user)
        rows = _query_cache(subject_id, limit)
    return _serialize(rows)


def compute_scores_and_cache(user):
    """Thin wrapper used for on-demand cold-start computation."""
    refresh(user)


def _query_cache(subject_id: str, limit: int):
    return list(
        RecommendationCache.objects.filter(subject_id=subject_id)
        .order_by('-score')[:limit]
    )


def _serialize(rows) -> dict:
    return {
        'items': [
            {
                'productId': row.product_id,
                'score': row.score,
                'viewCount': row.view_count,
                'totalViewingMs': row.total_viewing_ms,
                'reason': row.reason,
                'computedAt': row.computed_at.isoformat(),
            }
            for row in rows
        ],
        'count': len(rows),
    }
