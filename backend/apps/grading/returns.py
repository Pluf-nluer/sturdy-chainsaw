# SPDX-License-Identifier: AGPL-3.0-only
"""Actual manual grading returns and retained demonstrations; no automatic carrier or payment writes."""
import json
import re
from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac
from apps.accounts.models import User, Address
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from . import submissions as intake, batches, services as guide
from apps.core import provenance as pr
from .models import Submission, GradingResultDecision, GradingReturnRequest as Request, GradingReturnEvent as Event

TERMINAL = ('OWNER_CONFIRMED', 'CANCELLED')
PROGRESS = {'REQUESTED': ('PACKED', 'CANCELLED'), 'PACKED': ('IN_TRANSIT', 'CANCELLED'),
            'IN_TRANSIT': ('DELAYED', 'DELIVERED'), 'DELAYED': ('IN_TRANSIT', 'DELAYED', 'DELIVERED')}
ADDRESS_FIELDS = ('recipient', 'phone_number', 'company', 'street_line1', 'street_line2', 'city',
                  'district', 'region', 'postal_code', 'country', 'delivery_note')


def config():
    return settings.POLICY['grading_returns']


def actor(request, staff=False, lock=False, mode='DEMO'):
    current = require_user(request)
    user = (User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if staff and (user.role != 'ADMIN' or not user.has_perm('grading.'+('manage_manual_grading_returns' if mode=='MANUAL' else 'manage_grading_returns'))):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def acknowledge(demo_accepted):
    if demo_accepted is not True:
        raise DomainError(ErrorCode.GRADING_RETURN_ACK_REQUIRED, 'demoAccepted')


def fingerprint(values):
    return salted_hmac('cxtra.grading-return.v1', json.dumps(values, sort_keys=True, separators=(',', ':')), algorithm='sha256').hexdigest()


def expired(row):
    return row.redacted_at is not None or (row.private_expires_at is not None and row.private_expires_at <= timezone.now())


def retained():
    return Request.objects.filter(redacted_at__isnull=True).filter(Q(private_expires_at__isnull=True) | Q(private_expires_at__gt=timezone.now()))


def project(row, staff=False, detail=True):
    value = dict(id=row.pk, submission_id=row.submission_id, result_id=row.decision.result_id, decision_id=row.decision_id,
        status=row.status, revision=row.revision, source='GRADING_RETURN_DEMO' if row.mode=='DEMO' else 'GRADING_RETURN_MANUAL', is_demo=row.mode=='DEMO',
        real_shipment_created=False, physical_receipt_confirmed=row.mode=='MANUAL' and row.status=='OWNER_CONFIRMED', owner_confirmed_demo=row.mode=='DEMO' and row.status == 'OWNER_CONFIRMED',
        card_count=len(row.card_references), created_at=row.created_at, last_observed_at=row.last_observed_at,
        closed_at=row.closed_at, private_expires_at=row.private_expires_at)
    if staff:
        value['owner_id'] = row.owner_id
    if detail:
        value.update(address=row.address_snapshot, card_references=row.card_references,
            carrier=row.carrier, tracking_number=row.tracking_number,
            events=[dict(status=e.status, revision=e.revision, observed_at=e.observed_at, location=e.location,
                         message=e.message, created_at=e.created_at, actor_id=e.actor_id if staff else None,evidence_reference=e.evidence_reference if staff else None)
                    for e in row.events.order_by('revision')])
    return value


def detail(request, id, staff=False, mode='DEMO'):
    pr.validate(mode);user = actor(request, staff, mode=mode)
    rows = Request.objects.select_related('decision')
    if not staff:
        rows = rows.filter(owner=access.owner(user))
    row = rows.filter(pk=identifier(id),mode=mode).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if expired(row):
        raise DomainError(ErrorCode.GRADING_RETURN_EXPIRED)
    return project(row, staff)


def listing(request, staff=False, before_id=None, status=None, mode='DEMO'):
    pr.validate(mode);user = actor(request, staff, mode=mode)
    rows = retained().filter(mode=mode).select_related('decision')
    if not staff:
        rows = rows.filter(owner=access.owner(user))
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id, 'beforeId'))
    if status is not None:
        if status not in (*PROGRESS.keys(), 'DELIVERED', *TERMINAL):
            guide.invalid('status')
        rows = rows.filter(status=status)
    size = config()['page_size']
    values = list(rows.order_by('-pk')[:size + 1])
    return dict(items=[project(r, staff, False) for r in values[:size]], has_next_page=len(values) > size,
                end_id=values[min(len(values), size)-1].pk if values else None)


