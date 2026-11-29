# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-authorized actual custody and agreed storage periods; never automatic charges or external writes."""
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from apps.core import provenance as pr
from apps.grading import submissions as intake
from apps.grading.models import Submission
from apps.grading.contract import CURRENCY_SCALES
from .models import Holding, Extension, StorageEvent

OWNER={'CANCEL':('REQUESTED','CANCELLED'),'REQUEST_WITHDRAWAL':('STORED','WITHDRAWAL_REQUESTED'),
       'CANCEL_WITHDRAWAL':('WITHDRAWAL_REQUESTED','STORED'),'CONFIRM_RELEASE':('HANDED_OVER','RELEASED')}
STAFF={'RECEIVE':('REQUESTED','STORED'),'REJECT_INTAKE':('REQUESTED','CANCELLED'),
       'READY_FOR_RELEASE':('WITHDRAWAL_REQUESTED','RELEASE_READY'),'HAND_OVER':('RELEASE_READY','HANDED_OVER')}


def config():return settings.POLICY['warehouse']


def reference(value,field='clientReference'):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def actor(request,permission=None,lock=False):
    current=require_user(request);user=(User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if permission and (user.role!='ADMIN' or not user.has_perm('warehouse.'+permission)):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def fingerprint(value):return salted_hmac('cxtra.storage.v1',json.dumps(value,sort_keys=True,separators=(',',':')),algorithm='sha256').hexdigest()


def money(value,currency):return format(Decimal(value).quantize(Decimal(1).scaleb(-CURRENCY_SCALES[currency])),'f')


def source(submission,user):
    """Only an owner's actual confirmed HOLD choice may enter storage."""
    from apps.grading.postgrading import confirmed_result
    return confirmed_result(submission,user,'HOLD',ErrorCode.STORAGE_STATE)


def contract(submission,result):
    p=config();currency=submission.currency
    if currency not in CURRENCY_SCALES or len(result.payload['cards'])>p['max_cards']:raise DomainError(ErrorCode.STORAGE_LIMIT)
    rate=money(p['daily_fee_'+currency.lower()],currency)
    return dict(terms_version=p['terms_version'],terms=p['terms'],currency=currency,daily_fee=rate,fee_basis='PER_HOLDING_DAY',
        initial_days=p['initial_days'],free_days=p['free_days'],initial_fee=money(Decimal(rate)*(p['initial_days']-p['free_days']),currency),
        max_extension_days=p['max_extension_days'],max_total_days=p['max_total_days'],max_extensions=p['max_extensions'],max_events=p['max_events'])


def offer(request,submission_id):
    user=actor(request);row=Submission.objects.filter(pk=identifier(submission_id,'submissionId'),owner=access.owner(user)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    result=source(row,user);terms=contract(row,result)
    return dict(submission_id=row.pk,result_id=result.pk,submission_revision=row.revision,contract=terms,
        terms_digest=fingerprint([user.pk,row.pk,result.pk,row.revision,terms]),source='MANUAL_STORAGE_OFFER',is_demo=False,payment_collected=False)


def alive(row):
    if row.redacted_at is not None or (row.private_expires_at is not None and row.private_expires_at<=timezone.now()):raise DomainError(ErrorCode.STORAGE_EXPIRED)


def lookup(id,user,staff=False,lock=False):
    rows=Holding.objects.select_for_update() if lock else Holding.objects
    if not staff:rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if staff and access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    access.require_target_id(row.submission_id)
    alive(row);return row


def project(row,staff=False,detail=True):
    value=dict(id=row.pk,submission_id=row.submission_id,result_id=row.result_id,status=row.status,revision=row.revision,
        currency=row.currency,agreed_fee_total=money(row.agreed_fee_total,row.currency),total_days=row.total_days,
        stored_at=row.stored_at,ends_at=row.ends_at,last_observed_at=row.last_observed_at,
        overdue=row.ends_at is not None and row.ends_at<=timezone.now() and row.status not in ('RELEASED','CANCELLED'),
        closed_at=row.closed_at,private_expires_at=row.private_expires_at,created_at=row.created_at,
        source='MANUAL_WAREHOUSE',is_demo=False,payment_collected=False,automatic_overdue_fee=False)
    if staff:value.update(owner_id=row.owner_id,internal_location=row.internal_location)
    if detail:
        value.update(cards=row.cards,contract=row.contract,
            extensions=[dict(id=e.pk,days=e.days,fee=money(e.fee,row.currency),status=e.status,revision=e.revision,
                original_ends_at=e.original_ends_at,proposed_ends_at=e.proposed_ends_at,message=e.message,created_at=e.created_at,closed_at=e.closed_at) for e in row.extensions.order_by('created_at')],
            events=[dict(action=e.action,status=e.status,revision=e.revision,extension_id=e.extension_id,ends_at=e.ends_at,
                agreed_fee_total=money(e.agreed_fee_total,row.currency),occurred_at=e.occurred_at,created_at=e.created_at,message=e.message,
                actor_id=e.actor_id if staff else None,internal_note=e.internal_note if staff else None,evidence_reference=e.evidence_reference if staff else None) for e in row.events.order_by('revision')])
    return value


def detail(request,id,staff=False):return project(lookup(id,actor(request,'view_storage' if staff else None),staff),staff)


def listing(request,staff=False,before_id=None,status=None):
    user=actor(request,'view_storage' if staff else None)
    rows=Holding.objects.filter(redacted_at__isnull=True).exclude(private_expires_at__lte=timezone.now())
    rows=rows if staff and access.fuzcake_operator(user,user.pk) else rows.exclude(owner=user) if staff else rows.filter(owner=access.owner(user))
    if status is not None:
        if status not in ('REQUESTED','STORED','WITHDRAWAL_REQUESTED','RELEASE_READY','HANDED_OVER','RELEASED','CANCELLED'):raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    size=config()['page_size'];values=list(rows.order_by('-pk')[:size+1])
    return dict(items=[project(row,staff,False) for row in values[:size]],has_next_page=len(values)>size,end_id=values[min(size,len(values))-1].pk if values else None)


def append(row,user,nonce,digest,action,message='',note='',evidence=None,extension=None,occurred_at=None):
    StorageEvent.objects.create(holding=row,actor=user,client_reference=nonce,digest=digest,action=action,status=row.status,
        revision=row.revision,ends_at=row.ends_at,agreed_fee_total=row.agreed_fee_total,occurred_at=occurred_at or timezone.now(),
        message=message,internal_note=note,evidence_reference=evidence,extension=extension)


def replay(row,user,nonce,digest):
    old=StorageEvent.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.holding_id!=row.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return True
    return False


@transaction.atomic
def create(request,submission_id,client_reference,expected_submission_revision,terms_digest,operations_confirmed):
    """Bind explicit owner consent to the current frozen fee offer; no custody or fees accrue before operator receipt."""
    user=actor(request,lock=True);pr.gate('MANUAL');pr.ack(operations_confirmed);nonce=reference(client_reference)
    id=identifier(submission_id,'submissionId');terms_digest=intake.text(terms_digest,'termsDigest',64)
    digest=fingerprint([user.pk,'CREATE',id,expected_submission_revision,terms_digest])
    old=Holding.objects.filter(owner=access.owner(user),client_reference=nonce).first()
    if old:
        alive(old)
        if old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(old),False
    if StorageEvent.objects.filter(actor=user,client_reference=nonce).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
    submission=Submission.objects.select_for_update().filter(pk=id,owner=access.owner(user)).first()
    if submission is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    intake.revision(submission,expected_submission_revision);result=source(submission,user);terms=contract(submission,result)
    if terms_digest!=fingerprint([user.pk,id,result.pk,submission.revision,terms]):raise DomainError(ErrorCode.CONFLICT,'termsDigest')
    if Holding.objects.filter(submission=submission).exclude(status='CANCELLED').exists():raise DomainError(ErrorCode.STORAGE_STATE)
    if Holding.objects.filter(owner=access.owner(user),redacted_at__isnull=True).count()>=config()['max_holdings_per_owner']:raise DomainError(ErrorCode.STORAGE_LIMIT)
    cards=[{k:c[k] for k in ('reference','name','outcome','grade','certificate_number')} for c in result.payload['cards']]
    row=Holding.objects.create(submission=submission,result=result,owner=access.owner(user),client_reference=nonce,digest=digest,contract=terms,
        cards=cards,currency=submission.currency,total_days=terms['initial_days'])
    append(row,user,nonce,digest,'REQUESTED');return project(row),True


@transaction.atomic
def change(request,id,client_reference,expected_revision,action,operations_confirmed,staff=False,observed_at=None,
           message='',internal_note='',internal_location='',evidence_reference=None):
    """Record actual custody stages; owner release rights and terminal completion are not blocked by event quotas."""
    user=actor(request,'manage_storage' if staff else None,lock=True);pr.ack(operations_confirmed)
    row=lookup(id,user,staff,True);nonce=reference(client_reference);mapping=STAFF if staff else OWNER
    if action not in mapping:raise DomainError(ErrorCode.VALIDATION_INVALID,'action')
    evidence=pr.evidence(evidence_reference,'MANUAL') if staff else None
    if staff:
        if not isinstance(observed_at,datetime) or timezone.is_naive(observed_at) or observed_at>timezone.now() or observed_at<row.created_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'observedAt')
    elif observed_at is not None or internal_note or internal_location or evidence_reference is not None:raise DomainError(ErrorCode.VALIDATION_INVALID,'input')
    message=intake.text(message,'message',config()['message_max_length'],empty=not staff);note=intake.text(internal_note,'internalNote',config()['message_max_length'],empty=True)
    location=intake.text(internal_location,'internalLocation',config()['location_max_length'],empty=action!='RECEIVE')
    if action!='RECEIVE' and location:raise DomainError(ErrorCode.VALIDATION_INVALID,'internalLocation')
    digest=fingerprint([user.pk,action,row.pk,expected_revision,observed_at.isoformat() if observed_at else None,message,note,location,str(evidence) if evidence else None])
    if replay(row,user,nonce,digest):return project(row,staff),False
    intake.revision(row,expected_revision)
    if row.status!=mapping[action][0] or row.extensions.filter(status='PENDING').exists():raise DomainError(ErrorCode.STORAGE_STATE)
    if action=='CANCEL_WITHDRAWAL' and row.events.count()>=min(config()['max_events'],row.contract['max_events']):raise DomainError(ErrorCode.STORAGE_LIMIT)
    if staff and row.last_observed_at is not None and observed_at<row.last_observed_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'observedAt')
    if action=='RECEIVE':
        pr.gate('MANUAL');owner=User.objects.get(pk=row.owner_id)
        if not owner.is_active:raise DomainError(ErrorCode.STORAGE_STATE)
        result=source(Submission.objects.get(pk=row.submission_id),owner)
        if result.pk!=row.result_id or observed_at<parse_datetime(result.payload['received_at']):raise DomainError(ErrorCode.STORAGE_STATE)
        row.stored_at=observed_at;row.ends_at=observed_at+timedelta(days=row.contract['initial_days']);row.internal_location=location
        row.agreed_fee_total=Decimal(row.contract['initial_fee'])
    row.status=mapping[action][1];row.revision+=1;row.last_observed_at=observed_at or timezone.now()
    if row.status in ('RELEASED','CANCELLED'):
        row.closed_at=timezone.now();row.private_expires_at=row.closed_at+timedelta(days=config()['closed_retention_days'])
    row.save();append(row,user,nonce,digest,action,message,note,evidence,occurred_at=row.last_observed_at);return project(row,staff),True


