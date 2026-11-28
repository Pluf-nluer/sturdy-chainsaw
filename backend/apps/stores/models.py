# SPDX-License-Identifier: AGPL-3.0-only
"""Seller onboarding evidence and explicit moderation decisions."""
from django.conf import settings
from django.db import models


class SellerApplication(models.Model):
    """Owner-submitted application, reviewed only by a dedicated Django permission."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending review'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        NEEDS_INFO = 'NEEDS_INFO', 'More information required'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='seller_application')
    store_name = models.CharField(max_length=150)
    legal_name = models.CharField(max_length=150)
    business_registration = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=2, blank=True)
    description = models.TextField(blank=True)
    evidence_reference = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    decision_reason = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)
    submission_version = models.PositiveIntegerField(default=1)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='reviewed_seller_applications')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('review_sellerapplication', 'Review seller applications')]
        constraints = [models.CheckConstraint(condition=models.Q(revision__gt=0, submission_version__gt=0, submission_version__lte=models.F('revision')), name='seller_application_versions_valid')]


class SellerApplicationEvent(models.Model):
    """Version-bound owner-visible decision history without copies of legal declarations or evidence."""
    application = models.ForeignKey(SellerApplication, on_delete=models.CASCADE, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField(null=True, blank=True)
    digest = models.CharField(max_length=64, blank=True)
    action = models.CharField(max_length=20)
    previous_status = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=20)
    message = models.TextField(blank=True)
    revision = models.PositiveIntegerField()
    submission_version = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['application','revision'], name='seller_application_event_revision'),
            models.UniqueConstraint(fields=['actor','client_reference'], condition=models.Q(client_reference__isnull=False), name='seller_application_actor_nonce'),
            models.CheckConstraint(condition=models.Q(revision__gt=0, submission_version__gt=0), name='seller_application_event_positive'),
            models.CheckConstraint(condition=models.Q(action__in=['SUBMITTED','RESUBMITTED','APPROVED','REJECTED','NEEDS_INFO']), name='seller_application_event_action'),
        ]
        indexes = [models.Index(fields=['application','-id'], name='seller_application_history'),
                   models.Index(fields=['created_at'], name='seller_application_retention')]


class Store(models.Model):
    """Public storefront with a single immutable owner and separate moderation lock."""

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='store')
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=180, unique=True)
    description = models.TextField(blank=True)
    shipping_policy = models.TextField(blank=True)
    return_policy = models.TextField(blank=True)
    country = models.CharField(max_length=2, blank=True)
    is_active = models.BooleanField(default=True)
    is_suspended = models.BooleanField(default=False)
    status_revision = models.PositiveIntegerField(default=0, editable=False)
    logo_revision = models.PositiveIntegerField(default=0, editable=False)
    logo_digest = models.CharField(max_length=64, blank=True, editable=False)
    logo_alt = models.CharField(max_length=180, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('manage_store_status', 'Suspend and reinstate stores with versioned status audit')]


class StoreStatusEvent(models.Model):
    """Minimal atomic availability audit; never copy profile text, contact data or report evidence."""
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='status_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField(null=True, blank=True)
    digest = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=20)
    previous_active = models.BooleanField()
    previous_suspended = models.BooleanField()
    active = models.BooleanField()
    suspended = models.BooleanField()
    reason = models.CharField(max_length=24)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['actor', 'client_reference'], condition=models.Q(client_reference__isnull=False), name='store_status_actor_nonce'),
            models.UniqueConstraint(fields=['store', 'revision'], name='store_status_revision'),
            models.CheckConstraint(condition=models.Q(revision__gt=0), name='store_status_positive_revision'),
            models.CheckConstraint(condition=~(models.Q(previous_active=models.F('active')) & models.Q(previous_suspended=models.F('suspended'))), name='store_status_changed'),
            models.CheckConstraint(condition=models.Q(source__in=['OWNER','ADMIN','LEGACY_PROFILE','LEGACY_ADMIN']), name='store_status_source_valid'),
        ]
        indexes = [models.Index(fields=['store','-id'], name='store_status_history'),
                   models.Index(fields=['created_at'], name='store_status_retention')]


class StoreLogo(models.Model):
    """Small normalized JPEG in a separate table, atomic with Store logo metadata.

    The bounded blob avoids fetching image bytes for ordinary store list queries
    and avoids filesystem/DB commit gaps or orphaned uploads for this one image.
    It is not a general product media or attachment storage system.
    """

    store = models.OneToOneField(Store, on_delete=models.CASCADE, primary_key=True, related_name='logo_content')
    content = models.BinaryField(editable=False)


class StoreClosure(models.Model):
    """Permanent store closure keeps ownership and order history."""
    store = models.OneToOneField(Store, on_delete=models.PROTECT, related_name='closure')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    last_attempt_at = models.DateTimeField(null=True)
    failure_code = models.CharField(max_length=64, blank=True)

    class Meta:
        permissions = [('close_store', 'Permanently close a store and remove its product media')]
        constraints = [models.UniqueConstraint(fields=['actor', 'client_reference'], name='store_closure_actor_nonce')]
