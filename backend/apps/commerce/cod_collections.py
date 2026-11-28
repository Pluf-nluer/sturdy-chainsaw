# SPDX-License-Identifier: AGPL-3.0-only
"""Actual admin COD cash entries and dual-actor corrections, never native payment mutations."""
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core import provenance as pr
from apps.core.errors import DomainError, ErrorCode
from . import orders, order_client, cancellations
from .demo_shipping import reference, digest, text
from .models import OrderPlacement, OrderReceiptConfirmation, OrderCancellationRequest, OrderCancellationExecution, CodCollection, CodCollectionEvent, CodNativePosting

READ='query($id:ID!){order(id:$id){'+orders.FIELDS+''' authorizeStatus totalAuthorized{amount currency}
    transactions{id} payments{id} giftCards{id} metadata{key value}}}'''


def config():return settings.POLICY['cod_collections']


def actor(request,permission=None,write=False,lock=False):
    user=require_user(request)
    user=(User.objects.select_for_update() if lock else User.objects).get(pk=user.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if permission and (user.role!='ADMIN' or not user.has_perm('commerce.'+permission)):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if write:pr.gate('MANUAL')
    return user


def project(row,staff=False):
    data=dict(id=row.pk,order_id=row.placement_id,status=row.status,revision=row.revision,
        amount=dict(amount=format(row.amount,'f'),currency=row.currency),collected_at=row.collected_at,message=row.message,
        voided_at=row.voided_at,created_at=row.created_at,updated_at=row.updated_at,
        source='ADMIN_COD_CASH_RECORD',is_demo=False,native_payment_updated=False)
    if staff:data.update(recorded_by_id=row.recorded_by_id,evidence_reference=row.evidence_reference,receipt_id=row.receipt_id,native_updated_at=row.native_updated_at)
    return data


def revision(row,expected):
    if type(expected) is not int or expected<0:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    if expected!=(row.revision if row else 0):raise DomainError(ErrorCode.CONFLICT,'expectedRevision')


def timestamp(value,field):
    try:return orders.timestamp(value)
    except DomainError:raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def previous(user,ref,hashed):
    event=CodCollectionEvent.objects.select_related('collection').filter(actor=user,client_reference=ref).first()
    if event:
        if event.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(event.collection,True),False


def order_for(user,id,staff=False,lock=False):
    rows=OrderPlacement.objects.select_for_update() if lock else OrderPlacement.objects
    if not staff:rows=rows.filter(user=user)
    order=rows.filter(pk=identifier(id,'orderId'),state__in=orders.CREATED).first()
    if order is None:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
    return order


def bound(request,order_id,staff=False):
    user=actor(request,'view_cod_collections' if staff else None)
    if not staff:orders.history_gate()
    return order_for(user,order_id,staff)


def get(request,order_id,staff=False):
    order=bound(request,order_id,staff)
    row=CodCollection.objects.filter(placement=order).first()
    return project(row,staff) if row else None


def page(rows,projection,first=None,before_id=None):
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size+1]);items=batch[:size]
    return dict(items=[projection(row) for row in items],has_next_page=len(batch)>size,end_id=items[-1].pk if items else None)


def listing(request,status=None,**values):
    actor(request,'view_cod_collections');rows=CodCollection.objects.all()
    if status is not None:
        if status not in ('RECORDED','VOIDED'):raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    return page(rows,lambda row:project(row,True),**values)


def history(request,order_id,staff=False,**values):
    order=bound(request,order_id,staff)
    def event(row):
        data=dict(id=row.pk,status=row.status,revision=row.revision,amount=dict(amount=format(row.amount,'f'),currency=row.currency),
            collected_at=row.collected_at,message=row.message,created_at=row.created_at,source='ADMIN_COD_CASH_RECORD')
        if staff:data.update(actor_id=row.actor_id,evidence_reference=row.evidence_reference,internal_note=row.internal_note,native_updated_at=row.native_updated_at)
        return data
    return page(CodCollectionEvent.objects.filter(collection__placement=order),event,**values)


def eligibility(user,order):
    if user.pk==order.user_id:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if order.payment_method!='COD' or order.state!='CREATED':raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    receipt=OrderReceiptConfirmation.objects.filter(placement=order,confirmed_by_id=order.user_id).first()
    if receipt is None:raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if OrderCancellationRequest.objects.filter(placement=order,status__in=cancellations.ACTIVE).exists():raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if OrderCancellationExecution.objects.filter(placement=order,state__in=['SUBMITTING','UNKNOWN','CONFIRMED']).exists():raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    return receipt


def native_snapshot(native,order,expected,amount,currency):
    native_id,snapshot=orders.native_order(native,order)
    if native_id!=order.native_order_id:orders.invalid_provider()
    if parse_datetime(snapshot['updated_at'])!=expected:raise DomainError(ErrorCode.CONFLICT,'expectedOrderUpdatedAt')
    # Receipt confirmation is a separate physical-receipt statement, never a cash proof.
    if snapshot['status']!='FULFILLED' or snapshot['is_paid'] or snapshot['charge_status']!='NONE' or Decimal(snapshot['total_charged']['amount'])!=0:
        raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if any(native.get(key)!=[] for key in ('transactions','payments','giftCards')):raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if native.get('authorizeStatus')!='NONE' or Decimal(orders.money(native.get('totalAuthorized'),order.currency)['amount'])!=0:
        raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    metadata=native.get('metadata')
    if not isinstance(metadata,list) or [v.get('value') for v in metadata if isinstance(v,dict) and v.get('key')=='cxtra.payment_method']!=['COD']:
        raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if currency!=order.currency or amount!=Decimal(snapshot['total']['gross']['amount']) or amount!=order.expected_total:
        raise DomainError(ErrorCode.CONFLICT,'amount')
    return snapshot


