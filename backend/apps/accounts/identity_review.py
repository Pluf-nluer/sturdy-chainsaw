# SPDX-License-Identifier: AGPL-3.0-only
"""Private reference-based manual identity review, independent of account privileges."""
import json
import re
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from apps.core.errors import DomainError, ErrorCode
from .models import User, IdentitySubmission as Submission, IdentitySubmissionEvent as Event
from .services import require_user


def config():
    return settings.POLICY['identity_review']


def actor(request, permission=None):
    user = User.objects.get(pk=require_user(request).pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if permission and (user.role != 'ADMIN' or not user.has_perm('accounts.' + permission)):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def reference(value, field):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field) from None


def digest(value):
    return salted_hmac('cxtra.identity-review.v1', json.dumps(value, sort_keys=True, separators=(',', ':')), algorithm='sha256').hexdigest()


def evidence(legal_name, country, evidence_reference):
    if not isinstance(legal_name, str) or not 1 <= len(legal_name.strip()) <= 150 or any(ord(c) < 32 for c in legal_name):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'legalName')
    if not isinstance(country, str) or not re.fullmatch('[A-Z]{2}', country):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'country')
    return dict(legal_name=legal_name.strip(), country=country, evidence_reference=str(reference(evidence_reference, 'evidenceReference')))


def message(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= config()['message_max_length'] or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'message')
    return value.strip()


def effective(row):
    return 'EXPIRED' if row.expires_at <= timezone.now() else row.status


def project(row, admin=False, detail=True):
    result = dict(id=row.reference, status=effective(row), revision=row.revision, created_at=row.created_at,
                  expires_at=row.expires_at, source='MANUAL_REFERENCE_REVIEW', official_identity_verified=False)
    if admin:
        result['owner_id'] = row.owner_id
    if detail:
        from .identity_images import for_version
        photos = list(row.evidence_images.order_by('kind'))
        result['evidence_images'] = for_version(row, photos=photos)
        result.update(legal_name=row.legal_name, country=row.country, evidence_reference=row.evidence_reference)
        result['events'] = [dict(revision=e.revision, action=e.action, status=e.status, legal_name=e.legal_name,
            country=e.country, evidence_reference=e.evidence_reference, message=e.message,
            created_at=e.created_at, actor_id=e.actor_id if admin else None, evidence_images=for_version(row, e.evidence_reference, e.revision, photos=photos)) for e in row.events.order_by('revision')]
    return result


def readable(request, id, admin=False):
    user = actor(request, 'view_identity_submissions' if admin else None)
    rows = Submission.objects.all() if admin else Submission.objects.filter(owner=user)
    row = rows.filter(reference=reference(id, 'id')).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if effective(row) == 'EXPIRED':
        raise DomainError(ErrorCode.IDENTITY_EXPIRED)
    return project(row, admin)


def listing(request, admin=False, before_id=None, status=None):
    user = actor(request, 'view_identity_submissions' if admin else None)
    rows = Submission.objects.filter(expires_at__gt=timezone.now())
    if not admin:
        rows = rows.filter(owner=user)
    if status is not None:
        if status not in ('PENDING', 'NEEDS_INFO', 'APPROVED', 'REJECTED', 'WITHDRAWN'):
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
        rows = rows.filter(status=status)
    if before_id is not None:
        rows = rows.filter(reference__lt=reference(before_id, 'beforeId'))
    size = config()['page_size']
    batch = list(rows.order_by('-reference')[:size + 1])
    return dict(submissions=[project(r, admin, False) for r in batch[:size]], has_next_page=len(batch) > size,
                end_id=batch[min(size, len(batch)) - 1].reference if batch else None)


def append(row, user, nonce, fingerprint, action, text=''):
    Event.objects.create(submission=row, actor=user, client_reference=nonce, request_digest=fingerprint,
        revision=row.revision, action=action, status=row.status, legal_name=row.legal_name,
        country=row.country, evidence_reference=row.evidence_reference, message=text)


