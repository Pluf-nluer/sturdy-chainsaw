# SPDX-License-Identifier: AGPL-3.0-only
"""Source-bound 22-stage GradeSubmit observations, per-card inspection and batch previews.

This ledger records actual operator assertions. Custody, grades, owner consent,
listing and shipping are still executed by their dedicated source workflows.
"""
from datetime import datetime, timedelta, timezone as utc
import json

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac, constant_time_compare

from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.commerce.orders import actor as current_actor
from apps.core.errors import DomainError, ErrorCode
from apps.warehouse.models import Holding
from . import access, batches, submissions as intake
from .models import (Submission, GradeSubmitJourney as Journey, GradeSubmitCommand as Command,
    GradeSubmitEvent as Event, BatchMember, GradingBatch, GradingReturnBatch,
    GradingReturnRequest, GradingResultDecision, GradingListingRequest, GradingCase)

# Number 16 has alternatives, not two mandatory consecutive stages.
CATALOG = (
 ('REQUEST_RECEIVED','1','Request received',('SUBMISSION',)),
 ('CARDS_RECEIVED','2','Cards received at warehouse',('SUBMISSION',)),
 ('CHECKING_CARD_INFORMATION','3','Checking card information',('CARD',)),
 ('WAITING_FOR_BATCH','4','Waiting for batch assignment',('SUBMISSION',)),
 ('ADDED_TO_BATCH','5','Added to a batch',('SUBMISSION',)),
 ('PREPARING_DEPARTURE','6','Preparing international departure',('OUTBOUND_BATCH',)),
 ('ARRIVED_DESTINATION_COUNTRY','7','Arrived in destination country',('OUTBOUND_BATCH',)),
 ('MOVING_DESTINATION_WAREHOUSE','8','Moving to destination warehouse',('OUTBOUND_BATCH',)),
 ('DESTINATION_WAREHOUSE_RECEIVING','9','Destination warehouse receiving batch',('OUTBOUND_BATCH',)),
 ('VERIFYING_CARD_INFORMATION','10','Verifying card information',('CARD',)),
 ('PREPARING_DELIVERY_TO_GRADER','11','Preparing delivery to grader',('OUTBOUND_BATCH',)),
 ('HANDING_OVER_TO_GRADER','12','Handing over to grader',('OUTBOUND_BATCH',)),
 ('GRADING_IN_PROGRESS','13','Grading in progress',('OUTBOUND_BATCH',)),
 ('RECEIVING_GRADED_CARDS','14','Receiving graded cards',('OUTBOUND_BATCH',)),
 ('RESULTS_READY','15','Results ready for your review',('SUBMISSION',)),
 ('LISTING_HANDOFF','16A','Listing requested / catalog handoff',('CARD',)),
 ('RETURNING_TO_COUNTRY','16B','Returning to your country',('INTERNATIONAL_RETURN',)),
 ('ARRIVED_HOME_COUNTRY','17','Arrived in your country',('INTERNATIONAL_RETURN',)),
 ('MOVING_LOCAL_WAREHOUSE','18','Moving to local warehouse',('INTERNATIONAL_RETURN',)),
 ('RECEIVED_LOCAL_WAREHOUSE','19','Received at local warehouse',('INTERNATIONAL_RETURN',)),
 ('ON_THE_WAY_TO_OWNER','20','On the way to you',('OWNER_RETURN',)),
 ('DELIVERED_TO_OWNER','21','Delivered to you',('OWNER_RETURN',)),
 ('JOURNEY_COMPLETED','22','Journey completed',('SUBMISSION',)),
 ('STORAGE','STORAGE','Storage and extensions',('SUBMISSION',)),
 ('CANCELLED','CANCELLED','Submission cancelled or rejected',('SUBMISSION',)),
)
KEYS = {row[0]: row for row in CATALOG}
LINEAR = [row[0] for row in CATALOG[:15]]
RETURN_PATH = ['RETURNING_TO_COUNTRY','ARRIVED_HOME_COUNTRY','MOVING_LOCAL_WAREHOUSE',
               'RECEIVED_LOCAL_WAREHOUSE','ON_THE_WAY_TO_OWNER','DELIVERED_TO_OWNER']
NEXT = {'NOT_RECORDED': ['REQUEST_RECEIVED'], **{a:[b] for a,b in zip(LINEAR,LINEAR[1:])},
        'RESULTS_READY':['LISTING_HANDOFF','RETURNING_TO_COUNTRY','STORAGE'],
        **{a:[b] for a,b in zip(RETURN_PATH,RETURN_PATH[1:])},
        'LISTING_HANDOFF':['JOURNEY_COMPLETED'], 'DELIVERED_TO_OWNER':['JOURNEY_COMPLETED'],
        'STORAGE':['JOURNEY_COMPLETED']}