def collection_date(value,order):
    value=timestamp(value,'collectedAt')
    if value<order.created_at or not timezone.now()-timedelta(days=config()['lookback_days'])<=value<=timezone.now():
        raise DomainError(ErrorCode.VALIDATION_INVALID,'collectedAt')
    return value


def append(row,user,ref,hashed,evidence,note):
    CodCollectionEvent.objects.create(collection=row,actor=user,client_reference=ref,digest=hashed,revision=row.revision,status=row.status,
        amount=row.amount,currency=row.currency,collected_at=row.collected_at,evidence_reference=evidence,message=row.message,
        internal_note=note,native_updated_at=row.native_updated_at)


def record(request,order_id,client_reference,expected_revision,expected_order_updated_at,amount,currency,collected_at,message,evidence_reference,operations_confirmed,internal_note=''):
    user=actor(request,'record_cod_collections',write=True);pr.ack(operations_confirmed)
    ref=reference(client_reference);id=identifier(order_id,'orderId');expected=timestamp(expected_order_updated_at,'expectedOrderUpdatedAt')
    try:amount=orders.expected_amount(amount)
    except DomainError:raise DomainError(ErrorCode.VALIDATION_INVALID,'amount') from None
    if amount<=0:raise DomainError(ErrorCode.VALIDATION_INVALID,'amount')
    if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isupper() or not currency.isalpha():raise DomainError(ErrorCode.VALIDATION_INVALID,'currency')
    evidence=pr.evidence(evidence_reference,'MANUAL');collected_at=timestamp(collected_at,'collectedAt')
    message=text(message,'message',config()['message_max_length'],True);note=text(internal_note,'internalNote',config()['message_max_length'])
    hashed=digest(['record',id,expected_revision,expected.isoformat(),format(amount,'f'),currency,collected_at.isoformat(),message,str(evidence),note])
    replay=previous(user,ref,hashed)
    if replay:return replay
    order=order_for(user,id,staff=True);eligibility(user,order);collection_date(collected_at,order)
    existing=CodCollection.objects.filter(placement=order).first();revision(existing,expected_revision)
    if existing and existing.status!='VOIDED':raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    data=order_client.query(READ,{'id':order.native_order_id})
    if not isinstance(data,dict) or not isinstance(data.get('order'),dict):orders.invalid_provider()
    native_snapshot(data['order'],order,expected,amount,currency)
    with transaction.atomic():
        user=actor(request,'record_cod_collections',write=True,lock=True)
        replay=previous(user,ref,hashed)
        if replay:return replay
        order=order_for(user,id,staff=True,lock=True);receipt=eligibility(user,order);collection_date(collected_at,order)
        row=CodCollection.objects.select_for_update().filter(placement=order).first();revision(row,expected_revision)
        if row and row.status!='VOIDED':raise DomainError(ErrorCode.COD_COLLECTION_STATE)
        next_revision=(row.revision if row else 0)+1
        # Always reserve the final audit slot for a correction of a recorded entry.
        if next_revision>=config()['max_events']:raise DomainError(ErrorCode.COD_COLLECTION_LIMIT)
        snapshot=native_snapshot(data['order'],order,expected,amount,currency)
        cancellations.cache_native(order,data['order'])
        values=dict(receipt=receipt,status='RECORDED',revision=next_revision,amount=amount,currency=currency,collected_at=collected_at,
            recorded_by=user,evidence_reference=evidence,native_updated_at=parse_datetime(snapshot['updated_at']),message=message,voided_at=None)
        if row:
            for key,value in values.items():setattr(row,key,value)
            row.save()
        else:row=CodCollection.objects.create(placement=order,**values)
        append(row,user,ref,hashed,evidence,note)
        return project(row,True),True


@transaction.atomic
def void(request,order_id,client_reference,expected_revision,message,evidence_reference,operations_confirmed,incorrect_entry_confirmed,internal_note=''):
    user=actor(request,'void_cod_collections',write=True,lock=True);pr.ack(operations_confirmed);pr.ack(incorrect_entry_confirmed)
    id=identifier(order_id,'orderId');ref=reference(client_reference);evidence=pr.evidence(evidence_reference,'MANUAL')
    message=text(message,'message',config()['message_max_length'],True);note=text(internal_note,'internalNote',config()['message_max_length'])
    hashed=digest(['void',id,expected_revision,message,str(evidence),note])
    replay=previous(user,ref,hashed)
    if replay:return replay
    order=order_for(user,id,staff=True,lock=True)
    if user.pk==order.user_id:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    row=CodCollection.objects.select_for_update().filter(placement=order).first();revision(row,expected_revision)
    if row is None or row.status!='RECORDED':raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if user.pk==row.recorded_by_id:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if CodNativePosting.objects.filter(placement=order).exists():raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if row.revision>=config()['max_events']:raise DomainError(ErrorCode.COD_COLLECTION_LIMIT)
    row.status='VOIDED';row.revision+=1;row.message=message;row.voided_at=timezone.now()
    row.save(update_fields=['status','revision','message','voided_at','updated_at'])
    append(row,user,ref,hashed,evidence,note)
    return project(row,True),True