@transaction.atomic
def extend(request,id,client_reference,expected_revision,days,accepted_fee,operations_confirmed):
    """Request a fixed-price extension under the already accepted rate; approval alone changes the contract end and total."""
    user=actor(request,lock=True);pr.gate('MANUAL');pr.ack(operations_confirmed);row=lookup(id,user,False,True)
    nonce=reference(client_reference)
    if type(days) is not int or not 1<=days<=row.contract['max_extension_days']:raise DomainError(ErrorCode.VALIDATION_INVALID,'days')
    accepted_fee=intake.text(accepted_fee,'acceptedFee',32);fee=money(Decimal(row.contract['daily_fee'])*days,row.currency)
    digest=fingerprint([user.pk,'EXTEND',row.pk,expected_revision,days,accepted_fee])
    if replay(row,user,nonce,digest):return project(row),False
    intake.revision(row,expected_revision)
    if accepted_fee!=fee:raise DomainError(ErrorCode.CONFLICT,'acceptedFee')
    if row.status!='STORED' or row.ends_at<=timezone.now() or row.extensions.filter(status='PENDING').exists():raise DomainError(ErrorCode.STORAGE_STATE)
    if (row.total_days+days>row.contract['max_total_days'] or row.extensions.count()>=min(config()['max_extensions'],row.contract['max_extensions'])
        or row.events.count()>=min(config()['max_events'],row.contract['max_events'])):raise DomainError(ErrorCode.STORAGE_LIMIT)
    extension=Extension.objects.create(holding=row,client_reference=nonce,digest=digest,days=days,fee=Decimal(fee),original_ends_at=row.ends_at,proposed_ends_at=row.ends_at+timedelta(days=days))
    row.revision+=1;row.save(update_fields=['revision']);append(row,user,nonce,digest,'EXTENSION_REQUESTED',extension=extension)
    return project(row),True