def config():
    return settings.POLICY['grading_journey']


def actor(request, staff=False, write=False, lock=False):
    user = current_actor(request, lock=lock)
    if not settings.POLICY['grading_submissions']['enabled'] or write and not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if staff:
        permission = 'grading.manage_grading_journeys' if write else 'grading.view_grading_journeys'
        if user.role != 'ADMIN' or not user.has_perm(permission):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def can_adopt(prior, milestone):
    def rank(code):
        if code=='NOT_RECORDED':return 0
        if code=='CANCELLED':return 23
        number=KEYS[code][1]
        return 16 if number=='STORAGE' else int(number.rstrip('AB'))
    return prior not in ('JOURNEY_COMPLETED','CANCELLED') and rank(milestone)>rank(prior)


def fingerprint(value):
    return salted_hmac('fuzzy-pancake.gradesubmit.v1', json.dumps(value,sort_keys=True,separators=(',',':')),algorithm='sha256').hexdigest()


def roots(scope_kind, scope_id, card_references=None, milestone=None):
    """Resolve actual source membership; no owner, batch manifest or wallet selector is accepted."""
    id = identifier(scope_id, 'scopeId')
    refs = card_references
    if scope_kind in ('SUBMISSION','CARD'):
        ids = [id]; source = dict(kind=scope_kind,id=str(id))
    elif scope_kind == 'OUTBOUND_BATCH':
        row = GradingBatch.objects.filter(pk=id).first()
        if row is None:raise DomainError(ErrorCode.NOT_FOUND,'scopeId')
        members = list(row.members.filter(active=True).order_by('submission_id').values('submission_id','receipt_id','cards'))
        ids = [member['submission_id'] for member in members]
        source = dict(kind=scope_kind,id=str(id),revision=row.revision,status=row.status,members=members)
    elif scope_kind == 'INTERNATIONAL_RETURN':
        row = GradingReturnBatch.objects.filter(pk=id,redacted_at__isnull=True).first()
        if row is None or row.private_expires_at and row.private_expires_at<=timezone.now():
            raise DomainError(ErrorCode.NOT_FOUND,'scopeId')
        ids = [member['submission_id'] for member in row.manifest]
        source = dict(kind=scope_kind,id=str(id),revision=row.revision,status=row.status,manifest=row.manifest)
    elif scope_kind == 'OWNER_RETURN':
        row = GradingReturnRequest.objects.filter(pk=id,mode='MANUAL',redacted_at__isnull=True).first()
        if row is None or row.private_expires_at and row.private_expires_at<=timezone.now():raise DomainError(ErrorCode.NOT_FOUND,'scopeId')
        ids = [row.submission_id];source = dict(kind=scope_kind,id=str(id),revision=row.revision,status=row.status)
    else:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'scopeKind')
    if not ids or len(ids)>config()['max_affected'] or len(ids)!=len(set(ids)):
        raise DomainError(ErrorCode.GRADING_JOURNEY_LIMIT)
    if scope_kind=='CARD':
        if not isinstance(refs,(list,tuple)) or len(refs)!=1 or not isinstance(refs[0],str):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'cardReferences')
    elif refs is not None:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'cardReferences')
    rows = list(Submission.objects.filter(pk__in=ids).select_related('journey').order_by('pk'))
    if len(rows)!=len(ids):raise DomainError(ErrorCode.NOT_FOUND,'scopeId')
    if scope_kind=='INTERNATIONAL_RETURN' and milestone in RETURN_PATH:
        rows=[row for row in rows if GradingResultDecision.objects.filter(result=row.grading_results.order_by('-version').first(),decision='CONFIRM',requested_action='RETURN_DOMESTIC').exists()]
        if not rows:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
    targets=[]
    for row in rows:
        declared=[card['reference'] for card in row.cards]
        selected=list(refs) if refs is not None else declared
        if not selected or not set(selected)<=set(declared):raise DomainError(ErrorCode.NOT_FOUND,'cardReferences')
        journey=getattr(row,'journey',None)
        if journey and set(journey.cards)!=set(declared):raise DomainError(ErrorCode.CONFLICT,'cardReferences')
        targets.append((row,journey,selected))
    return source,targets


