# SPDX-License-Identifier: AGPL-3.0-only
"""Personalization recommendation tables.

RecommendationCache  — scored product list per subject, refreshed by the engine.
UserBrowsingProfile  — aggregated per-product stats derived from ActivityEvent rows.

subject_id is the SHA-256 hash produced by apps.activity.collector.subject(),
never the raw user primary key.
"""
from django.db import models


class UserBrowsingProfile(models.Model):
    """Per-user aggregated product interest derived from activity events.

    Recomputed periodically; not a source of truth — always derived from ActivityEvent.
    """
    subject_id = models.CharField(max_length=64, primary_key=True)
    # JSON list of {product_id, view_count, total_ms, last_seen_iso}
    product_stats = models.JSONField(default=list)
    # ISO timestamp of when this profile was last computed
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Browsing Profile'


class RecommendationCache(models.Model):
    """Ranked recommendation output for one subject.

    One row per (subject_id, product_id). Replaced wholesale on each recompute.
    """
    subject_id = models.CharField(max_length=64, db_index=True)
    product_id = models.CharField(max_length=255)
    score = models.FloatField()
    view_count = models.PositiveIntegerField(default=0)
    total_viewing_ms = models.PositiveBigIntegerField(default=0)
    # human-readable signal label: 'repeat_view', 'long_view', 'recent_view', 'search_related'
    reason = models.CharField(max_length=64, default='viewed')
    computed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('subject_id', 'product_id')]
        indexes = [
            models.Index(fields=['subject_id', '-score'], name='rec_subject_score'),
        ]
        ordering = ['-score']
        verbose_name = 'Recommendation Cache'
