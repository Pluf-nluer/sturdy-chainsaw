# SPDX-License-Identifier: AGPL-3.0-only
"""Publish complete policy collections and bind registration to the text read."""
import uuid
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.backends import LocalAwareBackend
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from .content import collection, digest, document
from .models import DocumentVersion, Publication, PublicationChange, Registry, RegistrationAcceptance


def current_scope():
    return 'FUZCAKE' if settings.FUZCAKE_ENABLED else 'DEPLOYMENT'


def unavailable():
    raise DomainError(ErrorCode.FEATURE_UNAVAILABLE, message='The policies are not available right now. Please try again later.')


def document_view(row):
    """Archived text is checked against its stored identity and fingerprint."""
    try:
        content = document(row.content)
        if content['slug'] != row.slug or content['version'] != row.version or digest(content) != row.digest:
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        unavailable()
    return {**content,'digest':row.digest,'publishedAt':row.published_at.isoformat(),
            'url':f'/policies/{row.slug}/{row.version}'}


def publication_view(row):
    if row is None:unavailable()
    docs = list(row.documents.order_by('slug'))
    views = [document_view(d) for d in docs]
    try:
        cleaned = collection({'schemaVersion':1,'scope':row.scope,'documents':[d.content for d in docs]},row.scope)
        if any(d.scope != row.scope for d in docs) or digest({'scope':row.scope,'documents':cleaned}) != row.digest:
            raise ValueError()
        if any(timezone.localdate().isoformat() < d['effectiveOn'] for d in cleaned):
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        unavailable()
    return {'id':str(row.pk),'digest':row.digest,'publishedAt':row.created_at.isoformat(),
            'scope':row.scope,'documents':views}


def current(lock=False):
    """Capture one immutable collection; registration holds the activation lock."""
    rows = Registry.objects.select_for_update() if lock else Registry.objects
    registry = rows.filter(scope=current_scope()).first()
    if not registry or not registry.current_id:unavailable()
    publication = Publication.objects.get(pk=registry.current_id)
    if publication.scope != registry.scope:unavailable()
    return publication, publication_view(publication), registry.revision


@transaction.atomic
def publish(actor, values, scope, expected_revision, *, origin='OPERATOR_MANUAL'):
    """Operator action only: actor then registry lock, immutable versions and audit.

    Repeating the active collection is a no-op. A different activation needs the
    revision read by the operator; past collections and acceptance are preserved.
    """
    user = User.objects.select_for_update().get(pk=actor.pk)
    if not LocalAwareBackend().user_can_authenticate(user) or user.role != 'ADMIN' or not user.has_perm('legal.publish_policies'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    from apps.fuzcake.models import Persona
    if (scope == 'FUZCAKE' and not settings.FUZCAKE_ENABLED) or (scope == 'DEPLOYMENT' and Persona.objects.filter(user=user).exists()):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if origin not in ('OPERATOR_MANUAL','FUZCAKE_SETUP') or (origin == 'FUZCAKE_SETUP' and scope != 'FUZCAKE'):
        raise ValueError('Use the matching operator or Fuzcake setup publication origin.')
    docs = collection(values,scope)
    if any(row['effectiveOn'] > timezone.localdate().isoformat() for row in docs):
        raise ValueError('Activate policies only after their effective date has arrived.')
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError('Provide the current nonnegative publication revision.')
    Registry.objects.get_or_create(scope=scope)
    registry = Registry.objects.select_for_update().get(scope=scope)
    fingerprint = digest({'scope':scope,'documents':docs})
    if registry.current_id:
        active = Publication.objects.get(pk=registry.current_id)
        if active.digest == fingerprint:
            return publication_view(active), registry.revision, False
    if registry.revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision', 'The policies changed. Check the current publication before activating another collection.')
    versions = []
    for content in docs:
        row = DocumentVersion.objects.filter(scope=scope,slug=content['slug'],version=content['version']).first()
        fingerprint_doc = digest(content)
        if row:
            document_view(row)
            if row.digest != fingerprint_doc:
                raise ValueError('A published policy version cannot be changed. Choose a new version for the edited text.')
        else:
            row = DocumentVersion.objects.create(scope=scope,slug=content['slug'],version=content['version'],
                     content=content,digest=fingerprint_doc,published_by=user)
        versions.append(row)
    publication, created = Publication.objects.get_or_create(scope=scope,digest=fingerprint,defaults={'created_by':user,'origin':origin})
    if created:publication.documents.set(versions)
    view = publication_view(publication)
    registry.current = publication;registry.revision += 1;registry.save(update_fields=['current','revision'])
    PublicationChange.objects.create(registry=registry,publication=publication,revision=registry.revision,actor=user,origin=origin)
    return view, registry.revision, True


def registration_publication(reference):
    """Called inside account creation: never stamp the newest text on old consent."""
    try:
        supplied = uuid.UUID(str(reference))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_REQUIRED,'legalPublicationId','Read the current Terms and Privacy policy before creating your account.') from None
    publication, view, revision = current(lock=True)
    if supplied != publication.pk:
        raise DomainError(ErrorCode.CONFLICT,'legalPublicationId',
                          'The policies have changed. Read the updated documents and make your choices again.',{'legalChanged':True})
    return publication, {row.slug:row for row in publication.documents.all()}


def acceptance_view(row):
    """Private receipt includes the exact text even when the active context changes."""
    if (row.terms.slug != 'terms' or row.privacy.slug != 'privacy'
        or row.terms.scope != row.publication.scope or row.privacy.scope != row.publication.scope
        or row.publication.documents.filter(pk__in=[row.terms_id,row.privacy_id]).count() != 2):
        unavailable()
    return {'publicationId':str(row.publication_id),'acceptedAt':row.accepted_at.isoformat(),
            'documents':[document_view(row.terms),document_view(row.privacy)]}


def own_acceptance(request):
    user = require_user(request)
    fresh = User.objects.get(pk=user.pk)
    if not fresh.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    row = RegistrationAcceptance.objects.select_related('publication','terms','privacy').filter(user=fresh).first()
    return {'account':{'id':str(fresh.pk),'displayName':fresh.display_name,'role':fresh.role},'acceptance':acceptance_view(row) if row else None}
