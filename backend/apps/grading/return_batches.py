# SPDX-License-Identifier: AGPL-3.0-only
"""Actual whole-manifest return parcel tracking, separate from content receipt, grading and domestic returns."""
from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core import provenance as pr
from apps.core.errors import DomainError, ErrorCode
from . import access
from . import batches, submissions as intake
from .models import GradingBatch, BatchMember, Submission, GradingResult, GradingReturnBatch as Batch, GradingReturnBatchEvent as Event, GradeSubmitJourney, GradingResultDecision

STATES = ('DISPATCHED','IN_TRANSIT','DELAYED','RECEIVED')
NEXT = {state:('IN_TRANSIT','DELAYED','RECEIVED') for state in STATES[:-1]}


def config():
    return settings.POLICY['grading_return_batches']


def actor(request, staff=False, lock=False):
    original = require_user(request)
    user = (User.objects.select_for_update() if lock else User.objects).get(pk=original.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if staff and (user.role!='ADMIN' or not user.has_perm('grading.manage_grading_return_batches')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def retained():
    from django.db.models import Q
    return Batch.objects.filter(redacted_at__isnull=True).filter(Q(private_expires_at__isnull=True)|Q(private_expires_at__gt=timezone.now()))


def timestamp(value, field):
    if not isinstance(value,datetime) or timezone.is_naive(value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return value.astimezone(dt_timezone.utc)


def messages(public_message, internal_note, location=''):
    limit = config()['message_max_length']
    return (intake.text(public_message,'publicMessage',limit), intake.text(internal_note,'internalNote',limit,empty=True),
            intake.text(location,'location',200,empty=True))


def project(row, user, staff=False, detail=True):
    members = row.manifest if staff else [entry for entry in row.manifest if entry['owner_id']==user.pk]
    if not staff and not members:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    value = dict(id=row.pk,outbound_batch_id=row.outbound_id,status=row.status,revision=row.revision,
        source='OPERATOR_MANUAL',is_demo=False,carrier=row.carrier,tracking_number=row.tracking_number,
        dispatched_at=row.dispatched_at,last_observed_at=row.last_observed_at,private_expires_at=row.private_expires_at,
        card_count=sum(len(entry['card_references']) for entry in members),submission_count=len(members),
        created_at=row.created_at,updated_at=row.updated_at)
    if detail:
        value['members'] = [{key:entry[key] for key in ('submission_id','card_references')} |
                            ({'owner_id':entry['owner_id']} if staff else {}) for entry in members]
    return value


def rows_for(user, staff):
    rows = retained()
    return rows if staff else rows.filter(outbound__members__submission__owner=user).distinct()


def detail(request, id, staff=False):
    user = actor(request,staff)
    row = rows_for(user,staff).filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    return project(row,user,staff)


def page(rows, first=None, before_id=None):
    size = config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id,'beforeId'))
    values = list(rows.order_by('-pk')[:size+1]); batch = values[:size]
    return batch,len(values)>size


def listing(request, staff=False, status=None, **values):
    user = actor(request,staff); rows = rows_for(user,staff)
    if status is not None:
        if status not in STATES:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows = rows.filter(status=status)
    batch,more = page(rows,**values)
    return dict(items=[project(row,user,staff,False) for row in batch],has_next_page=more,end_id=batch[-1].pk if batch else None)


def history(request, id, staff=False, **values):
    user = actor(request,staff); row = rows_for(user,staff).filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    project(row,user,staff,False)
    events,more = page(row.events.all(),**values)
    fields = ('id','status','revision','observed_at','location','public_message','created_at')
    items = [{**{field:getattr(event,field) for field in fields},**(
        dict(actor_id=event.actor_id,internal_note=event.internal_note,evidence_reference=event.evidence_reference) if staff else {})} for event in events]
    return dict(items=items,has_next_page=more,end_id=events[-1].pk if events else None)


def write_gate():
    pr.gate('MANUAL')
    if not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def add_event(row,user,nonce,digest,evidence,observed,public,note,location=''):
    Event.objects.create(batch=row,actor=user,client_reference=nonce,digest=digest,evidence_reference=evidence,
        status=row.status,revision=row.revision,observed_at=observed,public_message=public,internal_note=note,location=location)


@transaction.atomic
def dispatch(request, outbound_batch_id, client_reference, carrier, tracking_number, dispatched_at,
             operations_confirmed, evidence_reference, public_message, internal_note=''):
    user = actor(request,True,True); pr.ack(operations_confirmed)
    nonce = batches.reference(client_reference); evidence = pr.evidence(evidence_reference,'MANUAL')
    source_id = identifier(outbound_batch_id,'outboundBatchId'); date = timestamp(dispatched_at,'dispatchedAt')
    carrier = intake.text(carrier,'carrier',100); tracking = intake.text(tracking_number,'trackingNumber',100)
    public,note,_ = messages(public_message,internal_note)
    digest = batches.fingerprint('grading-return-dispatch',[source_id,carrier,tracking,date.isoformat(),public,note,str(evidence)])
    source = GradingBatch.objects.select_for_update().filter(pk=source_id).first()
    if source is None:
        raise DomainError(ErrorCode.NOT_FOUND,'outboundBatchId')
    old = Batch.objects.filter(created_by=user,client_reference=nonce).first()
    if old:
        if not retained().filter(pk=old.pk).exists() or old.digest!=digest:
            raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(old,user,True),False
    write_gate()
    if Batch.objects.filter(outbound=source).exists():
        raise DomainError(ErrorCode.CONFLICT,'outboundBatchId')
    members = list(BatchMember.objects.filter(batch=source,active=True).order_by('submission_id'))
    submissions = {row.pk:row for row in Submission.objects.select_for_update().filter(pk__in=[m.submission_id for m in members]).order_by('pk')}
    # Legacy receipt-before-report and GradeSubmit report/choice-before-return
    # are distinct complete-manifest routes; never mix demo or partial members.
    legacy = all(row.status=='AT_GRADER' and not GradingResult.objects.filter(submission=row).exists() for row in submissions.values())
    selected = True
    latest_dates = []
    for submission in submissions.values():
        report=GradingResult.objects.filter(submission=submission).order_by('-version').first()
        decision=GradingResultDecision.objects.filter(result=report,decision='CONFIRM').first() if report else None
        if (submission.status!='RESULT_CONFIRMED' or report is None or report.mode!='MANUAL'
            or report.unresolved_issues or decision is None
            or not GradeSubmitJourney.objects.filter(submission=submission).exists()):
            selected=False
        elif report:
            from django.utils.dateparse import parse_datetime
            latest_dates.extend([parse_datetime(report.payload['received_at']),decision.created_at])
    if selected and latest_dates and date<max(latest_dates):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'dispatchedAt')
    if (source.status!='DELIVERED' or not members or len(members)>settings.POLICY['grading_batches']['max_submissions']
        or source.card_count>settings.POLICY['grading_batches']['max_cards'] or len(members)!=source.members.count()
        or any(access.self_forbidden(user,row.owner_id) for row in submissions.values())
        or not (legacy or selected)):
        raise DomainError(ErrorCode.GRADING_RETURN_BATCH_INELIGIBLE)
    if source.last_observed_at is None or not max(source.last_observed_at,timezone.now()-timedelta(days=settings.POLICY['grading_batches']['lookback_days']))<=date<=timezone.now():
        raise DomainError(ErrorCode.VALIDATION_INVALID,'dispatchedAt')
    manifest = [dict(member_id=m.pk,submission_id=m.submission_id,owner_id=submissions[m.submission_id].owner_id,
                     card_references=[card['reference'] for card in m.cards]) for m in members]
    if sum(len(entry['card_references']) for entry in manifest)!=source.card_count:
        raise DomainError(ErrorCode.GRADING_RETURN_BATCH_INELIGIBLE)
    row = Batch.objects.create(outbound=source,created_by=user,client_reference=nonce,digest=digest,manifest=manifest,
        carrier=carrier,tracking_number=tracking,dispatched_at=date,last_observed_at=date)
    add_event(row,user,nonce,digest,evidence,date,public,note)
    return project(row,user,True),True


