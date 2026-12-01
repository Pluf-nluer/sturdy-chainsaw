# SPDX-License-Identifier: AGPL-3.0-only
"""Celery periodic tasks for the recommendations app.

Task:  refresh_active_users_recommendations
  - Runs every 15 minutes (configured in celery.py beat schedule)
  - Finds users who have new activity events since their last recommendation recompute
  - Recomputes scores and updates RecommendationCache for each of them

This keeps recommendations fresh without requiring on-demand recompute for every request.
"""
import logging
from datetime import timedelta
from django.utils import timezone

logger = logging.getLogger(__name__)

# Import celery app lazily to avoid circular imports at module load time
try:
    from config.celery import app as celery_app
    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False
    celery_app = None


def _make_task(func):
    """Decorator-safe wrapper: register as Celery task only when Celery is available."""
    if CELERY_AVAILABLE and celery_app is not None:
        return celery_app.task(name=f'recommendations.{func.__name__}', bind=False)(func)
    return func


@_make_task
def refresh_active_users_recommendations():
    """Recompute recommendations for users with recent activity (last 24h).

    Runs as a Celery beat periodic task. Failure of one user's recompute
    is logged and skipped — it does not abort the whole batch.
    """
    from apps.accounts.models import User
    from apps.activity.models import ActivityEvent
    from apps.activity.collector import subject as make_subject
    from apps.activity.storage import storage
    from apps.recommendations.models import RecommendationCache, UserBrowsingProfile
    from apps.recommendations.engine import compute_scores

    since = timezone.now() - timedelta(hours=24)
    refreshed = 0
    skipped = 0

    # Find subject_ids that have had activity in the last 24h
    with storage():
        active_subjects = list(
            ActivityEvent.objects.filter(received_at__gte=since)
            .values_list('subject_id', flat=True)
            .distinct()
        )

    if not active_subjects:
        logger.info('recommendations: no active subjects in last 24h, skipping batch')
        return {'refreshed': 0, 'skipped': 0}

    logger.info('recommendations: refreshing %d active subjects', len(active_subjects))

    # Build subject_id -> User lookup so Favorites are included in periodic refresh
    subject_user_map = {}
    active_set = set(active_subjects)
    for u in User.objects.filter(is_active=True).only('id', 'date_joined'):
        sid = make_subject(u)
        if sid in active_set:
            subject_user_map[sid] = u

    for subject_id in active_subjects:
        try:
            scored = compute_scores(subject_id, user=subject_user_map.get(subject_id))
            # Atomic replace
            UserBrowsingProfile.objects.update_or_create(
                subject_id=subject_id,
                defaults={'product_stats': scored},
            )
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
            refreshed += 1
        except Exception as exc:
            logger.warning('recommendations: failed to refresh subject %s: %s', subject_id[:8], exc)
            skipped += 1

    logger.info('recommendations: batch done — refreshed=%d skipped=%d', refreshed, skipped)
    return {'refreshed': refreshed, 'skipped': skipped}


@_make_task
def cleanup_stale_recommendations():
    """Remove recommendation cache rows older than 30 days.

    Should run once daily. Keeps the table small and avoids serving
    very old data if a user becomes inactive for a long time.
    """
    from apps.recommendations.models import RecommendationCache, UserBrowsingProfile
    cutoff = timezone.now() - timedelta(days=30)
    deleted_cache, _ = RecommendationCache.objects.filter(computed_at__lt=cutoff).delete()
    deleted_profile, _ = UserBrowsingProfile.objects.filter(computed_at__lt=cutoff).delete()
    logger.info('recommendations: cleanup — cache=%d profile=%d', deleted_cache, deleted_profile)
    return {'deleted_cache': deleted_cache, 'deleted_profile': deleted_profile}
