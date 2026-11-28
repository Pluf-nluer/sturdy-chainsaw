# SPDX-License-Identifier: AGPL-3.0-only
"""Immutable published policy versions and explicit registration acceptance."""
import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone

SCOPES = [('FUZCAKE', 'Fuzcake experience'), ('DEPLOYMENT', 'Deployment')]
ORIGINS = [('OPERATOR_MANUAL', 'Explicit operator publication'), ('FUZCAKE_SETUP', 'Fuzcake setup data')]


class DocumentVersion(models.Model):
    """Published text; changing content requires a new version, never an update."""
    scope = models.CharField(max_length=12, choices=SCOPES)
    slug = models.CharField(max_length=48)
    version = models.CharField(max_length=64)
    content = models.JSONField()
    digest = models.CharField(max_length=64)
    published_at = models.DateTimeField(default=timezone.now)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['scope','slug','version'], name='legal_document_version_unique')]


class Publication(models.Model):
    """A complete policy collection published atomically, with its original author."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope = models.CharField(max_length=12, choices=SCOPES)
    digest = models.CharField(max_length=64)
    origin = models.CharField(max_length=20, choices=ORIGINS, default='OPERATOR_MANUAL')
    documents = models.ManyToManyField(DocumentVersion, related_name='publications')
    created_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['scope','digest'], name='legal_publication_digest_unique')]
        permissions = [('publish_policies', 'Publish and activate versioned platform policies')]


class Registry(models.Model):
    """Current collection per deployment context; writers serialize on this row."""
    scope = models.CharField(max_length=12, choices=SCOPES, unique=True)
    current = models.ForeignKey(Publication, on_delete=models.PROTECT, null=True, related_name='+')
    revision = models.PositiveIntegerField(default=0)


class PublicationChange(models.Model):
    """Audit every activation, including an explicit return to an older collection."""
    registry = models.ForeignKey(Registry, on_delete=models.PROTECT)
    publication = models.ForeignKey(Publication, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    origin = models.CharField(max_length=20, choices=ORIGINS, default='OPERATOR_MANUAL')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['registry','revision'], name='legal_activation_revision_unique')]


class RegistrationAcceptance(models.Model):
    """Evidence of the two explicit choices made in one account registration."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='registration_acceptance')
    publication = models.ForeignKey(Publication, on_delete=models.PROTECT)
    terms = models.ForeignKey(DocumentVersion, on_delete=models.PROTECT, related_name='+')
    privacy = models.ForeignKey(DocumentVersion, on_delete=models.PROTECT, related_name='+')
    accepted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(terms=models.F('privacy')), name='legal_acceptance_distinct_documents')]
