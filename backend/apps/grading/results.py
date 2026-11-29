# SPDX-License-Identifier: AGPL-3.0-only
"""Private versioned manual and demo grading reports; no automatic certificate verification or downstream execution."""
from datetime import datetime, timedelta, timezone as dt_timezone
import uuid
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.administration import identifier
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from . import submissions as intake, services as guide, batches
from .models import Submission, SubmissionEvent, BatchMember, GradingBatch, GradingResult, GradingResultDecision, GradingReturnBatch

ACTIONS=('RETURN_DOMESTIC','LIST_FOR_SALE','HOLD')
EDITABLE=('AT_GRADER','RESULT_REVIEW','RESULT_DISPUTED')


def config():return settings.POLICY['grading_results']


def actor(request,staff=False,lock=False,manual=False):
    """Independent result permission and feature gate; no contact data or implicit role escalation."""
    current=require_user(request)
    user=(User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if staff and (user.role!='ADMIN' or not user.has_perm('grading.record_grading_results')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if manual and not user.has_perm('grading.record_manual_grading_results'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled'] or (manual and not config()['manual_enabled']):raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def submission(id,user,staff=False,lock=False):
    rows=Submission.objects.select_for_update() if lock else Submission.objects
    if not staff:rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    if staff and access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    access.require_target(row)
    return row


def decision_project(row):
    return dict(id=row.pk,result_id=row.result_id,submission_id=row.result.submission_id,decision=row.decision,
        requested_action=row.requested_action or None,action_executed=False,is_demo=row.result.mode=='DEMO',message=row.message,
        submission_revision=row.submission_revision,created_at=row.created_at)


def project(result,row,latest_id,staff=False):
    """Publish only this submission's return facts, never other members or shared shipment evidence."""
    decision=GradingResultDecision.objects.filter(result=result).first()
    payload=result.payload
    data=dict(id=result.pk,submission_id=row.pk,batch_id=result.member.batch_id,version=result.version,
        recorded_submission_revision=result.submission_revision,submission_revision=row.revision,submission_status=row.status,
        is_latest=result.pk==latest_id,source='OPERATOR_DEMO' if result.mode=='DEMO' else 'OPERATOR_MANUAL',
        is_demo=result.mode=='DEMO',records_checked=result.records_checked,certificate_verified=False,
        organization=payload['organization'],received_at=parse_datetime(payload['received_at']),carrier=payload['carrier'],
        tracking_number=payload['tracking_number'],public_message=payload['public_message'],cards=payload['cards'],
        unresolved_issues=result.unresolved_issues,created_at=result.created_at,
        can_confirm=result.pk==latest_id and row.status=='RESULT_REVIEW' and not result.unresolved_issues and decision is None,
        owner_decision=decision_project(decision) if decision else None)
    if staff:data.update(internal_note=result.internal_note,recorded_by_id=result.recorded_by_id,evidence_reference=result.evidence_reference)
    return data


@transaction.atomic
def history(request,submission_id,staff=False):
    """Bounded report versions under one submission lock, with fresh owner/staff checks."""
    user=actor(request,staff,lock=True);row=submission(submission_id,user,staff,lock=True)
    reports=list(row.grading_results.select_related('member').order_by('-version'))
    return [project(result,row,reports[0].pk,staff) for result in reports]


def normalize(values,member):
    """Exact whole-submission manifest coverage; grades/certificates remain unverified operator statements."""
    p=config();keys={'received_at','carrier','tracking_number','public_message','cards'}
    if not isinstance(values,dict) or set(values)!=keys:guide.invalid('input')
    date=values['received_at'];batch=member.batch
    if (not isinstance(date,datetime) or timezone.is_naive(date) or date>timezone.now()
        or batch.last_observed_at is None or date<batch.last_observed_at):
        guide.invalid('received_at')
    data={key:intake.text(values[key],key,p['text_max_length'],empty=True) for key in ('carrier','tracking_number','public_message')}
    manifest={card['reference']:card for card in member.cards}
    entries=values['cards']
    if not isinstance(entries,(list,tuple)) or not 1<=len(entries)<=p['max_cards'] or len(entries)!=len(manifest):guide.invalid('cards')
    seen=set();certificates=set();cards=[];issues=[]
    for value in entries:
        if not isinstance(value,dict) or set(value)!={'reference','outcome','grade','certificate_number','identity_matches','reason','notes'}:guide.invalid('cards')
        ref=intake.text(value['reference'],'reference',64)
        if ref not in manifest or ref in seen:guide.invalid('reference')
        seen.add(ref);outcome=value['outcome']
        if outcome not in ('GRADED','UNGRADED','NOT_RETURNED') or type(value['identity_matches']) is not bool:guide.invalid('outcome')
        grade=intake.text(value['grade'],'grade',p['grade_max_length'],empty=True)
        certificate=intake.text(value['certificate_number'],'certificate_number',p['certificate_max_length'],empty=True)
        reason=intake.text(value['reason'],'reason',p['text_max_length'],empty=True)
        notes=intake.text(value['notes'],'notes',p['text_max_length'],empty=True)
        if outcome=='GRADED' and (not grade or not certificate):guide.invalid('grade')
        if certificate and certificate.casefold() in certificates:guide.invalid('certificate_number')
        if certificate:certificates.add(certificate.casefold())
        if outcome!='GRADED' and (grade or certificate or not reason):guide.invalid('reason')
        if outcome=='NOT_RETURNED':issues.append(dict(reference=ref,code='CARD_NOT_RETURNED'))
        if not value['identity_matches']:issues.append(dict(reference=ref,code='IDENTITY_MISMATCH'))
        cards.append(dict(reference=ref,name=manifest[ref]['name'],outcome=outcome,grade=grade,certificate_number=certificate,
            identity_matches=value['identity_matches'],reason=reason,notes=notes,received=outcome!='NOT_RETURNED',certificate_verified=False))
    cards.sort(key=lambda card:card['reference']);issues.sort(key=lambda issue:(issue['reference'],issue['code']))
    data.update(received_at=date.astimezone(dt_timezone.utc).isoformat(),cards=cards,organization=batch.package_snapshot['organization'])
    return data,issues


@transaction.atomic
def _record(request,submission_id,client_reference,expected_revision,input,accepted,internal_note,mode,evidence_reference=None):
    """Commit a new immutable report and lifecycle event; never mutate an already confirmed result."""
    user=actor(request,staff=True,lock=True,manual=mode=='MANUAL');ref=batches.reference(client_reference)
    if accepted is not True:
        raise DomainError(ErrorCode.GRADING_RESULT_ACK_REQUIRED if mode=='DEMO' else ErrorCode.GRADING_MANUAL_RESULT_ACK_REQUIRED,
            'demoAccepted' if mode=='DEMO' else 'recordsChecked')
    evidence=None
    if mode=='MANUAL':
        try:evidence=uuid.UUID(str(evidence_reference))
        except (ValueError,TypeError,AttributeError):guide.invalid('evidenceReference')
    # Match batch writer ordering: actor, batch, then submission. Do not lock joined owner tables.
    preview=BatchMember.objects.filter(submission_id=identifier(submission_id),active=True).first()
    if preview is None:
        submission(submission_id,user,True)
        raise DomainError(ErrorCode.GRADING_RESULT_STATE)
    batch=GradingBatch.objects.select_for_update().get(pk=preview.batch_id)
    row=submission(submission_id,user,True,lock=True)
    member=BatchMember.objects.select_related('batch').filter(pk=preview.pk,active=True).first()
    if member is None:raise DomainError(ErrorCode.GRADING_RESULT_STATE)
    payload,issues=normalize(input,member)
    note=intake.text(internal_note,'internal_note',config()['text_max_length'],empty=True)
    digest=batches.fingerprint('grading-result',[member.pk,payload,note]) if mode=='DEMO' else batches.fingerprint('manual-grading-result',[member.pk,payload,note,str(evidence)])
    existing=row.grading_results.filter(client_reference=ref).first()
    if existing:
        if existing.mode!=mode or existing.digest!=digest or existing.recorded_by_id!=user.pk:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing,row,row.grading_results.order_by('-version').first().pk,True),False
    inbound=GradingReturnBatch.objects.filter(outbound=batch).first()
    if inbound is not None:
        if mode!='MANUAL':raise DomainError(ErrorCode.GRADING_RESULT_MODE)
        if inbound.status!='RECEIVED':raise DomainError(ErrorCode.GRADING_RETURN_BATCH_STATE)
        if parse_datetime(payload['received_at'])<inbound.last_observed_at:guide.invalid('received_at')
    intake.revision(row,expected_revision)
    if batch.status!='DELIVERED' or row.status not in EDITABLE:raise DomainError(ErrorCode.GRADING_RESULT_STATE)
    if parse_datetime(payload['received_at'])<timezone.now()-timedelta(days=config()['lookback_days']):guide.invalid('received_at')
    if not User.objects.filter(pk=row.owner_id,is_active=True).exists():raise DomainError(ErrorCode.GRADING_RESULT_STATE)
    latest=row.grading_results.order_by('-version').first()
    if latest and latest.mode!=mode:raise DomainError(ErrorCode.GRADING_RESULT_MODE)
    if latest and parse_datetime(payload['received_at'])<parse_datetime(latest.payload['received_at']):guide.invalid('received_at')
    count=row.grading_results.count()
    if count>=config()['max_versions']:raise DomainError(ErrorCode.GRADING_RESULT_LIMIT)
    row.status='RESULT_REVIEW';row.revision+=1;row.save(update_fields=['status','revision','updated_at'])
    result=GradingResult.objects.create(submission=row,member=member,client_reference=ref,digest=digest,version=count+1,
        submission_revision=row.revision,payload=payload,unresolved_issues=issues,internal_note=note,recorded_by=user,
        mode=mode,evidence_reference=evidence,records_checked=mode=='MANUAL')
    SubmissionEvent.objects.create(submission=row,result=result,batch=batch,receipt=member.receipt,actor=user,status=row.status,
        reason='RESULTS_RECORDED',revision=row.revision,message=payload['public_message'])
    return project(result,row,result.pk,True),True


@transaction.atomic
def _decide(request,submission_id,result_id,client_reference,expected_revision,decision,accepted,requested_action,message,mode):
    """Record an explicit owner statement/intent; no return shipping, storage contract or product listing is executed."""
    user=actor(request,lock=True);row=submission(submission_id,user,lock=True);ref=batches.reference(client_reference)
    if accepted is not True:
        raise DomainError(ErrorCode.GRADING_RESULT_ACK_REQUIRED if mode=='DEMO' else ErrorCode.GRADING_MANUAL_RESULT_ACK_REQUIRED,
            'demoAccepted' if mode=='DEMO' else 'resultReviewed')
    result_id=identifier(result_id,'resultId')
    target=row.grading_results.filter(pk=result_id).first()
    if target is None:raise DomainError(ErrorCode.CONFLICT,'resultId')
    if target.mode!=mode:raise DomainError(ErrorCode.GRADING_RESULT_MODE)
    action=intake.text(requested_action,'requested_action',24,empty=True)
    message=intake.text(message,'message',config()['text_max_length'],empty=True)
    if decision not in ('CONFIRM','DISPUTE') or (decision=='CONFIRM' and action not in ACTIONS) or (decision=='DISPUTE' and (action or not message)):
        guide.invalid('decision')
    digest=batches.fingerprint('grading-result-decision' if mode=='DEMO' else 'manual-grading-result-decision',[row.pk,result_id,decision,action,message])
    old=GradingResultDecision.objects.filter(owner=access.owner(user),client_reference=ref).first()
    if old:
        if old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return decision_project(old),False
    intake.revision(row,expected_revision)
    result=row.grading_results.order_by('-version').first()
    if result is None or result.pk!=result_id:raise DomainError(ErrorCode.CONFLICT,'resultId')
    if row.status!='RESULT_REVIEW' or GradingResultDecision.objects.filter(result=result).exists():raise DomainError(ErrorCode.GRADING_RESULT_STATE)
    if decision=='CONFIRM' and result.unresolved_issues:raise DomainError(ErrorCode.GRADING_RESULT_UNRESOLVED)
    row.status='RESULT_CONFIRMED' if decision=='CONFIRM' else 'RESULT_DISPUTED';row.revision+=1
    row.save(update_fields=['status','revision','updated_at'])
    receipt=GradingResultDecision.objects.create(result=result,owner=access.owner(user),client_reference=ref,digest=digest,decision=decision,
        requested_action=action,message=message,submission_revision=row.revision)
    SubmissionEvent.objects.create(submission=row,result=result,batch=result.member.batch,receipt=result.member.receipt,actor=user,status=row.status,
        reason='RESULTS_CONFIRMED' if decision=='CONFIRM' else 'RESULTS_DISPUTED',revision=row.revision,message=message)
    return decision_project(receipt),True


def record(request,submission_id,client_reference,expected_revision,input,demo_accepted,internal_note=''):
    """Legacy demo entry point; cannot relabel actual manual reports or their submission."""
    return _record(request,submission_id,client_reference,expected_revision,input,demo_accepted,internal_note,'DEMO')


def record_manual(request,submission_id,client_reference,expected_revision,input,records_checked,evidence_reference,internal_note=''):
    """Record actual admin-checked return information with a private evidence reference and dedicated permission."""
    return _record(request,submission_id,client_reference,expected_revision,input,records_checked,internal_note,'MANUAL',evidence_reference)


def decide(request,submission_id,result_id,client_reference,expected_revision,decision,demo_accepted,requested_action='',message=''):
    """Legacy owner review restricted to demo reports."""
    return _decide(request,submission_id,result_id,client_reference,expected_revision,decision,demo_accepted,requested_action,message,'DEMO')


def decide_manual(request,submission_id,result_id,client_reference,expected_revision,decision,result_reviewed,requested_action='',message=''):
    """Confirm or dispute an actual manual report; follow-up actions require their own execution workflow."""
    return _decide(request,submission_id,result_id,client_reference,expected_revision,decision,result_reviewed,requested_action,message,'MANUAL')