def snapshot(source, targets, user, milestone, kind):
    """Fingerprint revisions and complete membership so a stale preview cannot select a new cohort."""
    return fingerprint(dict(actor=user.pk,milestone=milestone,kind=kind,source=source,targets=[dict(submission=row.pk,owner=row.owner_id,
        revision=row.revision,journeyRevision=journey.revision if journey else 0,
        cards=refs,stages=journey.cards if journey else {},checks=journey.checks if journey else {})
        for row,journey,refs in targets]))


def preview(request, scope_kind, scope_id, milestone, card_references=None, kind='MILESTONE'):
    user=actor(request,staff=True,write=True)
    if milestone not in KEYS or scope_kind not in KEYS[milestone][3] or kind not in ('MILESTONE','ADOPTED','CHECK_REQUIRED','CHECK_RESOLVED'):raise DomainError(ErrorCode.VALIDATION_INVALID,'milestone')
    if kind in ('CHECK_REQUIRED','CHECK_RESOLVED') and (scope_kind!='CARD' or milestone not in ('CHECKING_CARD_INFORMATION','VERIFYING_CARD_INFORMATION')):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'milestone')
    source,targets=roots(scope_kind,scope_id,card_references,milestone)
    for row,_,_ in targets:
        if access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    affected=[]
    for row,journey,refs in targets:
        issues=[]
        if journey and journey.events.count()>=config()['max_events'] and kind!='CHECK_RESOLVED' and milestone not in ('JOURNEY_COMPLETED','CANCELLED'):
            issues.append(DomainError(ErrorCode.GRADING_JOURNEY_LIMIT).as_dict())
        for ref in refs:
            prior=journey.cards[ref] if journey else 'NOT_RECORDED'
            checks=journey.checks if journey else {}
            try:
                if kind=='CHECK_REQUIRED':
                    if prior in ('NOT_RECORDED','REQUEST_RECEIVED','CANCELLED') or ref in checks:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                    if physical_reference(row,ref) is None:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
                    if milestone=='VERIFYING_CARD_INFORMATION' and prior in LINEAR[:9]:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                elif kind=='CHECK_RESOLVED':
                    if ref not in checks or checks[ref]['milestone']!=milestone:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                else:
                    if kind=='MILESTONE' and milestone in ('JOURNEY_COMPLETED','CANCELLED') and journey and set(journey.cards[value] for value in refs)=={milestone} and not checks:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                    if ref in checks:raise DomainError(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED)
                    if kind=='ADOPTED' and not can_adopt(prior,milestone):raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                    if kind=='MILESTONE' and milestone!='CANCELLED' and not (milestone=='JOURNEY_COMPLETED' and prior=='JOURNEY_COMPLETED') and milestone not in NEXT.get(prior,()):raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                    if milestone=='JOURNEY_COMPLETED' and GradingCase.objects.filter(submission=row,status__in=['OPEN','IN_REVIEW']).exists():raise DomainError(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED)
                    source_fact(row,milestone,ref,source)
            except DomainError as error:
                value=error.as_dict();value['params']={**value['params'],'cardReference':ref};issues.append(value)
        affected.append(dict(submission_id=row.pk,submission_revision=row.revision,journey_revision=journey.revision if journey else 0,
                             card_references=refs,can_record=not issues,blockers=issues))
    return dict(preview_digest=snapshot(source,targets,user,milestone,kind),scope_kind=scope_kind,scope_id=str(scope_id),milestone=milestone,
                can_record=all(value['can_record'] for value in affected),affected=affected)


def physical_reference(row, declared):
    receipt=row.receipts.order_by('-submission_revision').first()
    if receipt is None:return None
    card=next((card for card in receipt.payload['cards'] if card.get('declared_reference')==declared),None)
    return card['reference'] if card else None


def result_fact(row, require_confirmed=False):
    result=row.grading_results.select_related('owner_decision').order_by('-version').first()
    if result is None or result.mode!='MANUAL':raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
    decision=getattr(result,'owner_decision',None)
    if require_confirmed and (row.status!='RESULT_CONFIRMED' or result.unresolved_issues or decision is None or decision.decision!='CONFIRM'):
        raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
    return result,decision