def eligible(submission, decision, mode='DEMO'):
    result = submission.grading_results.order_by('-version').first()
    if (submission.status != 'RESULT_CONFIRMED' or result is None or result.mode != mode or decision.result_id != result.pk
        or decision.owner_id != submission.owner_id or decision.decision != 'CONFIRM'
        or decision.requested_action != 'RETURN_DOMESTIC' or result.unresolved_issues or not result.member.active
        or result.submission_id != submission.pk or result.member.submission_id != submission.pk
        or not result.payload['cards'] or any(not c['received'] or not c['identity_matches'] for c in result.payload['cards'])):
        raise DomainError(ErrorCode.GRADING_RETURN_INELIGIBLE)
    return sorted(c['reference'] for c in result.payload['cards'])


def append(row, user, nonce, digest, location='', message='', evidence_reference=None):
    Event.objects.create(request=row, actor=user, client_reference=nonce, digest=digest, status=row.status,
        revision=row.revision, observed_at=row.last_observed_at, location=location, message=message,evidence_reference=evidence_reference)


def address_snapshot(address):
    """Revalidate a previously stored address before committing its return snapshot.

    Ownership and the row lock are enforced by create; this pure validation also
    handles legacy values from stores whose constraints differed from PostgreSQL.
    """
    snapshot = {key: intake.text(getattr(address, key), 'addressId', Address._meta.get_field(key).max_length,
                    empty=key not in ('recipient', 'street_line1', 'city', 'country', 'phone_number')) for key in ADDRESS_FIELDS}
    for key in ('recipient', 'street_line1', 'city'):
        if not snapshot[key].strip():
            guide.invalid('addressId')
    if not re.fullmatch('[A-Z]{2}', snapshot['country']) or not re.fullmatch(r'\+[1-9][0-9]{7,14}', snapshot['phone_number']):
        guide.invalid('addressId')
    return snapshot


@transaction.atomic
def create(request, submission_id, address_id, client_reference, expected_submission_revision, demo_accepted, confirm_address, mode='DEMO'):
    user = actor(request, lock=True,mode=mode);pr.gate(mode)
    (acknowledge if mode=='DEMO' else pr.ack)(demo_accepted)
    if confirm_address is not True:
        raise DomainError(ErrorCode.GRADING_RETURN_ACK_REQUIRED, 'confirmAddress')
    submission = Submission.objects.select_for_update().filter(pk=identifier(submission_id, 'submissionId'), owner=access.owner(user)).first()
    if submission is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'submissionId')
    access.require_target(submission)
    address_id = identifier(address_id, 'addressId')
    nonce = batches.reference(client_reference)
    digest = fingerprint(pr.bind(['CREATE', user.pk, submission.pk, address_id, expected_submission_revision],mode))
    old = Request.objects.filter(owner=access.owner(user), client_reference=nonce).select_related('decision').first()
    if old:
        pr.require(old,mode)
        if expired(old):
            raise DomainError(ErrorCode.GRADING_RETURN_EXPIRED)
        if old.digest != digest:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return project(old), False
    intake.revision(submission, expected_submission_revision)
    decision = GradingResultDecision.objects.filter(result__submission=submission).order_by('-result__version').first()
    if decision is None:
        raise DomainError(ErrorCode.GRADING_RETURN_INELIGIBLE)
    refs = eligible(submission, decision,mode)
    if Request.objects.filter(submission=submission).exclude(status='CANCELLED').exists():
        raise DomainError(ErrorCode.GRADING_RETURN_STATE)
    if Request.objects.filter(submission=submission).count() >= config()['max_requests_per_submission']:
        raise DomainError(ErrorCode.GRADING_RETURN_LIMIT)
    address = Address.objects.select_for_update().filter(pk=address_id, user=access.owner(user)).first()
    if address is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'addressId')
    snapshot = address_snapshot(address)
    row = Request.objects.create(submission=submission, decision=decision, owner=access.owner(user), client_reference=nonce,
        digest=digest, address_id_snapshot=address_id, address_snapshot=snapshot, card_references=refs, last_observed_at=timezone.now(),mode=mode)
    append(row, user, nonce, digest)
    return project(row), True


