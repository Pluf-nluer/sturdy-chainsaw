# SPDX-License-Identifier: AGPL-3.0-only
"""Private, user-submitted cases with separate revisioned human decisions."""
from django.conf import settings
from django.db import models


class ViolationReport(models.Model):
    """Immutable allegation; target references are not proof of a violation."""

    class Kind(models.TextChoices):
        PRODUCT = 'PRODUCT', 'Product'
        COMMENT = 'COMMENT', 'Public comment'
        PRODUCT_REVIEW = 'PRODUCT_REVIEW', 'Purchase-confirmed product review'
        PRODUCT_REPLY = 'PRODUCT_REPLY', 'Seller response to a product review'
        STORE = 'STORE', 'Store and seller conduct'
        USER = 'USER', 'User conduct from a public source'
        CERTIFICATE = 'CERTIFICATE', 'Owner-shared grading certificate allegation'
        BUYING_REQUEST = 'BUYING_REQUEST', 'Public buying request'
        SELLER_PROPOSAL = 'SELLER_PROPOSAL', 'Recipient-shared private seller proposal'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        IN_REVIEW = 'IN_REVIEW', 'In review'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        DISMISSED = 'DISMISSED', 'Dismissed'

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='violation_reports')
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='received_violation_reports')
    client_reference = models.UUIDField()
    source_actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.SET_NULL,null=True,blank=True,related_name='source_violation_reports')
    source_context = models.JSONField(default=dict)
    private_expires_at = models.DateTimeField(null=True,blank=True,db_index=True)
    target_kind = models.CharField(max_length=16, choices=Kind.choices)
    target_reference = models.CharField(max_length=255)
    reason = models.CharField(max_length=20)
    details = models.TextField(max_length=5000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    revision = models.PositiveIntegerField(default=1)
    decision_reason = models.CharField(max_length=24, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('review_violation_reports', 'Read private reports and record moderation decisions'),
                       ('review_certificate_reports', 'Read and review owner-shared private certificate reports'),
                       ('review_proposal_reports', 'Read and review recipient-shared private proposal reports')]
        constraints = [
            models.UniqueConstraint(fields=['reporter', 'client_reference'], name='report_reporter_retry_unique'),
            models.CheckConstraint(condition=models.Q(revision__gt=0), name='report_revision_positive'),
            models.CheckConstraint(condition=models.Q(target_kind__in=['PRODUCT', 'COMMENT', 'STORE', 'USER', 'CERTIFICATE', 'BUYING_REQUEST', 'SELLER_PROPOSAL', 'PRODUCT_REVIEW', 'PRODUCT_REPLY']), name='report_kind_valid'),
            models.CheckConstraint(condition=models.Q(status__in=['OPEN', 'IN_REVIEW', 'CONFIRMED', 'DISMISSED']), name='report_status_valid'),
            models.CheckConstraint(condition=(models.Q(target_kind__in=['CERTIFICATE','SELLER_PROPOSAL'],private_expires_at__isnull=False) | (~models.Q(target_kind__in=['CERTIFICATE','SELLER_PROPOSAL']) & models.Q(private_expires_at__isnull=True))),name='report_private_expiry'),
        ]
        indexes = [models.Index(fields=['reporter', '-id'], name='report_owner_page'),
                   models.Index(fields=['status', '-id'], name='report_review_page'),
                   models.Index(fields=['created_at'], name='report_retention')]


class ReportDecision(models.Model):
    """Atomic decision history, deleted with its case at the retention deadline."""

    report = models.ForeignKey(ViolationReport, on_delete=models.CASCADE, related_name='decisions')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='report_decisions')
    previous_status = models.CharField(max_length=12)
    status = models.CharField(max_length=12)
    reason = models.CharField(max_length=24)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['report', 'revision'], name='report_decision_revision_unique')]
        indexes = [models.Index(fields=['report', '-id'], name='report_decision_page')]