def source_time(row, stage, fact):
    from django.utils.dateparse import parse_datetime
    if 'receiptId' in fact:
        receipt=row.receipts.get(pk=fact['receiptId'])
        return parse_datetime(receipt.payload['received_at'])
    if 'batchId' in fact:
        batch=GradingBatch.objects.get(pk=fact['batchId'])
        if stage in ('GRADING_IN_PROGRESS','RECEIVING_GRADED_CARDS'):return batch.last_observed_at
        return batch.dispatched_at if stage not in ('ADDED_TO_BATCH','PREPARING_DEPARTURE') else batch.created_at
    if 'resultId' in fact:return row.grading_results.get(pk=fact['resultId']).created_at
    if 'returnBatchId' in fact:
        parcel=GradingReturnBatch.objects.get(pk=fact['returnBatchId'])
        return parcel.last_observed_at if stage=='RECEIVED_LOCAL_WAREHOUSE' else parcel.dispatched_at
    if 'ownerReturnId' in fact:return GradingReturnRequest.objects.get(pk=fact['ownerReturnId']).last_observed_at
    if 'holdingId' in fact:return Holding.objects.get(pk=fact['holdingId']).last_observed_at
    if 'listingId' in fact:return GradingListingRequest.objects.get(pk=fact['listingId']).created_at
    return row.created_at


def source_deadline(row, stage, fact):
    if 'batchId' in fact:
        batch=GradingBatch.objects.get(pk=fact['batchId'])
        if stage=='PREPARING_DEPARTURE':return batch.dispatched_at
        if stage in LINEAR[6:12] and batch.status=='DELIVERED':return batch.last_observed_at
    if 'returnBatchId' in fact and stage in RETURN_PATH[:3]:
        parcel=GradingReturnBatch.objects.get(pk=fact['returnBatchId'])
        if parcel.status=='RECEIVED':return parcel.last_observed_at
    return None