@transaction.atomic
def progress(request, id, client_reference, expected_revision, status, observed_at, operations_confirmed,
             evidence_reference, public_message, internal_note='', location=''):
    user = actor(request,True,True); pr.ack(operations_confirmed)
    nonce = batches.reference(client_reference); evidence = pr.evidence(evidence_reference,'MANUAL')
    date = timestamp(observed_at,'observedAt'); public,note,location = messages(public_message,internal_note,location)
    if status not in STATES[1:]:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
    if type(expected_revision) is not int or expected_revision<1:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    row = retained().select_for_update().filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    if any(access.self_forbidden(user,entry['owner_id']) for entry in row.manifest):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    digest = batches.fingerprint('grading-return-progress',[status,expected_revision,date.isoformat(),public,note,location,str(evidence)])
    old = row.events.filter(client_reference=nonce).first()
    if old:
        if old.actor_id!=user.pk or old.digest!=digest:
            raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(row,user,True),False
    write_gate()
    if row.revision!=expected_revision:
        raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    if status not in NEXT.get(row.status,()):
        raise DomainError(ErrorCode.GRADING_RETURN_BATCH_STATE)
    if not row.last_observed_at<=date<=timezone.now():
        raise DomainError(ErrorCode.VALIDATION_INVALID,'observedAt')
    if status!='RECEIVED' and row.events.count()>=config()['max_events']:
        raise DomainError(ErrorCode.GRADING_RETURN_BATCH_LIMIT)
    row.status = status; row.revision += 1; row.last_observed_at = date
    if status=='RECEIVED':
        row.private_expires_at = timezone.now()+timedelta(days=config()['closed_retention_days'])
    row.save(update_fields=['status','revision','last_observed_at','private_expires_at','updated_at'])
    add_event(row,user,nonce,digest,evidence,date,public,note,location)
    return project(row,user,True),True


def prune():
    """Redact expired terminal parcels; retain minimal one-to-one tombstones to prevent repeat whole-manifest dispatch."""
    count = 0
    while True:
        ids = list(Batch.objects.filter(redacted_at__isnull=True,private_expires_at__lte=timezone.now()).order_by('id').values_list('pk',flat=True)[:500])
        if not ids:
            return count
        for id in ids:
            with transaction.atomic():
                row = Batch.objects.select_for_update().filter(pk=id,redacted_at__isnull=True,private_expires_at__lte=timezone.now()).first()
                if row is None:
                    continue
                row.carrier,row.tracking_number,row.digest = '','',''
                row.manifest = [{**entry,'card_references':[]} for entry in row.manifest]
                row.redacted_at = timezone.now()
                row.save(update_fields=['carrier','tracking_number','digest','manifest','redacted_at'])
                row.events.update(public_message='',internal_note='',location='',evidence_reference=None,digest='')
                count += 1