@transaction.atomic
def submit(request, client_reference, legal_name, country, evidence_reference, consent):
    current = actor(request)
    User.objects.select_for_update().get(pk=current.pk)
    current = actor(request)
    if current.role not in ('CUSTOMER', 'SELLER'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if consent is not True:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'consent')
    nonce = reference(client_reference, 'clientReference')
    fields = evidence(legal_name, country, evidence_reference)
    fingerprint = digest(fields)
    old = Submission.objects.filter(owner=current, client_reference=nonce).first()
    if old:
        if effective(old) == 'EXPIRED':
            raise DomainError(ErrorCode.IDENTITY_EXPIRED)
        if old.request_digest != fingerprint:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return project(old), False
    Submission.objects.filter(owner=current, status__in=['PENDING', 'NEEDS_INFO'], expires_at__lte=timezone.now()).update(status='EXPIRED')
    if Submission.objects.filter(owner=current, status__in=['PENDING', 'NEEDS_INFO', 'APPROVED'], expires_at__gt=timezone.now()).exists():
        raise DomainError(ErrorCode.IDENTITY_STATE)
    if Submission.objects.filter(owner=current).count() >= config()['max_submissions_per_user']:
        raise DomainError(ErrorCode.IDENTITY_LIMIT)
    row = Submission.objects.create(owner=current, client_reference=nonce, request_digest=fingerprint,
        expires_at=timezone.now() + timedelta(days=config()['retention_days']), **fields)
    append(row, current, nonce, fingerprint, 'SUBMITTED')
    return project(row), True


@transaction.atomic
def transition(request, id, client_reference, expected_revision, action, text=None, fields=None, evidence_checked=False):
    reviewing = action in ('APPROVED', 'REJECTED', 'NEEDS_INFO')
    permission = 'review_identity_submissions' if reviewing else None
    current = actor(request, permission)
    rows = Submission.objects.all() if reviewing else Submission.objects.filter(owner=current)
    candidate = rows.filter(reference=reference(id, 'id')).first()
    if candidate is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    list(User.objects.select_for_update().filter(pk__in=[current.pk, candidate.owner_id]).order_by('pk'))
    current = actor(request, permission)
    row = Submission.objects.select_for_update().get(pk=candidate.pk)
    if reviewing and row.owner_id == current.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if reviewing and not User.objects.get(pk=row.owner_id).is_active:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if effective(row) == 'EXPIRED':
        raise DomainError(ErrorCode.IDENTITY_EXPIRED)
    nonce = reference(client_reference, 'clientReference')
    if type(expected_revision) is not int or expected_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    text = message(text) if reviewing else ''
    if action == 'APPROVED' and evidence_checked is not True:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'evidenceChecked')
    if action == 'RESUBMITTED':
        fields = evidence(**(fields or {}))
    elif action not in ('APPROVED', 'REJECTED', 'NEEDS_INFO', 'WITHDRAWN'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'action')
    fingerprint = digest(dict(actor=current.pk, action=action, expected_revision=expected_revision, text=text, fields=fields, evidence_checked=evidence_checked))
    old = row.events.filter(client_reference=nonce).first()
    if old:
        if old.request_digest != fingerprint:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        # Review-only operators receive their result without gaining general read access.
        return project(row, admin=reviewing), False
    if row.revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    allowed = ('PENDING',) if reviewing else ('NEEDS_INFO',) if action == 'RESUBMITTED' else ('PENDING', 'NEEDS_INFO')
    if row.status not in allowed:
        raise DomainError(ErrorCode.IDENTITY_STATE)
    if row.revision >= config()['max_updates'] and action != 'WITHDRAWN':
        raise DomainError(ErrorCode.IDENTITY_LIMIT)
    if action == 'RESUBMITTED':
        for key, value in fields.items():
            setattr(row, key, value)
        row.status = 'PENDING'
    else:
        row.status = action
    row.revision += 1
    row.save(update_fields=['legal_name', 'country', 'evidence_reference', 'status', 'revision'])
    append(row, current, nonce, fingerprint, action, text)
    return project(row, admin=reviewing), True


def prune():
    ids = list(Submission.objects.filter(expires_at__lte=timezone.now()).order_by('expires_at').values_list('reference', 'owner_id')[:config()['cleanup_batch_size']])
    count = 0
    for id, owner_id in ids:
        with transaction.atomic():
            User.objects.select_for_update().get(pk=owner_id)
            row = Submission.objects.select_for_update().filter(pk=id, expires_at__lte=timezone.now()).first()
            if row:
                row.delete()
                count += 1
    return count
