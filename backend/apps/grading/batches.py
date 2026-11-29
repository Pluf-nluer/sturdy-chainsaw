# SPDX-License-Identifier: AGPL-3.0-only
"""Whole-submission outbound allocation and manually reported shipment state."""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from apps.accounts.administration import identifier
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from . import access
from . import submissions as intake, services as guide
from .models import Submission, SubmissionEvent, GradingBatch, BatchMember, BatchEvent

PROGRESS={'DISPATCHED':('IN_TRANSIT','DELAYED','DELIVERED'), 'IN_TRANSIT':('IN_TRANSIT','DELAYED','DELIVERED'),
          'DELAYED':('IN_TRANSIT','DELAYED','DELIVERED')}


def config():return settings.POLICY['grading_batches']


def actor(request,staff=False,lock=False):
    """Resolve active identity and an independent batch permission; caller cannot choose an owner."""
    user=intake.actor(request,lock=lock)
    if staff and (user.role!='ADMIN' or not user.has_perm('grading.manage_grading_batches')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def bound(request,id,staff=False,lock=False):
    user=actor(request,staff,lock)
    rows=GradingBatch.objects.select_for_update() if lock else GradingBatch.objects
    if not staff:rows=rows.filter(pk__in=BatchMember.objects.filter(submission__owner=user).values('batch_id'))
    batch=rows.filter(pk=identifier(id)).first()
    if batch is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return user,batch


def check_revision(batch,expected):
    intake.revision(batch,expected)


def text(value,field,maximum=None):
    return intake.text(value,field,maximum or config()['text_max_length'])


def reference(value):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):guide.invalid('client_reference')


def fingerprint(operation,values):
    return hashlib.sha256(json.dumps([operation,values],sort_keys=True,separators=(',',':')).encode()).hexdigest()


def replay(batch,ref,digest):
    event=batch.events.filter(client_reference=ref).first()
    if event and event.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
    return event is not None


def receipt_for(submission):
    """Require the exact resolved receipt that was explicitly confirmed by its owner."""
    receipt=submission.receipts.order_by('-submission_revision').first()
    if receipt is None or receipt.unresolved_issues or not receipt.payload['cards'] or not submission.events.filter(reason='OWNER_CONFIRMED',receipt=receipt).exists():
        raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE,'submissionIds')
    return receipt


def member_projection(member,staff=False):
    data=dict(submission_id=member.submission_id,receipt_id=member.receipt_id,cards=member.cards,active=member.active)
    if staff:data['owner_id']=member.submission.owner_id
    return data


def project(batch,user,staff=False):
    """Owners get their own manifest slice and public shipment facts, never other customers or internal notes."""
    members=batch.members.select_related('submission').order_by('submission_id')
    if not staff:members=members.filter(submission__owner=user)
    result=dict(id=batch.pk,code=batch.code,status=batch.status,revision=batch.revision,
        organization=batch.package_snapshot['organization'],service_name=batch.package_snapshot['name'],
        package_code=batch.package_snapshot['code'],package_revision=batch.package_snapshot['revision'],
        members=[member_projection(member,staff) for member in members],carrier=batch.carrier,tracking_number=batch.tracking_number,
        dispatched_at=batch.dispatched_at,last_observed_at=batch.last_observed_at,source='OPERATOR',
        proof_url=None,created_at=batch.created_at,updated_at=batch.updated_at)
    if batch.proof_id:
        from .batch_proofs import url
        if staff or batch.proof.owner_visible:result['proof_url']=url(batch.proof_id)
    if staff:result.update(card_count=batch.card_count,destination=batch.destination,handover_note=batch.handover_note,package_snapshot=batch.package_snapshot)
    return result


@transaction.atomic
def detail(request,id,staff=False):
    user,batch=bound(request,id,staff,lock=True)
    return project(batch,user,staff)


def listing(request,staff=False,status=None,**values):
    user=actor(request,staff)
    rows=GradingBatch.objects.all() if staff else GradingBatch.objects.filter(members__submission__owner=user).distinct()
    if status is not None:
        if status not in ('DRAFT','DISPATCHED','IN_TRANSIT','DELAYED','DELIVERED','CANCELLED'):guide.invalid('status')
        rows=rows.filter(status=status)
    return page(rows,lambda b:dict(id=b.pk,code=b.code,status=b.status,revision=b.revision,organization=b.package_snapshot['organization'],
        service_name=b.package_snapshot['name'],created_at=b.created_at,updated_at=b.updated_at),**values)


def page(rows,projection,first=None,before_id=None):
    size=config()['page_size'] if first is None else first
    guide.integer(size,'first',config()['page_size'])
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-pk')[:size+1])
    return dict(items=[projection(row) for row in batch[:size]],has_next_page=len(batch)>size,
                end_id=batch[min(size,len(batch))-1].pk if batch else None)


