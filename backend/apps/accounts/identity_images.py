# SPDX-License-Identifier: AGPL-3.0-only
"""Immutable private identity photos with exact reference binding and guarded HTTP delivery."""
import hashlib
from django.conf import settings
from django.db import transaction
from django.db.models import Sum, Q
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from apps.grading.receipt_images import normalize
from . import identity_review as review
from .models import User, IdentitySubmission as Submission, IdentitySubmissionEvent as Event, IdentityEvidenceImage as Photo, IdentityEvidenceContent as Content

KINDS = ('FRONT', 'BACK')


def config():
    return settings.POLICY['identity_images']


def project(photo):
    return dict(id=photo.pk, evidence_reference=photo.evidence_reference, kind=photo.kind,
        size=photo.size, created_revision=photo.created_revision, created_at=photo.created_at,
        url=reverse('identity-evidence-image', kwargs={'image_id':photo.pk}))


def for_version(row, evidence_reference=None, revision=None, photos=None):
    """An older event cannot acquire photos added at a later revision."""
    ref = evidence_reference or row.evidence_reference
    version = row.revision if revision is None else revision
    if photos is None:
        photos = row.evidence_images.filter(evidence_reference=ref, created_revision__lte=version).order_by('kind')
    return [project(p) for p in photos if str(p.evidence_reference) == str(ref) and p.created_revision <= version]



def upload(request, id, client_reference, expected_revision, kind, image_base64, consent):
    """Decode only for an authenticated owner, then recheck state, quota and revision under locks."""
    user = review.actor(request)
    if consent is not True:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'consent')
    id = review.reference(id, 'id')
    preview = Submission.objects.filter(pk=id, owner=user).first()
    if preview is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if review.effective(preview) == 'EXPIRED':
        raise DomainError(ErrorCode.IDENTITY_EXPIRED)
    nonce = review.reference(client_reference, 'clientReference')
    if kind not in KINDS:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'kind')
    if type(expected_revision) is not int or expected_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    existing = Photo.objects.filter(submission=preview, client_reference=nonce).exists()
    if not existing and not config()['uploads_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    try:
        data = normalize(image_base64, policy=config())
    except DomainError as error:
        raise DomainError(error.code, 'imageBase64') from None
    content_digest = hashlib.sha256(data).hexdigest()
    fingerprint = review.digest(dict(actor=user.pk, action='EVIDENCE_ADDED', kind=kind,
        content_digest=content_digest, expected_revision=expected_revision))
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        user = review.actor(request)
        row = Submission.objects.select_for_update().filter(pk=id, owner=user).first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        if review.effective(row) == 'EXPIRED':
            raise DomainError(ErrorCode.IDENTITY_EXPIRED)
        old_event = row.events.filter(client_reference=nonce).first()
        if old_event:
            if old_event.request_digest != fingerprint:
                raise DomainError(ErrorCode.CONFLICT, 'clientReference')
            old = Photo.objects.get(submission=row, client_reference=nonce)
            return project(old), row.revision, False
        if not config()['uploads_enabled']:
            raise DomainError(ErrorCode.FEATURE_DISABLED)
        if expected_revision != row.revision:
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        if row.status != 'PENDING':
            raise DomainError(ErrorCode.IDENTITY_STATE)
        if row.events.filter(evidence_reference=row.evidence_reference, action__in=['APPROVED','REJECTED','NEEDS_INFO']).exists() or row.evidence_images.filter(evidence_reference=row.evidence_reference, kind=kind).exists():
            raise DomainError(ErrorCode.IDENTITY_EVIDENCE_FROZEN)
        if row.revision >= settings.POLICY['identity_review']['max_updates']:
            raise DomainError(ErrorCode.IDENTITY_LIMIT)
        p = config()
        if row.evidence_images.count() >= p['max_images'] or (row.evidence_images.aggregate(total=Sum('size'))['total'] or 0) + len(data) > p['submission_max_bytes']:
            raise DomainError(ErrorCode.IDENTITY_EVIDENCE_LIMIT)
        row.revision += 1
        row.save(update_fields=['revision'])
        photo = Photo.objects.create(submission=row, evidence_reference=row.evidence_reference, client_reference=nonce,
            kind=kind, digest=content_digest, size=len(data), created_revision=row.revision)
        Content.objects.create(image=photo, content=data)
        review.append(row, user, nonce, fingerprint, 'EVIDENCE_ADDED')
        return project(photo), row.revision, True


def response(status=200, data=b'', method='GET'):
    result = HttpResponse(data if method != 'HEAD' else b'', status=status, content_type='image/jpeg')
    result['Cache-Control'] = 'private, no-store'
    result['X-Content-Type-Options'] = 'nosniff'
    result['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return result


def serve(request, image_id):
    """No static URL or privileged bypass; bind authorization, expiry and bytes in one SQL read."""
    if request.method not in ('GET', 'HEAD'):
        result = response(405);result['Allow'] = 'GET, HEAD';return result
    if image_id > 9223372036854775807:
        return response(404, method=request.method)
    try:
        user = review.actor(request)
    except DomainError:
        return response(404, method=request.method)
    scope = Q(image__submission__owner=user)
    if user.role == 'ADMIN' and user.has_perm('accounts.view_identity_submissions'):
        scope = Q()
    data = Content.objects.filter(scope, image_id=image_id, image__submission__expires_at__gt=timezone.now()).values_list('content', flat=True).first()
    if data is None:
        return response(404, method=request.method)
    result = response(data=bytes(data), method=request.method)
    result['Content-Length'] = str(len(data))
    return result
