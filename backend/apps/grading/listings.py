# SPDX-License-Identifier: AGPL-3.0-only
"""Actual private post-grading listing intent and permissioned atomic local draft creation."""
import hashlib
import json
import uuid
from decimal import Decimal, InvalidOperation
from datetime import timedelta
from types import SimpleNamespace
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from apps.core import provenance as pr
from apps.catalog import management as catalog
from apps.catalog.presets import CONDITIONS, LANGUAGES
from apps.stores.models import Store
from apps.warehouse.models import Holding
from . import submissions as intake
from .postgrading import confirmed_result
from .contract import CURRENCY_SCALES
from .models import Submission, GradingReturnRequest, GradingListingRequest as Request, GradingListingEvent as Event


def config():return settings.POLICY['grading_listings']


def fingerprint(value):return salted_hmac('cxtra.grading-listing.v1',json.dumps(value,sort_keys=True,separators=(',',':')),algorithm='sha256').hexdigest()


def actor(request,permission=None,seller=False,lock=False):
    current=require_user(request);user=(User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if permission and (user.role!='ADMIN' or not user.has_perm('grading.'+permission)):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if seller and access.owner(user).role!='SELLER' and not access.fuzcake_operator(user,access.owner(user).pk):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def channel():
    """Reuse the pinned catalog channel query; only active supported currency reaches owner projections."""
    response=catalog.admin_query('query($slug:String!){channel(slug:$slug){id currencyCode isActive}}',{'slug':settings.SALEOR_CHANNEL})
    if not isinstance(response,dict):raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    data=response.get('channel')
    if data is None:raise DomainError(ErrorCode.CART_CHANNEL_UNAVAILABLE)
    if not isinstance(data,dict) or not isinstance(data.get('id'),str) or not data['id'] or type(data.get('isActive')) is not bool:raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    if not data['isActive']:raise DomainError(ErrorCode.CART_CHANNEL_UNAVAILABLE)
    if not isinstance(data.get('currencyCode'),str):raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    if data['currencyCode'] not in CURRENCY_SCALES:raise DomainError(ErrorCode.CATALOG_CURRENCY_MISMATCH,'currency')
    return data


def source(submission,user):
    result=confirmed_result(submission,user,'LIST_FOR_SALE',ErrorCode.GRADING_LISTING_STATE)
    if Holding.objects.filter(submission=submission).exclude(status='CANCELLED').exists() or GradingReturnRequest.objects.filter(submission=submission).exclude(status='CANCELLED').exists():raise DomainError(ErrorCode.GRADING_LISTING_STATE)
    return result


def store_for(user,lock=False):
    if not user.is_active or user.role!='SELLER' and not access.fuzcake_operator(user,user.pk):raise DomainError(ErrorCode.GRADING_LISTING_STATE,'store')
    rows=Store.objects.select_for_update() if lock else Store.objects
    store=rows.filter(owner=user,is_active=True,is_suspended=False).first()
    if store is None:raise DomainError(ErrorCode.GRADING_LISTING_STATE,'store')
    return store


def terms():return dict(version=config()['terms_version'],notice=config()['terms'])


def offer_digest(user,submission,result,store,native,notice):
    return fingerprint([access.owner(user).pk,submission.pk,result.pk,submission.revision,store.pk,native['id'],native['currencyCode'],notice])


def offer(request,submission_id):
    user=actor(request,seller=True)
    row=Submission.objects.filter(pk=identifier(submission_id,'submissionId'),owner=access.owner(user)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    result=source(row,user);store=store_for(access.owner(user));native=channel();notice=terms()
    return dict(submission_id=row.pk,result_id=result.pk,submission_revision=row.revision,store_id=store.pk,
        currency=native['currencyCode'],terms_version=notice['version'],terms=notice['notice'],offer_digest=offer_digest(user,row,result,store,native,notice),
        cards=[{k:c[k] for k in ('reference','name','outcome','grade','certificate_number')} for c in result.payload['cards']],
        conditions=CONDITIONS,languages=LANGUAGES,source='MANUAL_GRADING_LISTING_OFFER',is_demo=False,publication_performed=False)


def price(value,currency):
    try:
        if not isinstance(currency,str) or currency not in CURRENCY_SCALES or not isinstance(value,str) or len(value)>32:raise ValueError
        amount=Decimal(value);rounded=amount.quantize(Decimal(1).scaleb(-CURRENCY_SCALES[currency]))
        if not amount.is_finite() or not 0<amount<=Decimal('1000000000000') or amount!=rounded:raise ValueError
        return format(rounded,'f')
    except (ValueError,InvalidOperation):raise DomainError(ErrorCode.VALIDATION_INVALID,'price') from None


def alive(row):
    if row.redacted_at is not None or (row.private_expires_at is not None and row.private_expires_at<=timezone.now()):raise DomainError(ErrorCode.GRADING_LISTING_EXPIRED)


def lookup(id,user,staff=False,lock=False):
    rows=Request.objects.select_for_update() if lock else Request.objects
    if not staff:rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=intake_reference(id,'id')).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if staff and access.self_forbidden(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    access.require_target_id(row.submission_id)
    alive(row);return row


def project(row,staff=False,detail=True):
    value=dict(id=row.pk,submission_id=row.submission_id,result_id=row.result_id,source_revision=row.source_revision,store_id=row.store_id,
        status=row.status,revision=row.revision,title=row.title,price=format(row.price.quantize(Decimal(1).scaleb(-CURRENCY_SCALES[row.currency])),'f'),
        currency=row.currency,condition=row.condition,language=row.language,product_id=row.product_id,
        draft_created=row.product_id is not None,source='MANUAL_GRADING_LISTING_REQUEST',is_demo=False,
        native_write_performed=False,publication_performed=False,inventory_reserved=False,certificate_verified=False,
        created_at=row.created_at,closed_at=row.closed_at,private_expires_at=row.private_expires_at)
    if staff:value['owner_id']=row.owner_id
    if detail:
        value.update(card=row.card_snapshot,terms=row.terms_snapshot,seller_note=row.seller_note,
            events=[dict(status=e.status,revision=e.revision,message=e.message,created_at=e.created_at,
                actor_id=e.actor_id if staff else None,internal_note=e.internal_note if staff else None,evidence_reference=e.evidence_reference if staff else None) for e in row.events.order_by('revision')])
    return value


def detail(request,id,staff=False):return project(lookup(id,actor(request,'view_grading_listing_requests' if staff else None),staff),staff)


def listing(request,staff=False,before_id=None,status=None):
    user=actor(request,'view_grading_listing_requests' if staff else None)
    rows=Request.objects.filter(redacted_at__isnull=True).exclude(private_expires_at__lte=timezone.now())
    rows=rows if staff and access.fuzcake_operator(user,user.pk) else rows.exclude(owner=user) if staff else rows.filter(owner=access.owner(user))
    if status is not None:
        if status not in ('PENDING','APPROVED','REJECTED','WITHDRAWN'):raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    if before_id is not None:rows=rows.filter(reference__lt=intake_reference(before_id,'beforeId'))
    size=config()['page_size'];values=list(rows.order_by('-reference')[:size+1])
    return dict(items=[project(row,staff,False) for row in values[:size]],has_next_page=len(values)>size,end_id=values[min(size,len(values))-1].pk if values else None)


def append(row,user,nonce,digest,message='',note='',evidence=None):
    Event.objects.create(request=row,actor=user,client_reference=nonce,digest=digest,status=row.status,revision=row.revision,
        message=message,internal_note=note,evidence_reference=evidence)


def replay(row,user,nonce,digest):
    old=Event.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.request_id!=row.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return True
    return False


def create(request,submission_id,card_reference,client_reference,expected_submission_revision,offer_digest_value,
           title,price_value,currency,condition,language,operations_confirmed,seller_note=''):
    """Persist one immutable owner card/price intent after a fresh channel read; no catalog or native writes."""
    user=actor(request,seller=True);pr.gate('MANUAL');pr.ack(operations_confirmed)
    id=identifier(submission_id,'submissionId');nonce=intake_reference(client_reference)
    ref=intake.text(card_reference,'cardReference',64);title=intake.text(title,'title',min(250,settings.POLICY['products']['name_max_length']),empty=True)
    value=price(price_value,currency);notice_digest=intake.text(offer_digest_value,'offerDigest',64);note=intake.text(seller_note,'sellerNote',config()['message_max_length'],empty=True)
    if condition not in CONDITIONS or language not in LANGUAGES:raise DomainError(ErrorCode.VALIDATION_INVALID,'condition' if condition not in CONDITIONS else 'language')
    digest=fingerprint([user.pk,'CREATE',id,ref,expected_submission_revision,notice_digest,title,value,currency,condition,language,note])
    old=Request.objects.filter(owner=access.owner(user),client_reference=nonce).first()
    if old:
        alive(old)
        if old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(old),False
    candidate=Submission.objects.filter(pk=id,owner=access.owner(user)).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    source(candidate,user);store_for(access.owner(user))
    native=channel()
    with transaction.atomic():
        user=actor(request,seller=True,lock=True);pr.gate('MANUAL')
        old=Request.objects.filter(owner=access.owner(user),client_reference=nonce).first()
        if old:
            alive(old)
            if old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
            return project(old),False
        if Event.objects.filter(actor=user,client_reference=nonce).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
        submission=Submission.objects.select_for_update().filter(pk=id,owner=access.owner(user)).first()
        if submission is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
        intake.revision(submission,expected_submission_revision);result=source(submission,user);store=store_for(access.owner(user),True);notice=terms()
        if currency!=native['currencyCode']:raise DomainError(ErrorCode.CATALOG_CURRENCY_MISMATCH,'currency')
        if notice_digest!=offer_digest(user,submission,result,store,native,notice):raise DomainError(ErrorCode.CONFLICT,'offerDigest')
        card=next((c for c in result.payload['cards'] if c['reference']==ref),None)
        if card is None:raise DomainError(ErrorCode.NOT_FOUND,'cardReference')
        effective_title=intake.text(title or card['name'],'title',min(250,settings.POLICY['products']['name_max_length']))
        card_key=hashlib.sha256(json.dumps([id,ref],separators=(',',':')).encode()).hexdigest()
        if Request.objects.filter(submission=submission,card_key=card_key,status__in=['PENDING','APPROVED']).exists():raise DomainError(ErrorCode.GRADING_LISTING_STATE)
        retained=Request.objects.filter(owner=access.owner(user),redacted_at__isnull=True)
        if retained.count()>=config()['max_requests_per_owner'] or retained.filter(submission=submission,card_key=card_key).count()>=config()['max_requests_per_card']:raise DomainError(ErrorCode.GRADING_LISTING_LIMIT)
        snapshot={k:card[k] for k in ('reference','name','outcome','grade','certificate_number')};snapshot['organization']=result.payload['organization']
        row=Request.objects.create(owner=access.owner(user),submission=submission,result=result,source_revision=submission.revision,store=store,card_key=card_key,
            card_snapshot=snapshot,terms_snapshot=notice,client_reference=nonce,digest=digest,title=effective_title,price=Decimal(value),currency=currency,condition=condition,language=language,seller_note=note)
        append(row,user,nonce,digest);return project(row),True


def intake_reference(value,field='clientReference'):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def decide(request,id,client_reference,expected_revision,decision,operations_confirmed,staff=False,
           message='',internal_note='',evidence_reference=None,product_type_id=''):
    """Approve with a separate catalog permission; draft/request/audit commit atomically without native mutation."""
    user=actor(request,'review_grading_listing_requests' if staff else None);pr.ack(operations_confirmed)
    if decision not in (('APPROVED','REJECTED') if staff else ('WITHDRAWN',)):raise DomainError(ErrorCode.VALIDATION_INVALID,'decision')
    nonce=intake_reference(client_reference);reference=intake_reference(id,'id')
    msg=intake.text(message,'message',config()['message_max_length'],empty=not staff);note=intake.text(internal_note,'internalNote',config()['message_max_length'],empty=True)
    evidence=pr.evidence(evidence_reference,'MANUAL') if staff else None
    product_type_id=intake.text(product_type_id,'productTypeId',255,empty=decision!='APPROVED')
    if decision!='APPROVED' and product_type_id:raise DomainError(ErrorCode.VALIDATION_INVALID,'productTypeId')
    if not staff and (note or evidence_reference is not None):raise DomainError(ErrorCode.VALIDATION_INVALID,'input')
    digest=fingerprint([user.pk,decision,str(reference),expected_revision,msg,note,str(evidence) if evidence else None,product_type_id])
    candidate=lookup(reference,user,staff)
    if decision=='APPROVED' and not catalog.platform_admin(user):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    # Retries require current permissions but not another provider read or a second draft.
    if replay(candidate,user,nonce,digest):return project(candidate,staff),False
    native=channel() if decision=='APPROVED' else None
    with transaction.atomic():
        list(User.objects.select_for_update().filter(pk__in=[user.pk,candidate.owner_id]).order_by('pk'))
        user=actor(request,'review_grading_listing_requests' if staff else None)
        if decision=='APPROVED' and not catalog.platform_admin(user):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        submission=Submission.objects.select_for_update().get(pk=candidate.submission_id)
        row=lookup(reference,user,staff,True)
        if replay(row,user,nonce,digest):return project(row,staff),False
        intake.revision(row,expected_revision)
        if row.status!='PENDING':raise DomainError(ErrorCode.GRADING_LISTING_STATE)
        if decision=='APPROVED':
            pr.gate('MANUAL');owner=User.objects.get(pk=row.owner_id);store=store_for(owner,True);result=source(submission,owner)
            if store.pk!=row.store_id or result.pk!=row.result_id or submission.revision!=row.source_revision:raise DomainError(ErrorCode.CONFLICT,'sourceRevision')
            if native['currencyCode']!=row.currency:raise DomainError(ErrorCode.CATALOG_CURRENCY_MISMATCH,'currency')
            card=row.card_snapshot
            description=('Operator-reported grading result: '+card['organization']+'. Grade: '+(card['grade'] or 'Not graded')+'. Certificate reference: '+(card['certificate_number'] or 'None')+'. Certificate authenticity has not been independently verified.')
            product=catalog.save_intent(SimpleNamespace(user=user),store.pk,dict(name=row.title,description=description,product_type_id=product_type_id,
                sku='cxtra-grade-'+row.pk.hex,price=str(row.price),kind='SINGLE',condition=row.condition,language=row.language,tags=[],desired_published=False))
            product.expected_currency=row.currency;product.save(update_fields=['expected_currency']);row.product=product
        row.status=decision;row.revision+=1;row.closed_at=timezone.now();row.private_expires_at=row.closed_at+timedelta(days=config()['closed_retention_days']);row.save()
        append(row,user,nonce,digest,msg,note,evidence);return project(row,staff),True


def prune():
    """Redact expired terminal request snapshots; preserve approved card tombstones and independently managed catalog drafts."""
    ids=list(Request.objects.filter(private_expires_at__lte=timezone.now(),redacted_at__isnull=True).order_by('private_expires_at').values_list('pk',flat=True)[:config()['cleanup_batch_size']]);count=0
    for reference in ids:
        with transaction.atomic():
            row=Request.objects.select_for_update().filter(pk=reference,private_expires_at__lte=timezone.now(),redacted_at__isnull=True).first()
            if row:
                row.card_snapshot={};row.terms_snapshot={};row.title=row.seller_note=row.digest='';row.redacted_at=timezone.now();row.save(update_fields=['card_snapshot','terms_snapshot','title','seller_note','digest','redacted_at'])
                row.events.update(message='',internal_note='',evidence_reference=None,digest='');count+=1
    return count
