# SPDX-License-Identifier: AGPL-3.0-only
"""Private delay/missing inquiries, distinct from shipment enforcement, evidence correction and refunds."""
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from . import access
from . import submissions as intake, services as guide
from .models import Submission, GradingCase, GradingCaseEvent
from . import case_shipments

ACTIVE=('OPEN','IN_REVIEW')
TERMINAL=('RESOLVED','DISMISSED','WITHDRAWN')
ELIGIBLE=('RECEIPT_CONFIRMED','BATCHED','SENT_TO_GRADER','AT_GRADER','RESULT_REVIEW','RESULT_DISPUTED','RESULT_CONFIRMED')
REASONS={'IN_REVIEW':('ACKNOWLEDGED','UPDATE_REQUESTED','STATUS_UPDATE'),
         'RESOLVED':('LOCATION_CONFIRMED','PROGRESS_CONFIRMED','INVESTIGATION_COMPLETED'),
         'DISMISSED':('DUPLICATE','NO_ISSUE','INSUFFICIENT_INFORMATION')}


def config():
    """Return validated case limits; case access is independent of the shipment module switches."""
    return settings.POLICY['grading_cases']


def actor(request,staff=False,lock=False):
    """Re-read active identity; role and dedicated case permission are both required for reviewers."""
    user=require_user(request)
    rows=User.objects.select_for_update() if lock else User.objects
    user=rows.get(pk=user.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if staff and (user.role!='ADMIN' or not user.has_perm('grading.review_grading_cases')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def retained():
    """Open investigations never expire automatically; closed cases expire even before cleanup runs."""
    cutoff=timezone.now()-timedelta(days=config()['closed_retention_days'])
    return GradingCase.objects.filter(Q(closed_at__isnull=True)|Q(closed_at__gte=cutoff))


def project(row,staff=False):
    """Project only owner-safe facts; reviewers may also identify the owner for internal investigation."""
    data=dict(id=row.pk,submission_id=row.submission_id,kind=row.kind,details=row.details,context=row.context,
        status=row.status,revision=row.revision,shipment_leg=row.context.get('shipment_leg') or 'GENERAL',next_update_at=row.next_update_at,closed_at=row.closed_at,
        created_at=row.created_at,updated_at=row.updated_at)
    if staff:data['owner_id']=row.owner_id
    return data


def bound(request,id,staff=False,lock=False):
    user=actor(request,staff,lock)
    rows=retained()
    if lock:rows=rows.select_for_update()
    if not staff:rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    access.require_target_id(row.submission_id)
    return user,row


def page(rows,projection,first=None,before_id=None):
    size=config()['page_size'] if first is None else first
    guide.integer(size,'first',config()['page_size'])
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-pk')[:size+1])
    return dict(items=[projection(row) for row in batch[:size]],has_next_page=len(batch)>size,
                end_id=batch[min(size,len(batch))-1].pk if batch else None)


def detail(request,id,staff=False):
    _,row=bound(request,id,staff)
    return project(row,staff)


def listing(request,staff=False,status=None,kind=None,shipment_leg=None,**values):
    user=actor(request,staff)
    rows=retained() if staff else retained().filter(owner=access.owner(user))
    if status is not None:
        if status not in ACTIVE+TERMINAL:guide.invalid('status')
        rows=rows.filter(status=status)
    if kind is not None:
        if kind not in ('DELAYED','MISSING'):guide.invalid('kind')
        rows=rows.filter(kind=kind)
    if shipment_leg is not None:
        if shipment_leg not in case_shipments.LEGS+('GENERAL',):guide.invalid('shipmentLeg')
        rows=rows.exclude(context__has_key='shipment_leg') if shipment_leg=='GENERAL' else rows.filter(context__shipment_leg=shipment_leg)
    def summary(row):
        result=project(row,staff)
        result.pop('details');result.pop('context')
        return result
    return page(rows,summary,**values)


def history(request,id,staff=False,**values):
    _,row=bound(request,id,staff)
    def event(e):
        data=dict(id=e.pk,status=e.status,reason=e.reason,message=e.message,revision=e.revision,
                  next_update_at=e.next_update_at,created_at=e.created_at)
        if staff:data.update(actor_id=e.actor_id,internal_note=e.internal_note)
        return data
    return page(row.events.all(),event,**values)


def consume_budget(user,messages=False):
    """Spend an independent open/message fixed-window budget inside the actor lock and transaction."""
    p=config();now=timezone.now();key=hashlib.sha256(f'grading-case-{"messages" if messages else "opens"}:{user.pk}'.encode()).hexdigest()
    row,_=RateBucket.objects.get_or_create(key=key,defaults={'resets_at':now+timedelta(seconds=p['window_seconds'])})
    if row.resets_at<=now:row.count=0;row.resets_at=now+timedelta(seconds=p['window_seconds'])
    if row.count>=p['messages_per_window' if messages else 'cases_per_window']:raise DomainError(ErrorCode.RATE_LIMITED)
    row.count+=1;row.save(update_fields=['count','resets_at'])


def open_case(request,submission_id,client_reference,kind,details):
    """Legacy general inquiry keeps its original digest and context contract."""
    return _open_case(request,submission_id,client_reference,kind,details)


def open_shipment_case(request,submission_id,shipment_leg,shipment_id,client_reference,kind,details,share_shipment_details):
    """Select an owned leg and explicitly share minimum tracking context with support."""
    if shipment_leg not in case_shipments.LEGS:guide.invalid('shipmentLeg')
    return _open_case(request,submission_id,client_reference,kind,details,shipment_leg,
                      identifier(shipment_id,'shipmentId'),share_shipment_details)


@transaction.atomic
def _open_case(request,submission_id,client_reference,kind,details,shipment_leg=None,shipment_id=None,share_shipment_details=False):
    """Persist a private inquiry only for the caller's confirmed physical intake or later stages.

    The submission row serializes concurrent inquiries and outbound transitions.
    Context copies only this owner's shipment facts, never a shared batch manifest.
    """
    user=actor(request,lock=True)
    if shipment_leg is not None and share_shipment_details is not True:
        raise DomainError(ErrorCode.GRADING_CASE_CONTEXT_CONSENT_REQUIRED,'shareShipmentDetails')
    submission_id=identifier(submission_id,'submissionId')
    try:reference=uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):guide.invalid('client_reference')
    if kind not in ('DELAYED','MISSING'):guide.invalid('kind')
    details=intake.text(details,'details',config()['details_max_length'])
    payload=[submission_id,kind,details] if shipment_leg is None else ['SHIPMENT_CASE',submission_id,shipment_leg,shipment_id,kind,details]
    digest=hashlib.sha256(json.dumps(payload,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    existing=GradingCase.objects.filter(owner=access.owner(user),client_reference=reference).first()
    if existing:
        if not retained().filter(pk=existing.pk).exists():raise DomainError(ErrorCode.GRADING_CASE_EXPIRED,'clientReference')
        if existing.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing),False
    row=Submission.objects.select_for_update().filter(pk=submission_id,owner=access.owner(user)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    access.require_target(row)
    if row.status not in ELIGIBLE:raise DomainError(ErrorCode.GRADING_CASE_INELIGIBLE,'submissionId')
    if row.support_cases.filter(status__in=ACTIVE).exists():raise DomainError(ErrorCode.GRADING_CASE_ACTIVE,'submissionId')
    if GradingCase.objects.filter(owner=access.owner(user),status__in=ACTIVE).count()>=config()['max_open_cases']:
        raise DomainError(ErrorCode.GRADING_CASE_LIMIT)
    consume_budget(user)
    context=dict(submission_status=row.status,submission_revision=row.revision,package_code=row.package_snapshot['code'],
                 organization=row.package_snapshot['organization'])
    receipt=row.receipts.order_by('-submission_revision').first()
    context['receipt_id']=receipt.pk if receipt else None
    # Do not lock the shared batch after locking a submission: shipment writes use the opposite order.
    if shipment_leg is not None:
        context['shipment_leg']=shipment_leg
        context['sharing_consent']=True
        context['shipment']=case_shipments.capture(user,row,shipment_leg,shipment_id)
    else:
        member=row.batch_members.filter(active=True).select_related('batch').first()
        if member:
            context['shipment']=dict(batch_id=member.batch_id,batch_code=member.batch.code,status=member.batch.status,
                carrier=member.batch.carrier,tracking_number=member.batch.tracking_number,source='OPERATOR')
        else:context['shipment']=None
    case=GradingCase.objects.create(owner=access.owner(user),submission=row,client_reference=reference,digest=digest,kind=kind,details=details,context=context)
    GradingCaseEvent.objects.create(case=case,actor=user,status=case.status,reason='OWNER_OPENED',revision=1)
    return project(case),True


@transaction.atomic
def review(request,id,expected_revision,status,reason,message,internal_note='',next_update_at=None):
    """Append a case decision, without changing custody, carrier state, grading result or money."""
    user,row=bound(request,id,staff=True,lock=True)
    if access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    intake.revision(row,expected_revision)
    if status not in REASONS or reason not in REASONS[status]:guide.invalid('reason' if status in REASONS else 'status')
    if row.status not in ACTIVE:raise DomainError(ErrorCode.GRADING_CASE_STATE)
    if status=='IN_REVIEW' and row.events.count()>=config()['max_updates']:raise DomainError(ErrorCode.GRADING_CASE_UPDATE_LIMIT)
    message=intake.text(message,'message',config()['message_max_length'])
    internal_note=intake.text(internal_note,'internal_note',config()['message_max_length'],empty=True)
    if next_update_at is not None:
        now=timezone.now()
        if status!='IN_REVIEW' or not isinstance(next_update_at,datetime) or timezone.is_naive(next_update_at) or not now<next_update_at<=now+timedelta(days=config()['max_followup_days']):
            guide.invalid('next_update_at')
    row.status=status;row.revision+=1;row.next_update_at=next_update_at
    row.closed_at=timezone.now() if status in TERMINAL else None
    row.save(update_fields=['status','revision','next_update_at','closed_at','updated_at'])
    GradingCaseEvent.objects.create(case=row,actor=user,status=status,reason=reason,message=message,internal_note=internal_note,
                                   next_update_at=next_update_at,revision=row.revision)
    return project(row,True),True


@transaction.atomic
def withdraw(request,id,expected_revision,message=''):
    """Close only the owner's support inquiry, not the grading submission or outbound shipment."""
    user,row=bound(request,id,lock=True)
    intake.revision(row,expected_revision)
    message=intake.text(message,'message',config()['message_max_length'],empty=True)
    if row.status=='WITHDRAWN':return project(row),False
    if row.status not in ACTIVE:raise DomainError(ErrorCode.GRADING_CASE_STATE)
    row.status='WITHDRAWN';row.revision+=1;row.next_update_at=None;row.closed_at=timezone.now()
    row.save(update_fields=['status','revision','next_update_at','closed_at','updated_at'])
    GradingCaseEvent.objects.create(case=row,actor=user,status=row.status,reason='OWNER_WITHDREW',message=message,revision=row.revision)
    return project(row),True


def prune():
    """Delete only terminal cases past closed retention, including their timeline; leave active inquiries intact."""
    cutoff=timezone.now()-timedelta(days=config()['closed_retention_days']);count=0
    while True:
        ids=list(GradingCase.objects.filter(status__in=TERMINAL,closed_at__lt=cutoff).order_by('pk').values_list('pk',flat=True)[:500])
        if not ids:return count
        # Terminal cases cannot reopen; recheck the cutoff and terminal state at deletion.
        deleted,models=GradingCase.objects.filter(pk__in=ids,status__in=TERMINAL,closed_at__lt=cutoff).delete()
        if deleted==0:return count
        count+=models.get(GradingCase._meta.label,0)


@transaction.atomic
def reply(request,id,expected_revision,message):
    """Append owner clarification to an active case with quota and revision protection."""
    user,row=bound(request,id,lock=True)
    intake.revision(row,expected_revision)
    if row.status not in ACTIVE:raise DomainError(ErrorCode.GRADING_CASE_STATE)
    if row.events.count()>=config()['max_updates']:raise DomainError(ErrorCode.GRADING_CASE_UPDATE_LIMIT)
    message=intake.text(message,'message',config()['message_max_length'])
    consume_budget(user,messages=True)
    row.revision+=1
    row.save(update_fields=['revision','updated_at'])
    GradingCaseEvent.objects.create(case=row,actor=user,status=row.status,reason='OWNER_MESSAGE',message=message,
                                   next_update_at=row.next_update_at,revision=row.revision)
    return project(row),True