@transaction.atomic
def update(request, id, client_reference, expected_revision, status, demo_accepted,
           observed_at=None, location='', message='', carrier='', tracking_number='', staff=False,mode='DEMO',evidence_reference=None):
    user = actor(request, staff, lock=True,mode=mode)
    if staff:pr.gate(mode)
    (acknowledge if mode=='DEMO' else pr.ack)(demo_accepted)
    evidence=pr.evidence(evidence_reference,mode) if staff else None
    if not staff and evidence_reference is not None:guide.invalid('evidenceReference')
    candidates = Request.objects if staff else Request.objects.filter(owner=access.owner(user))
    candidate = candidates.filter(pk=identifier(id)).first()
    if candidate is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    submission = Submission.objects.select_for_update().get(pk=candidate.submission_id)
    row = Request.objects.select_for_update().select_related('decision').get(pk=candidate.pk)
    access.require_target(submission)
    pr.require(row,mode)
    if staff and access.self_forbidden(user,row.owner_id):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if expired(row):
        raise DomainError(ErrorCode.GRADING_RETURN_EXPIRED)
    if not staff and status not in ('CANCELLED', 'OWNER_CONFIRMED'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if staff and status not in ('PACKED', 'IN_TRANSIT', 'DELAYED', 'DELIVERED', 'CANCELLED'):
        guide.invalid('status')
    if staff:
        now = timezone.now()
        if not isinstance(observed_at, datetime) or timezone.is_naive(observed_at) or observed_at > now:
            guide.invalid('observedAt')
        observed_at = observed_at.astimezone(dt_timezone.utc)
    elif observed_at is not None or location or message or carrier or tracking_number:
        guide.invalid('input')
    location = intake.text(location, 'location', 200, empty=True)
    message = intake.text(message, 'message', config()['message_max_length'], empty=not staff)
    carrier = intake.text(carrier, 'carrier', 100, empty=True)
    tracking_number = intake.text(tracking_number, 'trackingNumber', 100, empty=True)
    if type(expected_revision) is not int or expected_revision < 1:
        guide.invalid('expectedRevision')
    nonce = batches.reference(client_reference)
    digest = fingerprint(pr.bind([user.pk, status, expected_revision, observed_at.isoformat() if observed_at else None,
                          location, message, carrier, tracking_number],mode,evidence))
    old = row.events.filter(client_reference=nonce).first()
    if old:
        if old.digest != digest:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return project(row, staff), False
    intake.revision(row, expected_revision)
    allowed = PROGRESS.get(row.status, ())
    if status == 'OWNER_CONFIRMED':
        allowed = ('OWNER_CONFIRMED',) if row.status == 'DELIVERED' else ()
    if status not in allowed:
        raise DomainError(ErrorCode.GRADING_RETURN_STATE)
    if status != 'CANCELLED':
        if eligible(submission, row.decision,mode) != row.card_references:
            raise DomainError(ErrorCode.GRADING_RETURN_INELIGIBLE)
    if row.events.count() >= config()['max_events'] and status not in ('DELIVERED', *TERMINAL):
        raise DomainError(ErrorCode.GRADING_RETURN_LIMIT)
    if staff and observed_at < row.last_observed_at:
        guide.invalid('observedAt')
    dispatching = row.status == 'PACKED' and status == 'IN_TRANSIT'
    if dispatching and mode=='MANUAL':
        from .models import GradeSubmitJourney, GradingReturnBatch
        if GradeSubmitJourney.objects.filter(submission=submission).exists():
            if not GradingReturnBatch.objects.filter(outbound=row.decision.result.member.batch,status='RECEIVED').exists():
                raise DomainError(ErrorCode.GRADING_RETURN_BATCH_STATE)
    if dispatching:
        if not carrier or not tracking_number:
            guide.invalid('trackingNumber')
        row.carrier, row.tracking_number = carrier, tracking_number
    elif carrier or tracking_number:
        guide.invalid('trackingNumber')
    row.status = status
    row.revision += 1
    row.last_observed_at = observed_at or timezone.now()
    if status in TERMINAL:
        row.closed_at = timezone.now()
        row.private_expires_at = row.closed_at + timedelta(days=config()['closed_retention_days'])
    row.save(update_fields=['status', 'revision', 'carrier', 'tracking_number', 'last_observed_at', 'closed_at', 'private_expires_at'])
    append(row, user, nonce, digest, location, message,evidence)
    return project(row, staff), True


def prune():
    """Keep bounded lifecycle tombstones; redact terminal addresses, retry digests and timeline text."""
    ids = list(Request.objects.filter(private_expires_at__lte=timezone.now(), redacted_at__isnull=True)
               .order_by('private_expires_at').values_list('pk', 'submission_id')[:config()['cleanup_batch_size']])
    count = 0
    for id, submission_id in ids:
        with transaction.atomic():
            Submission.objects.select_for_update().get(pk=submission_id)
            row = Request.objects.select_for_update().filter(pk=id, private_expires_at__lte=timezone.now(), redacted_at__isnull=True).first()
            if row:
                row.address_snapshot = {}
                row.address_id_snapshot = None
                row.digest = row.carrier = row.tracking_number = ''
                row.redacted_at = timezone.now()
                row.save(update_fields=['address_snapshot', 'address_id_snapshot', 'digest', 'carrier', 'tracking_number', 'redacted_at'])
                row.events.update(digest='', location='', message='',evidence_reference=None)
                count += 1
    return count