def candidates(request,package_code=None,**values):
    user=actor(request,staff=True)
    rows=Submission.objects.filter(status='RECEIPT_CONFIRMED',owner__is_active=True).exclude(batch_members__active=True)
    if not access.fuzcake_operator(user,user.pk):rows=rows.exclude(owner=user)
    if package_code is not None:rows=rows.filter(package_snapshot__code=guide.code(package_code))
    def candidate(row):
        receipt=receipt_for(row)
        return dict(id=row.pk,owner_id=row.owner_id,receipt_id=receipt.pk,card_count=len(receipt.payload['cards']),
            package_code=row.package_snapshot['code'],package_revision=row.package_snapshot['revision'],organization=row.package_snapshot['organization'],
            currency=row.currency)
    return page(rows,candidate,**values)


@transaction.atomic
def history(request,id,staff=False,**values):
    _,batch=bound(request,id,staff,lock=True)
    def event(e):
        data=dict(id=e.pk,status=e.status,observed_at=e.observed_at,public_message=e.public_message,revision=e.revision,source='OPERATOR',created_at=e.created_at)
        if staff:data.update(actor_id=e.actor_id,internal_note=e.internal_note)
        return data
    return page(batch.events.all(),event,**values)


def locked_members(batch,user):
    """Consistent order: actor, batch, then sorted submissions; never lock a joined owner table."""
    members=list(batch.members.filter(active=True).order_by('submission_id'))
    rows={s.pk:s for s in Submission.objects.select_for_update().filter(pk__in=[m.submission_id for m in members]).order_by('pk')}
    if not members or len(members)!=len(rows):raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE)
    if any(access.self_forbidden(user,row.owner_id) for row in rows.values()):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return members,rows


def update_submissions(batch,user,members,rows,status,reason):
    for member in members:
        row=rows[member.submission_id];row.status=status;row.revision+=1
        row.save(update_fields=['status','revision','updated_at'])
        SubmissionEvent.objects.create(submission=row,batch=batch,receipt=member.receipt,actor=user,status=status,reason=reason,revision=row.revision)


@transaction.atomic
def create(request,code,submission_ids):
    """Freeze all received cards of compatible confirmed submissions; code is the retry identity."""
    user=actor(request,staff=True,lock=True);code=guide.code(code)
    if not isinstance(submission_ids,(list,tuple)) or not 1<=len(submission_ids)<=config()['max_submissions']:guide.invalid('submission_ids')
    ids=sorted(identifier(id,'submissionIds') for id in submission_ids)
    if len(ids)!=len(set(ids)):guide.invalid('submission_ids')
    existing=GradingBatch.objects.select_for_update().filter(code=code).first()
    if existing:
        if list(existing.members.order_by('submission_id').values_list('submission_id',flat=True))!=ids:
            raise DomainError(ErrorCode.CONFLICT,'code')
        return project(existing,user,True),False
    rows=list(Submission.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    if len(rows)!=len(ids):raise DomainError(ErrorCode.NOT_FOUND,'submissionIds')
    active_owners=set(User.objects.filter(pk__in=[row.owner_id for row in rows],is_active=True).values_list('pk',flat=True))
    if any(access.self_forbidden(user,row.owner_id) for row in rows):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if any(row.status!='RECEIPT_CONFIRMED' or row.owner_id not in active_owners for row in rows):
        raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE,'submissionIds')
    key=lambda row:(row.package_id,row.package_snapshot['revision'],row.currency)
    if len({key(row) for row in rows})!=1:raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE,'submissionIds')
    receipts={row.pk:receipt_for(row) for row in rows};count=sum(len(r.payload['cards']) for r in receipts.values())
    minimum=max(config()['minimum_cards'],rows[0].package_snapshot['minimum_cards'])
    if not minimum<=count<=config()['max_cards']:raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE,'submissionIds')
    # A nested savepoint converts unique-code/allocation races into a safe domain conflict.
    try:
        with transaction.atomic():
            batch=GradingBatch.objects.create(code=code,package_snapshot=rows[0].package_snapshot,card_count=count,created_by=user)
            for row in rows:
                receipt=receipts[row.pk]
                cards=[{k:c[k] for k in ('reference','declared_reference','name','set_name','number','language','condition')} for c in receipt.payload['cards']]
                BatchMember.objects.create(batch=batch,submission=row,receipt=receipt,cards=cards)
    except IntegrityError:raise DomainError(ErrorCode.CONFLICT,'code') from None
    update_submissions(batch,user,list(batch.members.all()),{row.pk:row for row in rows},'BATCHED','BATCH_ALLOCATED')
    BatchEvent.objects.create(batch=batch,client_reference=uuid.uuid4(),digest=fingerprint('create',ids),actor=user,status='DRAFT',
        observed_at=timezone.now(),public_message='The confirmed cards were allocated to an outbound grading batch.',revision=1)
    return project(batch,user,True),True


def timestamp(value,batch,field='observed_at'):
    now=timezone.now()
    if not isinstance(value,datetime) or timezone.is_naive(value) or not max(batch.created_at,now-timedelta(days=config()['lookback_days']))<=value<=now:
        guide.invalid(field)
    return value


def add_event(batch,user,ref,digest,observed,public_message,internal_note):
    BatchEvent.objects.create(batch=batch,client_reference=ref,digest=digest,actor=user,status=batch.status,observed_at=observed,
        public_message=public_message,internal_note=internal_note,revision=batch.revision)


