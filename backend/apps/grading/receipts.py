# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned physical receipt, explicit discrepancy resolution and owner confirmation."""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from apps.accounts.administration import identifier
from . import services as guide, submissions as intake
from .models import Submission, SubmissionEvent, IntakeReceipt, IntakeImage
from .receipt_images import project as image_projection

STATES=('READY_TO_SEND','RECEIPT_REVIEW','RECEIPT_DISPUTED')
ISSUES=('MISSING_CARDS','UNEXPECTED_CARDS','IDENTITY_MISMATCH','CARD_CONDITION','PACKAGE_CONDITION','PACKING_LIST_MISSING')
FIELDS={'handover_method','received_at','package_condition','label_note','packing_list_present','document_notes',
        'package_image_id','label_image_id','packing_list_image_id','cards','resolved_issues','resolution_note'}
CARD_FIELDS={'reference','declared_reference','name','set_name','number','language','notes','condition','identity_matches','front_image_id','back_image_id'}


def config():return settings.POLICY['grading_receipts']


def gate():
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)


def bound(request,id,staff=False,lock=False):
    """Separate warehouse permission from pre-shipping reviewer and guide management permissions."""
    user=intake.actor(request,lock=lock);gate()
    if staff and (user.role!='ADMIN' or not user.has_perm('grading.receive_grading_cards')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    rows=Submission.objects.select_for_update() if lock else Submission.objects
    if not staff:rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if staff and access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    access.require_target(row)
    return user,row


def writable(row):
    if row.status not in STATES:raise DomainError(ErrorCode.GRADING_SUBMISSION_STATE,'id')


def image_id(value,optional=False):
    return None if value is None and optional else identifier(value,'imageId')


def normalized(row,values):
    """Validate declared-to-received mapping and fixed-role private evidence references."""
    if set(values)!=FIELDS:guide.invalid('input')
    v=dict(values);p=config();now=timezone.now();date=v['received_at']
    if not isinstance(date,datetime) or timezone.is_naive(date) or not now-timedelta(days=p['receipt_lookback_days'])<=date<=now:
        guide.invalid('received_at')
    if v['handover_method'] not in ('COURIER','DIRECT'):guide.invalid('handover_method')
    if v['package_condition'] not in ('INTACT','DAMAGED','OPENED'):guide.invalid('package_condition')
    if type(v['packing_list_present']) is not bool:guide.invalid('packing_list_present')
    for key in ('label_note','document_notes','resolution_note'):
        v[key]=intake.text(v[key],key,p['text_max_length'],empty=True)
    if v['handover_method']=='COURIER' and not v['label_note']:guide.invalid('label_note')
    if v['handover_method']=='COURIER' and not v['packing_list_present'] and not v['document_notes']:guide.invalid('document_notes')
    v['package_image_id']=image_id(v['package_image_id'])
    v['label_image_id']=image_id(v['label_image_id'],True)
    v['packing_list_image_id']=image_id(v['packing_list_image_id'],True)
    if v['handover_method']=='COURIER' and v['label_image_id'] is None:guide.invalid('label_image_id')
    if v['packing_list_present']!=(v['packing_list_image_id'] is not None):guide.invalid('packing_list_image_id')
    evidence=[(v['package_image_id'],'PACKAGE','')]
    if v['label_image_id'] is not None:evidence.append((v['label_image_id'],'LABEL',''))
    if v['packing_list_image_id'] is not None:evidence.append((v['packing_list_image_id'],'PACKING_LIST',''))
    cards=v['cards']
    if not isinstance(cards,(list,tuple)) or len(cards)>p['max_cards']:guide.invalid('cards')
    expected={c['reference']:c for c in row.cards};seen=set();matched=set();actual=[];issues=set()
    for card in cards:
        if not isinstance(card,dict) or set(card)!=CARD_FIELDS:guide.invalid('cards')
        item={k:intake.text(card[k],'cards',limit,empty=k not in ('reference','name')) for k,limit in intake.CARD_LIMITS.items()}
        if item['reference'] in seen:guide.invalid('cards')
        seen.add(item['reference']);declared=card['declared_reference']
        if declared is not None:
            declared=intake.text(declared,'declared_reference',64)
            if declared not in expected or declared in matched:guide.invalid('declared_reference')
            matched.add(declared)
        else:issues.add('UNEXPECTED_CARDS')
        if type(card['identity_matches']) is not bool:guide.invalid('identity_matches')
        if card['condition'] not in ('AS_DECLARED','DIFFERENT','DAMAGED'):guide.invalid('condition')
        item.update(declared_reference=declared,identity_matches=card['identity_matches'],condition=card['condition'],
            front_image_id=image_id(card['front_image_id']),back_image_id=image_id(card['back_image_id']))
        if not card['identity_matches'] or (declared and any(expected[declared][k] and expected[declared][k]!=item[k] for k in ('name','set_name','number','language'))):
            issues.add('IDENTITY_MISMATCH')
        if card['condition']!='AS_DECLARED':issues.add('CARD_CONDITION')
        evidence.extend([(item['front_image_id'],'FRONT',item['reference']),(item['back_image_id'],'BACK',item['reference'])]);actual.append(item)
    if set(expected)-matched:issues.add('MISSING_CARDS')
    if v['package_condition']!='INTACT':issues.add('PACKAGE_CONDITION')
    if v['handover_method']=='COURIER' and not v['packing_list_present']:issues.add('PACKING_LIST_MISSING')
    resolved=v['resolved_issues']
    if not isinstance(resolved,(list,tuple)) or any(i not in ISSUES for i in resolved) or len(set(resolved))!=len(resolved) or not set(resolved)<=issues:
        guide.invalid('resolved_issues')
    if resolved and not v['resolution_note']:guide.invalid('resolution_note')
    ids=[entry[0] for entry in evidence]
    if len(set(ids))!=len(ids):guide.invalid('image_id')
    images={i.pk:i for i in IntakeImage.objects.filter(submission=row,pk__in=ids)}
    if len(images)!=len(ids):raise DomainError(ErrorCode.NOT_FOUND,'imageId')
    for id,kind,reference in evidence:
        image=images[id]
        if image.kind!=kind or image.card_reference!=reference or image.created_at<date:guide.invalid('image_id')
    v.update(received_at=date.astimezone(dt_timezone.utc).isoformat(),cards=actual,resolved_issues=sorted(resolved))
    return v,sorted(issues),sorted(issues-set(resolved)),ids


def project(receipt,row):
    return dict(id=receipt.pk,payload=receipt.payload,observed_issues=receipt.observed_issues,unresolved_issues=receipt.unresolved_issues,
        images=[image_projection(image) for image in receipt.images.order_by('pk')],submission_id=row.pk,
        submission_revision=row.revision,submission_status=row.status,recorded_revision=receipt.submission_revision,
        created_at=receipt.created_at)


@transaction.atomic
def latest(request,id,staff=False):
    _,row=bound(request,id,staff=staff,lock=True)
    # Read row + receipt data consistently for owner confirmation guidance.
    receipt=row.receipts.order_by('-submission_revision').first()
    return project(receipt,row) if receipt else None


@transaction.atomic
def history(request,id,staff=False,**values):
    _,row=bound(request,id,staff=staff,lock=True)
    return intake.page(row.receipts.all(),projection=lambda receipt:project(receipt,row),**values)


@transaction.atomic
def record(request,id,client_reference,expected_revision,values):
    """Append a receipt version and state event atomically; retries never reset owner decisions."""
    user,row=bound(request,id,staff=True,lock=True)
    try:reference=uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):guide.invalid('client_reference')
    v,issues,unresolved,ids=normalized(row,values)
    digest=hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    existing=row.receipts.filter(client_reference=reference).first()
    if existing:
        if existing.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing,row),False
    intake.revision(row,expected_revision);writable(row)
    count=row.receipts.count()
    if count and not v['resolution_note']:guide.invalid('resolution_note')
    if count>=config()['max_versions']:raise DomainError(ErrorCode.GRADING_RECEIPT_LIMIT)
    row.status='RECEIPT_REVIEW';row.revision+=1
    receipt=IntakeReceipt.objects.create(submission=row,client_reference=reference,digest=digest,payload=v,
        observed_issues=issues,unresolved_issues=unresolved,submission_revision=row.revision,recorded_by=user)
    receipt.images.add(*ids)
    row.save(update_fields=['status','revision','updated_at'])
    SubmissionEvent.objects.create(submission=row,receipt=receipt,actor=user,status=row.status,reason='WAREHOUSE_RECORDED',revision=row.revision)
    return project(receipt,row),True