@transaction.atomic
def review_extension(request,id,extension_id,client_reference,expected_revision,expected_extension_revision,decision,
                     operations_confirmed,staff=False,message='',evidence_reference=None):
    """Approve/reject an extension or let its owner withdraw; case, agreed fees and custody audit commit together."""
    user=actor(request,'manage_storage' if staff else None,lock=True);pr.ack(operations_confirmed);row=lookup(id,user,staff,True)
    nonce=reference(client_reference);extension_reference=reference(extension_id,'extensionId')
    evidence=pr.evidence(evidence_reference,'MANUAL') if staff else None
    if decision not in (('APPROVED','REJECTED') if staff else ('WITHDRAWN',)):raise DomainError(ErrorCode.VALIDATION_INVALID,'decision')
    if not staff and evidence_reference is not None:raise DomainError(ErrorCode.VALIDATION_INVALID,'evidenceReference')
    message=intake.text(message,'message',config()['message_max_length'],empty=not staff)
    digest=fingerprint([user.pk,'REVIEW_EXTENSION',row.pk,str(extension_reference),expected_revision,expected_extension_revision,decision,message,str(evidence) if evidence else None])
    if replay(row,user,nonce,digest):return project(row,staff),False
    extension=row.extensions.select_for_update().filter(pk=extension_reference).first()
    if extension is None:raise DomainError(ErrorCode.NOT_FOUND,'extensionId')
    intake.revision(row,expected_revision)
    if type(expected_extension_revision) is not int or expected_extension_revision<1:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedExtensionRevision')
    if extension.revision!=expected_extension_revision:raise DomainError(ErrorCode.CONFLICT,'expectedExtensionRevision')
    if extension.status!='PENDING' or row.status!='STORED':raise DomainError(ErrorCode.STORAGE_STATE)
    if decision=='APPROVED':
        pr.gate('MANUAL')
        if not User.objects.filter(pk=row.owner_id,is_active=True).exists() or extension.original_ends_at!=row.ends_at or extension.proposed_ends_at<=timezone.now():raise DomainError(ErrorCode.STORAGE_STATE)
        row.ends_at=extension.proposed_ends_at;row.total_days+=extension.days;row.agreed_fee_total+=extension.fee
    extension.status=decision;extension.revision+=1;extension.closed_at=timezone.now();extension.message=message;extension.save()
    row.revision+=1;row.save(update_fields=['revision','ends_at','total_days','agreed_fee_total'])
    append(row,user,nonce,digest,'EXTENSION_'+decision,message,evidence=evidence,extension=extension)
    return project(row,staff),True


def prune():
    """Redact only expired terminal private data; never expire active custody or invent storage fees."""
    ids=list(Holding.objects.filter(private_expires_at__lte=timezone.now(),redacted_at__isnull=True).order_by('private_expires_at').values_list('pk',flat=True)[:config()['cleanup_batch_size']])
    count=0
    for id in ids:
        with transaction.atomic():
            row=Holding.objects.select_for_update().filter(pk=id,private_expires_at__lte=timezone.now(),redacted_at__isnull=True).first()
            if row:
                row.cards=[];row.internal_location='';row.digest='';row.redacted_at=timezone.now();row.save(update_fields=['cards','internal_location','digest','redacted_at'])
                row.events.update(message='',internal_note='',evidence_reference=None,digest='');row.extensions.update(message='',digest='');count+=1
    return count