def source_fact(row, stage, declared, source):
    """Check actual workflow evidence for the milestone, without changing the source."""
    if row.status in ('CANCELLED','REJECTED') and stage!='CANCELLED':raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
    if stage=='CANCELLED':
        if row.status not in ('CANCELLED','REJECTED'):raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(submissionStatus=row.status)
    if stage=='REQUEST_RECEIVED':return dict(submissionId=row.pk)
    receipt=row.receipts.order_by('-submission_revision').first()
    if stage in ('CARDS_RECEIVED','CHECKING_CARD_INFORMATION','WAITING_FOR_BATCH'):
        if not settings.POLICY['grading_receipts']['enabled'] or receipt is None:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        if stage!='CARDS_RECEIVED' and physical_reference(row,declared) is None:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        if stage=='WAITING_FOR_BATCH' and (receipt.unresolved_issues or not row.events.filter(receipt=receipt,reason='OWNER_CONFIRMED').exists()):
            raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(receiptId=receipt.pk,recordedRevision=receipt.submission_revision)
    member=BatchMember.objects.select_related('batch').filter(submission=row,active=True).first()
    if stage in LINEAR[4:14]:
        if not settings.POLICY['grading_batches']['enabled'] or member is None:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        if source['kind']=='OUTBOUND_BATCH' and str(member.batch_id)!=source['id']:raise DomainError(ErrorCode.CONFLICT,'scopeId')
        batch=member.batch
        allowed={'ADDED_TO_BATCH':('DRAFT','DISPATCHED','IN_TRANSIT','DELAYED','DELIVERED'),
                 'PREPARING_DEPARTURE':('DRAFT','DISPATCHED','IN_TRANSIT','DELAYED','DELIVERED'),
                 'GRADING_IN_PROGRESS':('DELIVERED',),'RECEIVING_GRADED_CARDS':('DELIVERED',)}
        if batch.status not in allowed.get(stage,('DISPATCHED','IN_TRANSIT','DELAYED','DELIVERED')):
            raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(batchId=batch.pk,batchRevision=batch.revision,memberId=member.pk)
    if stage=='RESULTS_READY':
        if not settings.POLICY['grading_results']['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
        result,_=result_fact(row)
        return dict(resultId=result.pk,resultVersion=result.version)
    result,decision=result_fact(row,True)
    if stage=='LISTING_HANDOFF' or stage=='JOURNEY_COMPLETED' and decision.requested_action=='LIST_FOR_SALE':
        if not settings.POLICY['grading_listings']['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
        ref=physical_reference(row,declared)
        request=GradingListingRequest.objects.select_related('product').filter(submission=row,result=result,
            card_snapshot__reference=ref,status__in=['PENDING','APPROVED']).first()
        if request is None or stage=='JOURNEY_COMPLETED' and (request.status!='APPROVED' or request.product_id is None):
            raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(listingId=str(request.pk),listingState='DRAFT_CREATED' if request.product_id else 'REQUESTED',
                    productId=str(request.product_id) if request.product_id else None,publicationVerified=False)
    if stage in RETURN_PATH[:4]:
        if decision.requested_action!='RETURN_DOMESTIC':raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        parcel=GradingReturnBatch.objects.filter(pk=source['id'],redacted_at__isnull=True).first()
        required=('RECEIVED',) if stage=='RECEIVED_LOCAL_WAREHOUSE' else ('DISPATCHED','IN_TRANSIT','DELAYED','RECEIVED')
        if (parcel is None or parcel.status not in required or not member or parcel.outbound_id!=member.batch_id
            or parcel.private_expires_at and parcel.private_expires_at<=timezone.now()):raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(returnBatchId=parcel.pk,returnBatchRevision=parcel.revision)
    if stage in RETURN_PATH[4:] or stage=='JOURNEY_COMPLETED' and decision.requested_action=='RETURN_DOMESTIC':
        if decision.requested_action!='RETURN_DOMESTIC':raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        status='OWNER_CONFIRMED' if stage=='JOURNEY_COMPLETED' else 'DELIVERED' if stage=='DELIVERED_TO_OWNER' else 'IN_TRANSIT'
        parcels=GradingReturnRequest.objects.filter(submission=row,decision=decision,mode='MANUAL',status=status)
        if stage!='JOURNEY_COMPLETED':parcels=parcels.filter(redacted_at__isnull=True)
        parcel=parcels.first()
        if (parcel is None or source['kind']=='OWNER_RETURN' and str(parcel.pk)!=source['id']
            or stage!='JOURNEY_COMPLETED' and parcel.private_expires_at and parcel.private_expires_at<=timezone.now()):raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(ownerReturnId=parcel.pk,ownerReturnRevision=parcel.revision)
    if stage=='STORAGE' or stage=='JOURNEY_COMPLETED' and decision.requested_action=='HOLD':
        if not settings.POLICY['warehouse']['enabled'] or decision.requested_action!='HOLD':raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        holding=Holding.objects.filter(submission=row,result=result).first()
        allowed=('RELEASED',) if stage=='JOURNEY_COMPLETED' else ('REQUESTED','STORED','WITHDRAWAL_REQUESTED','RELEASE_READY','HANDED_OVER')
        if holding is None or holding.status not in allowed:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
        return dict(holdingId=holding.pk,holdingRevision=holding.revision,status=holding.status)
    raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)


def locked_sources(source, targets):
    """Match source writers: batches before submissions, then timeline rows."""
    ids=[row.pk for row,_,_ in targets]
    batch_ids=list(BatchMember.objects.filter(submission_id__in=ids,active=True).values_list('batch_id',flat=True))
    list(GradingBatch.objects.select_for_update().filter(pk__in=batch_ids).order_by('pk'))
    if source['kind']=='INTERNATIONAL_RETURN':
        GradingReturnBatch.objects.select_for_update().get(pk=source['id'])
    list(Submission.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    list(Journey.objects.select_for_update().filter(submission_id__in=ids).order_by('submission_id'))


def phase(cards, checks):
    if cards and set(cards.values())=={'JOURNEY_COMPLETED'} and not checks:return 'COMPLETED'
    if cards and set(cards.values())=={'CANCELLED'}:return 'CANCELLED'
    if not cards or set(cards.values())=={'NOT_RECORDED'}:return 'NOT_STARTED'
    return 'ACTIVE'


def listing_states(journey, row):
    result={}
    if not settings.POLICY['grading_listings']['enabled'] or journey is None or not set(journey.cards.values()) & {'LISTING_HANDOFF','JOURNEY_COMPLETED'}:return result
    receipt=row.receipts.order_by('-submission_revision').first()
    physical={card['reference']:card.get('declared_reference') for card in receipt.payload['cards']} if receipt else {}
    requests=GradingListingRequest.objects.select_related('product').filter(submission=row,status__in=['PENDING','APPROVED'])
    observations=list(journey.events.filter(kind='PUBLICATION_OBSERVED',redacted_at__isnull=True,private_expires_at__gt=timezone.now()).order_by('-pk'))
    for request in requests:
        ref=physical.get(request.card_snapshot['reference'])
        if not ref:continue
        state='DRAFT_CREATED' if request.product_id else 'REQUESTED';date=None
        if request.product_id:
            observation=next((event for event in observations if ref in event.card_references and event.source[ref]['productId']==str(request.product_id)
                and event.source[ref]['productRevision']==request.product.revision),None)
            if observation:
                state='PUBLICATION_OBSERVED' if observation.source[ref]['publiclyVisible'] else 'NOT_PUBLIC_AT_OBSERVATION'
                date=observation.occurred_at
        result[ref]=dict(listing_state=state,publication_observed_at=date)
    return result


def project(journey, row, staff=False):
    cards=journey.cards if journey else {card['reference']:'NOT_RECORDED' for card in row.cards}
    checks=journey.checks if journey else {}
    state=phase(cards,checks)
    listings=listing_states(journey,row)
    return dict(submission_id=row.pk,submission_status=row.status,submission_revision=row.revision,
        revision=journey.revision if journey else 0,status=state if journey else 'NOT_STARTED',
        cards=[dict(reference=ref,milestone=stage,current_milestone=checks.get(ref,{}).get('milestone',stage),
                    check_required=ref in checks,**listings.get(ref,dict(listing_state=None,publication_observed_at=None))) for ref,stage in cards.items()],
        completed_at=journey.completed_at if journey else None,
        has_open_case=GradingCase.objects.filter(submission=row,status__in=['OPEN','IN_REVIEW']).exists() if settings.POLICY['grading_cases']['enabled'] else None,
        source='OPERATOR_MANUAL',provider_verified=False)


def bound(request, submission_id, staff=False):
    user=actor(request,staff)
    rows=Submission.objects.select_related('journey')
    if not staff:rows=rows.filter(owner=user)
    row=rows.filter(pk=identifier(submission_id,'submissionId')).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    return user,row,getattr(row,'journey',None)


def detail(request, submission_id, staff=False):
    _,row,journey=bound(request,submission_id,staff)
    return project(journey,row,staff)


def listing(request, staff=False, first=None, cursor=None, status=None, package_code=None, card_query=None,
            milestone=None, check_required=None, outbound_batch_id=None, international_return_id=None, owner_return_id=None):
    """Owner/admin queues with scoped signed keyset pagination and count before cursor."""
    from django.core import signing
    user=actor(request,staff);size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    rows=Submission.objects.select_related('journey')
    if not staff:rows=rows.filter(owner=user)
    if status is not None:
        if status=='NOT_STARTED':rows=rows.filter(Q(journey__isnull=True)|Q(journey__phase='NOT_STARTED'))
        elif status=='COMPLETED':rows=rows.filter(journey__completed_at__isnull=False)
        elif status=='ACTIVE':rows=rows.filter(journey__phase='ACTIVE').exclude(status__in=['CANCELLED','REJECTED'])
        elif status=='CANCELLED':rows=rows.filter(status__in=['CANCELLED','REJECTED'])
        else:raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
    if package_code is not None:
        value=intake.text(package_code,'packageCode',64);rows=rows.filter(package_snapshot__code=value)
    if card_query is not None:
        value=intake.text(card_query,'cardQuery',150);rows=rows.filter(cards__icontains=value)
    if milestone is not None:
        import re
        if milestone not in (*KEYS,'NOT_RECORDED'):raise DomainError(ErrorCode.VALIDATION_INVALID,'milestone')
        matching=Q(journey__cards__regex=r':\s*"'+re.escape(milestone)+'"')
        rows=rows.filter(matching|Q(journey__isnull=True)) if milestone=='NOT_RECORDED' else rows.filter(matching)
    if check_required is not None:
        if type(check_required) is not bool:raise DomainError(ErrorCode.VALIDATION_INVALID,'checkRequired')
        rows=rows.exclude(journey__checks={}).filter(journey__isnull=False) if check_required else rows.filter(Q(journey__checks={})|Q(journey__isnull=True))
    if outbound_batch_id is not None:rows=rows.filter(batch_members__batch_id=identifier(outbound_batch_id,'outboundBatchId')).distinct()
    if international_return_id is not None:rows=rows.filter(batch_members__batch__return_batch__id=identifier(international_return_id,'internationalReturnId')).distinct()
    if owner_return_id is not None:rows=rows.filter(return_requests__id=identifier(owner_return_id,'ownerReturnId')).distinct()
    context=dict(actor=user.pk,staff=staff,status=status,package=package_code,card=card_query,
        milestone=milestone,checks=check_required,outbound=outbound_batch_id,inbound=international_return_id,parcel=owner_return_id)
    count=rows.count()
    if cursor is not None:
        if not isinstance(cursor,str) or not 1<=len(cursor)<=2048:raise DomainError(ErrorCode.VALIDATION_INVALID,'cursor')
        try:
            value=signing.loads(cursor,salt='gradesubmit.queue.v1')
            if value['scope']!=context:raise ValueError
            before=identifier(str(value['last']),'cursor')
        except (signing.BadSignature,ValueError,KeyError,TypeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'cursor') from None
        rows=rows.filter(pk__lt=before)
    batch=list(rows.order_by('-pk')[:size+1]);more=len(batch)>size;items=batch[:size]
    end=signing.dumps(dict(scope=context,last=items[-1].pk),salt='gradesubmit.queue.v1') if more else None
    return dict(items=[project(getattr(row,'journey',None),row,staff) for row in items],total_count=count,has_next_page=more,next_cursor=end)


def history(request, submission_id, staff=False, first=None, before_id=None):
    _,row,journey=bound(request,submission_id,staff)
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    rows=Event.objects.filter(journey=journey).select_related('command') if journey else Event.objects.none()
    count=rows.count()
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-pk')[:size+1]);items=[]
    for event in batch[:size]:
        expired=event.redacted_at is not None or event.private_expires_at<=timezone.now()
        value=dict(id=event.pk,kind=event.kind,milestone=event.milestone,revision=event.revision,card_references=event.card_references,
            occurred_at=event.occurred_at,recorded_at=event.created_at,public_message='' if expired else event.public_message,is_redacted=expired,private_expires_at=event.private_expires_at,
            source_kind=event.command.scope_kind,source_id=str(event.command.scope_id),capacity=event.command.capacity)
        if staff:value.update(actor_id=event.command.actor_id,internal_note='' if expired else event.internal_note,reason='' if expired else event.reason,
                              evidence_reference=None if expired else event.evidence_reference,before=event.before,after=event.after,source=event.source)
        items.append(value)
    return dict(items=items,total_count=count,has_next_page=len(batch)>size,end_id=items[-1]['id'] if items else None)


@transaction.atomic
def record(request, scope_kind, scope_id, milestone, preview_digest, client_reference, occurred_at,
           operations_confirmed, evidence_reference, public_message, internal_note='', reason='',
           kind='MILESTONE', card_references=None):
    """Commit a fully previewed fanout, or an explicit per-card inspection latch, atomically."""
    user=actor(request,True,True)
    source,targets=roots(scope_kind,scope_id,card_references,milestone)
    # Lock all participants before source/aggregate locks; no later reverse user lock.
    list(User.objects.select_for_update().filter(pk__in={user.pk,*[row.owner_id for row,_,_ in targets]}).order_by('pk'))
    user=actor(request,True,True)
    for row,_,_ in targets:
        if access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    nonce=batches.reference(client_reference)
    if operations_confirmed is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED)
    evidence=batches.reference(evidence_reference)
    if (not isinstance(occurred_at,datetime) or timezone.is_naive(occurred_at) or not timezone.now()-timedelta(days=config()['lookback_days'])<=occurred_at<=timezone.now()):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
    if milestone not in KEYS or kind not in ('MILESTONE','ADOPTED','CHECK_REQUIRED','CHECK_RESOLVED'):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'milestone')
    if kind in ('MILESTONE','ADOPTED') and scope_kind not in KEYS[milestone][3]:raise DomainError(ErrorCode.VALIDATION_INVALID,'scopeKind')
    if kind in ('CHECK_REQUIRED','CHECK_RESOLVED') and (scope_kind!='CARD' or milestone not in ('CHECKING_CARD_INFORMATION','VERIFYING_CARD_INFORMATION')):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'milestone')
    message=intake.text(public_message,'publicMessage',config()['text_max_length'])
    note=intake.text(internal_note,'internalNote',config()['text_max_length'],empty=True)
    why=intake.text(reason,'reason',config()['text_max_length'],empty=kind=='MILESTONE')
    hashed=fingerprint([scope_kind,str(scope_id),milestone,preview_digest,occurred_at.astimezone(utc.utc).isoformat(),
                        str(evidence),message,note,why,kind,card_references])
    old=Command.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return dict(command_id=old.pk,recorded=False,affected=old.affected)
    locked_sources(source,targets)
    source,targets=roots(scope_kind,scope_id,card_references,milestone)
    if not isinstance(preview_digest,str) or not constant_time_compare(snapshot(source,targets,user,milestone,kind),preview_digest):
        raise DomainError(ErrorCode.CONFLICT,'previewDigest')
    command=Command.objects.create(actor=user,client_reference=nonce,digest=hashed,operation=kind,
        capacity='OPERATOR',scope_kind=scope_kind,scope_id=identifier(scope_id),affected=[row.pk for row,_,_ in targets])
    for row,journey,refs in targets:
        if occurred_at<row.created_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
        new=journey is None
        if journey is None:
            if kind!='ADOPTED' and (kind!='MILESTONE' or milestone not in ('REQUEST_RECEIVED','CANCELLED')):raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
            journey=Journey.objects.create(submission=row,cards={card['reference']:'NOT_RECORDED' for card in row.cards})
        if journey.events.count()>=config()['max_events'] and kind!='CHECK_RESOLVED' and milestone not in ('JOURNEY_COMPLETED','CANCELLED'):
            raise DomainError(ErrorCode.GRADING_JOURNEY_LIMIT)
        if kind=='MILESTONE' and milestone in ('JOURNEY_COMPLETED','CANCELLED') and set(journey.cards[ref] for ref in refs)=={milestone} and not journey.checks:
            raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
        before=dict(cards=dict(journey.cards),checks=dict(journey.checks))
        facts={}
        for ref in refs:
            prior=journey.cards[ref]
            latest=journey.events.exclude(kind__in=['OWNER_ACTION','PUBLICATION_OBSERVED']).filter(card_references__contains=[ref]).order_by('-pk').first() if transaction.get_connection().vendor=='postgresql' else next((event for event in journey.events.exclude(kind__in=['OWNER_ACTION','PUBLICATION_OBSERVED']).order_by('-pk') if ref in event.card_references),None)
            if latest and occurred_at<latest.occurred_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
            if kind=='CHECK_REQUIRED':
                if prior in ('NOT_RECORDED','REQUEST_RECEIVED','CANCELLED') or ref in journey.checks:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                if physical_reference(row,ref) is None:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
                if milestone=='VERIFYING_CARD_INFORMATION' and prior in LINEAR[:9]:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                if prior=='JOURNEY_COMPLETED':
                    _,decision=result_fact(row,True)
                    journey.cards[ref]={'RETURN_DOMESTIC':'DELIVERED_TO_OWNER','LIST_FOR_SALE':'LISTING_HANDOFF','HOLD':'STORAGE'}[decision.requested_action]
                journey.checks[ref]=dict(milestone=milestone,requiredAt=occurred_at.isoformat(),commandId=command.pk)
            elif kind=='CHECK_RESOLVED':
                check=journey.checks.get(ref)
                if check is None or check['milestone']!=milestone:raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                facts[ref]=dict(resolvesCommandId=check['commandId']);del journey.checks[ref]
            else:
                if ref in journey.checks:raise DomainError(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED)
                if kind=='ADOPTED' and not can_adopt(prior,milestone):raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                if kind!='ADOPTED' and milestone!='CANCELLED' and not (milestone=='JOURNEY_COMPLETED' and prior=='JOURNEY_COMPLETED') and milestone not in NEXT.get(prior,()):raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
                if milestone=='JOURNEY_COMPLETED' and GradingCase.objects.filter(submission=row,status__in=['OPEN','IN_REVIEW']).exists():
                    raise DomainError(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED)
                facts[ref]=source_fact(row,milestone,ref,source)
                minimum=source_time(row,milestone,facts[ref])
                if minimum and occurred_at<minimum:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
                maximum=source_deadline(row,milestone,facts[ref])
                if maximum and occurred_at>maximum:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
                journey.cards[ref]=milestone
        if not new:journey.revision+=1
        journey.phase=phase(journey.cards,journey.checks)
        journey.completed_at=timezone.now() if set(journey.cards.values())=={'JOURNEY_COMPLETED'} and not journey.checks else None
        journey.save(update_fields=['cards','checks','revision','phase','completed_at','updated_at'])
        event=Event.objects.create(journey=journey,command=command,revision=journey.revision,kind=kind,milestone=milestone,
            card_references=refs,before=before,after=dict(cards=journey.cards,checks=journey.checks),source=facts,
            occurred_at=occurred_at,public_message=message,internal_note=note,reason=why,evidence_reference=evidence,private_expires_at=private_expiry())
        from apps.notifications.grading_events import recorded
        recorded(event,row)
    return dict(command_id=command.pk,recorded=True,affected=command.affected)


def command_result(request, client_reference):
    user=actor(request,True)
    command=Command.objects.filter(actor=user,client_reference=batches.reference(client_reference)).first()
    if command is None:raise DomainError(ErrorCode.NOT_FOUND,'clientReference')
    return dict(command_id=command.pk,operation=command.operation,capacity=command.capacity,
                affected=command.affected,created_at=command.created_at)


def private_expiry():
    """Event details expire from actual recording, independently of business custody."""
    return timezone.now()+timedelta(days=config()['detail_retention_days'])


def prune_events():
    """Redact expired text and evidence in one bounded batch; retain state and actor audit."""
    now=timezone.now()
    with transaction.atomic():
        ids=list(Event.objects.select_for_update().filter(redacted_at__isnull=True,private_expires_at__lte=now)
                 .order_by('pk').values_list('pk',flat=True)[:config()['cleanup_batch_size']])
        return Event.objects.filter(pk__in=ids).update(public_message='',internal_note='',reason='',evidence_reference=None,redacted_at=now)
