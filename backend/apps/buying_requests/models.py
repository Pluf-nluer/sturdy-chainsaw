# SPDX-License-Identifier: AGPL-3.0-only
"""Buying intent and private seller proposals, independent of orders and payments."""
import uuid
from django.conf import settings
from django.db import models


class ModeratedMessage(models.Model):
    """Independent visibility state; moderation never reopens or rewrites an owner's immutable message."""
    is_hidden = models.BooleanField(default=False)
    moderation_revision = models.PositiveIntegerField(default=0)
    moderation_reason = models.CharField(max_length=24, blank=True)

    class Meta:
        abstract = True


class BuyingRequest(ModeratedMessage):
    """Immutable public post; closing is terminal and preserves retry references."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    client_reference = models.UUIDField(default=uuid.uuid4)
    title = models.CharField(max_length=180)
    body = models.TextField()
    status = models.CharField(max_length=10, default='OPEN', choices=[('OPEN', 'Open'), ('CLOSED', 'Closed')])
    revision = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('moderate_buying_messages', 'Hide and restore buying messages with independent audit')]
        constraints = [
            models.UniqueConstraint(fields=['owner', 'client_reference'], name='buy_request_owner_reference'),
            models.CheckConstraint(condition=models.Q(status__in=['OPEN', 'CLOSED']), name='buy_request_valid_status'),
        ]
        indexes = [models.Index(fields=['status', '-id'], name='buy_request_public_page')]


class SellerProposal(ModeratedMessage):
    """One immutable proposal per store/post; withdrawal never deletes retry identity."""
    request = models.ForeignKey(BuyingRequest, on_delete=models.CASCADE, related_name='proposals')
    store = models.ForeignKey('stores.Store', on_delete=models.PROTECT)
    body = models.TextField()
    status = models.CharField(max_length=12, default='ACTIVE', choices=[('ACTIVE', 'Active'), ('WITHDRAWN', 'Withdrawn')])
    revision = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['request', 'store'], name='buy_proposal_store_request'),
            models.CheckConstraint(condition=models.Q(status__in=['ACTIVE', 'WITHDRAWN']), name='buy_proposal_valid_status'),
        ]


class BuyingMessageModerationEvent(models.Model):
    """Bounded audit without message text, contact data or a copy of private report evidence.

    Numeric source references intentionally survive source deletion until audit
    cleanup. They are never exposed without rechecking the source/report scope.
    """
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    kind = models.CharField(max_length=16)
    target_id = models.PositiveBigIntegerField()
    report_reference = models.PositiveBigIntegerField(null=True, blank=True)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    previous_hidden = models.BooleanField()
    hidden = models.BooleanField()
    reason = models.CharField(max_length=24)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['actor', 'client_reference'], name='buy_moderation_actor_nonce'),
            models.UniqueConstraint(fields=['kind', 'target_id', 'revision'], name='buy_moderation_source_revision'),
            models.CheckConstraint(condition=models.Q(revision__gt=0, target_id__gt=0), name='buy_moderation_positive_ids'),
            models.CheckConstraint(condition=(models.Q(kind='BUYING_REQUEST', report_reference__isnull=True) | models.Q(kind='SELLER_PROPOSAL', report_reference__gt=0, report_reference__isnull=False)), name='buy_moderation_source_valid'),
            models.CheckConstraint(condition=~models.Q(previous_hidden=models.F('hidden')), name='buy_moderation_changed'),
        ]
        indexes = [models.Index(fields=['kind', 'target_id', '-id'], name='buy_moderation_history'),
                   models.Index(fields=['created_at'], name='buy_moderation_retention')]