@transaction.atomic
def decide(request,id,receipt_id,expected_revision,decision,message=''):
    """Confirm only the latest complete resolved receipt, or dispute it for a fresh warehouse version."""
    user,row=bound(request,id,lock=True)
    intake.revision(row,expected_revision)
    if decision not in ('CONFIRM','DISPUTE'):guide.invalid('decision')
    receipt=row.receipts.order_by('-submission_revision').first()
    if receipt is None or receipt.pk!=identifier(receipt_id,'receiptId'):raise DomainError(ErrorCode.CONFLICT,'receiptId')
    if row.status=='RECEIPT_CONFIRMED' and decision=='CONFIRM':return project(receipt,row),False
    if row.status!='RECEIPT_REVIEW':raise DomainError(ErrorCode.GRADING_SUBMISSION_STATE,'id')
    message=intake.text(message,'message',config()['text_max_length'],empty=decision=='CONFIRM')
    if decision=='CONFIRM' and (receipt.unresolved_issues or not receipt.payload['cards']):
        raise DomainError(ErrorCode.GRADING_RECEIPT_UNRESOLVED)
    row.status='RECEIPT_CONFIRMED' if decision=='CONFIRM' else 'RECEIPT_DISPUTED';row.revision+=1
    row.save(update_fields=['status','revision','updated_at'])
    SubmissionEvent.objects.create(submission=row,receipt=receipt,actor=user,status=row.status,reason='OWNER_CONFIRMED' if decision=='CONFIRM' else 'OWNER_DISPUTED',message=message,revision=row.revision)
    return project(receipt,row),True