@transaction.atomic
def cancel(request,id,client_reference,expected_revision,message):
    """Cancel only a draft, preserving its manifest and releasing active allocations atomically."""
    user,batch=bound(request,id,staff=True,lock=True);ref=reference(client_reference);message=text(message,'message')
    digest=fingerprint('cancel',[message])
    if replay(batch,ref,digest):return project(batch,user,True),False
    check_revision(batch,expected_revision)
    if batch.status!='DRAFT':raise DomainError(ErrorCode.GRADING_BATCH_STATE)
    members,rows=locked_members(batch,user)
    if any(row.status!='BATCHED' for row in rows.values()):raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE)
    batch.status='CANCELLED';batch.revision+=1;batch.save(update_fields=['status','revision','updated_at'])
    update_submissions(batch,user,members,rows,'RECEIPT_CONFIRMED','BATCH_RELEASED')
    batch.members.update(active=False)
    add_event(batch,user,ref,digest,timezone.now(),message,'')
    return project(batch,user,True),True


@transaction.atomic
def dispatch(request,id,client_reference,expected_revision,carrier,tracking_number,destination,handover_note,proof_id,dispatched_at,service_confirmed,public_message):
    """Record an actual operator-confirmed carrier handover; never purchase a label or charge a user."""
    user,batch=bound(request,id,staff=True,lock=True);ref=reference(client_reference)
    carrier=text(carrier,'carrier',100);tracking_number=text(tracking_number,'tracking_number',100)
    destination=text(destination,'destination');handover_note=text(handover_note,'handover_note');public_message=text(public_message,'public_message')
    proof_id=identifier(proof_id,'proofId');dispatched_at=timestamp(dispatched_at,batch,'dispatched_at')
    if service_confirmed is not True:guide.invalid('service_confirmed')
    digest=fingerprint('dispatch',[carrier,tracking_number,destination,handover_note,proof_id,dispatched_at.astimezone(dt_timezone.utc).isoformat(),public_message])
    if replay(batch,ref,digest):return project(batch,user,True),False
    check_revision(batch,expected_revision)
    if batch.status!='DRAFT':raise DomainError(ErrorCode.GRADING_BATCH_STATE)
    proof=batch.proofs.filter(pk=proof_id).first()
    if proof is None:raise DomainError(ErrorCode.NOT_FOUND,'proofId')
    if proof.created_at<dispatched_at:guide.invalid('proof_id')
    members,rows=locked_members(batch,user)
    active_owners=set(User.objects.filter(pk__in=[row.owner_id for row in rows.values()],is_active=True).values_list('pk',flat=True))
    for member in members:
        row=rows[member.submission_id]
        if row.status!='BATCHED' or row.owner_id not in active_owners or receipt_for(row).pk!=member.receipt_id:
            raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE)
    batch.status='DISPATCHED';batch.revision+=1
    batch.carrier=carrier;batch.tracking_number=tracking_number;batch.destination=destination;batch.handover_note=handover_note
    batch.proof=proof;batch.dispatched_at=dispatched_at;batch.last_observed_at=dispatched_at
    batch.save(update_fields=['status','revision','carrier','tracking_number','destination','handover_note','proof','dispatched_at','last_observed_at','updated_at'])
    update_submissions(batch,user,members,rows,'SENT_TO_GRADER','BATCH_DISPATCHED')
    add_event(batch,user,ref,digest,dispatched_at,public_message,handover_note)
    return project(batch,user,True),True


@transaction.atomic
def progress(request,id,client_reference,expected_revision,status,observed_at,public_message,internal_note=''):
    """Append a chronological manual shipment report; DELIVERED means parcel delivery, not grading completion."""
    user,batch=bound(request,id,staff=True,lock=True);ref=reference(client_reference)
    public_message=text(public_message,'public_message');internal_note=intake.text(internal_note,'internal_note',config()['text_max_length'],empty=True)
    observed_at=timestamp(observed_at,batch)
    digest=fingerprint('progress',[status,observed_at.astimezone(dt_timezone.utc).isoformat(),public_message,internal_note])
    if replay(batch,ref,digest):return project(batch,user,True),False
    check_revision(batch,expected_revision)
    if status not in PROGRESS.get(batch.status,()):raise DomainError(ErrorCode.GRADING_BATCH_STATE)
    if observed_at<batch.last_observed_at:guide.invalid('observed_at')
    members,rows=locked_members(batch,user)
    if any(row.status!='SENT_TO_GRADER' for row in rows.values()):raise DomainError(ErrorCode.GRADING_BATCH_INELIGIBLE)
    batch.status=status;batch.revision+=1;batch.last_observed_at=observed_at
    batch.save(update_fields=['status','revision','last_observed_at','updated_at'])
    if status=='DELIVERED':update_submissions(batch,user,members,rows,'AT_GRADER','BATCH_DELIVERED')
    add_event(batch,user,ref,digest,observed_at,public_message,internal_note)
    return project(batch,user,True),True
