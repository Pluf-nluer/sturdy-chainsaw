# SPDX-License-Identifier: AGPL-3.0-only
"""Activity-only tables. Subject IDs are scalars, never cross-database relations."""
from django.db import models


class ActivityNamespace(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    value = models.UUIDField()


class ActivityPreference(models.Model):
    subject_id = models.CharField(max_length=64, primary_key=True)
    consent = models.BooleanField(default=False)
    scope = models.CharField(max_length=64, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class ActivityEvent(models.Model):
    subject_id = models.CharField(max_length=64)
    event_id = models.UUIDField()
    type = models.CharField(max_length=32)
    fingerprint = models.CharField(max_length=64)
    view_id = models.UUIDField(null=True)
    target_id = models.CharField(max_length=255, null=True)
    page_key = models.CharField(max_length=100, null=True)
    search_text = models.CharField(max_length=200, null=True)
    duration_ms = models.PositiveIntegerField(null=True)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['subject_id', 'event_id'], name='activity_subject_event_unique')]
        indexes = [models.Index(fields=['subject_id', '-received_at', '-id'], name='activity_owner_history'),
                   models.Index(fields=['received_at'], name='activity_retention')]


class ActivityQuota(models.Model):
    subject_id = models.CharField(max_length=64, primary_key=True)
    minute = models.BigIntegerField()
    count = models.PositiveIntegerField(default=0)
