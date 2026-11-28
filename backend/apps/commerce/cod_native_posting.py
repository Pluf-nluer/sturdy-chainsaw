# SPDX-License-Identifier: AGPL-3.0-only
"""Second-admin native posting of actual COD cash, with a durable single-attempt latch."""
import uuid
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.core import provenance as pr
from apps.core.errors import DomainError, ErrorCode
from apps.accounts.administration import identifier
from . import cod_collections as cash, cancellations, orders, order_client
from .demo_shipping import reference, digest, text
from .models import OrderPlacement, CodCollection, CodNativePosting as Posting, CodNativePostingEvent as Event

ZERO_FIELDS=('refundedAmount','canceledAmount','authorizePendingAmount','chargePendingAmount','refundPendingAmount','cancelPendingAmount')
EXTRA='''authorizeStatus totalAuthorized{amount currency} payments{id} giftCards{id} metadata{key value}
    channel{orderSettings{markAsPaidStrategy}} transactions{id pspReference chargedAmount{amount currency} '''+' '.join(name+'{amount currency}' for name in ZERO_FIELDS)+'}'
READ='query($id:ID!){app{isActive permissions{code}} order(id:$id){'+orders.FIELDS+' '+EXTRA+'}}'
CREATE='mutation($id:ID!,$transaction:TransactionCreateInput!){transactionCreate(id:$id,transaction:$transaction){errors{code} transaction{order{'+orders.FIELDS+' '+EXTRA+'}}}}'


def actor(request,lock=False):
    user=cash.actor(request,'post_cod_collections_to_saleor',write=True,lock=lock)
    if not cash.config()['native_posting_enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def project(row,staff=False):
    data=dict(id=row.pk,order_id=row.placement_id,state=row.state,revision=row.revision,source='COD_NATIVE_MANUAL_POSTING',
        confirmation_source=row.confirmation_source or None,confirmed_at=row.confirmed_at,last_observed_at=row.last_observed_at,
        created_at=row.created_at,updated_at=row.updated_at)
    if staff:data.update(actor_id=row.actor_id,collection_id=row.collection_id,collection_revision=row.collection_revision,
        evidence_reference=row.evidence_reference,internal_note=row.internal_note,transaction_reference=correlation(row))
    return data


def get(request,order_id,staff=False):
    order=cash.bound(request,order_id,staff)
    row=Posting.objects.filter(placement=order).first()
    return project(row,staff) if row else None


def prior(user,ref,hashed):
    row=Posting.objects.filter(actor=user,client_reference=ref).first()
    if row:
        if row.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(row,True),False


def eligible(user,order,record,expected_revision=None):
    if record is None or record.status!='RECORDED':raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    if user.pk in (order.user_id,record.recorded_by_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    cash.eligibility(user,order)
    if expected_revision is not None:cash.revision(record,expected_revision)
    if Posting.objects.filter(placement=order).exists():raise DomainError(ErrorCode.CONFLICT,'orderId')


def unpaid(native,order,record,expected):
    snapshot=cash.native_snapshot(native,order,expected,record.amount,record.currency)
    channel=native.get('channel');policy=channel.get('orderSettings') if isinstance(channel,dict) else None
    if not isinstance(policy,dict) or policy.get('markAsPaidStrategy')!='TRANSACTION_FLOW':
        raise DomainError(ErrorCode.COD_COLLECTION_STATE)
    return snapshot


def read(order,for_posting=False):
    data=order_client.query(READ,{'id':order.native_order_id})
    if not isinstance(data,dict) or not isinstance(data.get('order'),dict):orders.invalid_provider()
    app=data.get('app')
    if not isinstance(app,dict) or app.get('isActive') is not True or not isinstance(app.get('permissions'),list):orders.invalid_provider()
    codes=[item.get('code') if isinstance(item,dict) else None for item in app['permissions']]
    if any(not isinstance(code,str) for code in codes):orders.invalid_provider()
    required={'MANAGE_ORDERS','HANDLE_PAYMENTS'} if for_posting else {'MANAGE_ORDERS'}
    if not required.issubset(set(codes)):raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    return data['order']


def preview(request,order_id):
    user=actor(request);order=cash.order_for(user,order_id,staff=True)
    record=CodCollection.objects.filter(placement=order).first();eligible(user,order,record)
    native=read(order,for_posting=True)
    with transaction.atomic():
        user=actor(request,lock=True);order=cash.order_for(user,order_id,staff=True,lock=True)
        record=CodCollection.objects.select_for_update().filter(placement=order).first();eligible(user,order,record)
        expected=parse_datetime(orders.native_order(native,order)[1]['updated_at'])
        unpaid(native,order,record,expected);cancellations.cache_native(order,native)
        return dict(order_id=order.pk,collection_id=record.pk,collection_revision=record.revision,
            amount=dict(amount=format(record.amount,'f'),currency=record.currency),order_updated_at=expected,observed_at=order.observed_at)


def reserve(request,order_id,ref,hashed,revision,expected,native,evidence,note):
    with transaction.atomic(durable=True):
        user=actor(request,lock=True)
        previous=prior(user,ref,hashed)
        if previous:return None,previous
        order=cash.order_for(user,order_id,staff=True,lock=True)
        record=CodCollection.objects.select_for_update().filter(placement=order).first();eligible(user,order,record,revision)
        unpaid(native,order,record,expected);cancellations.cache_native(order,native)
        row=Posting.objects.create(placement=order,collection=record,collection_revision=record.revision,actor=user,
            client_reference=ref,digest=hashed,correlation_reference=uuid.uuid4(),evidence_reference=evidence,internal_note=note)
        Event.objects.create(posting=row,actor=user,revision=1,state='SUBMITTING',source='CXTRA_LOCAL')
        return row,None


def correlation(row):return 'cxtra-cod:'+str(row.correlation_reference)


def proof(order,record,row,native):
    """A generic paid flag cannot prove that this cash posting caused the observed payment."""
    try:
        native_id,snapshot=orders.native_order(native,order)
        if native_id!=order.native_order_id or snapshot['status']!='FULFILLED' or snapshot['is_paid'] is not True or snapshot['charge_status']!='FULL':return False
        if record.status!='RECORDED' or record.revision!=row.collection_revision or record.placement_id!=order.pk:return False
        if record.currency!=order.currency or record.amount!=order.expected_total:return False
        if Decimal(snapshot['total_charged']['amount'])!=record.amount:return False
        if Decimal(snapshot['total']['gross']['amount'])!=record.amount or native.get('payments')!=[] or native.get('giftCards')!=[]:return False
        items=native.get('transactions')
        if not isinstance(items,list) or len(items)!=1:return False
        item=items[0]
        if not isinstance(item,dict) or not isinstance(item.get('id'),str) or not item['id'] or item.get('pspReference')!=correlation(row):return False
        if Decimal(orders.money(item.get('chargedAmount'),order.currency)['amount'])!=record.amount:return False
        return all(Decimal(orders.money(item.get(name),order.currency)['amount'])==0 for name in ZERO_FIELDS)
    except (KeyError,TypeError,ValueError,DomainError):return False


def observe_locked(order,native,user,source='SALEOR_READ'):
    """Caller holds the order lock and has already validated/cached this exact native observation."""
    record=CodCollection.objects.select_for_update().filter(placement=order).first()
    row=Posting.objects.select_for_update().filter(placement=order).first()
    if row is None:return None
    matched=record is not None and row.collection_id==record.pk and proof(order,record,row,native)
    previous=row.state
    row.last_observed_at=timezone.now()
    if matched:
        row.state='CONFIRMED';row.confirmation_source=source
        if row.confirmed_at is None:row.confirmed_at=timezone.now()
        row.verified_native_updated_at=parse_datetime(order.snapshot['updated_at']);row.verified_observed_at=order.observed_at
    else:
        if row.state!='CONFIRMED':row.state='UNKNOWN'
        row.verified_native_updated_at=None;row.verified_observed_at=None
    if row.state!=previous:row.revision+=1
    row.save()
    if row.state!=previous:Event.objects.create(posting=row,actor=user,revision=row.revision,state=row.state,source=source)
    return row


def finish(id,native=None):
    with transaction.atomic():
        preview=Posting.objects.get(pk=id);order=OrderPlacement.objects.select_for_update().get(pk=preview.placement_id)
        if native is not None:
            cancellations.cache_native(order,native)
            row=observe_locked(order,native,preview.actor,'SALEOR_RESPONSE')
        else:
            row=Posting.objects.select_for_update().get(pk=id)
            if row.state=='SUBMITTING':
                row.state='UNKNOWN';row.revision+=1;row.save(update_fields=['state','revision','updated_at'])
                Event.objects.create(posting=row,actor=preview.actor,revision=row.revision,state=row.state,source='CXTRA_LOCAL')
        return project(row,True)


def post(request,order_id,client_reference,expected_collection_revision,expected_order_updated_at,evidence_reference,operations_confirmed,record_verified,internal_note=''):
    user=actor(request);pr.ack(operations_confirmed);pr.ack(record_verified)
    id=identifier(order_id,'orderId');ref=reference(client_reference);expected=cash.timestamp(expected_order_updated_at,'expectedOrderUpdatedAt')
    if type(expected_collection_revision) is not int or expected_collection_revision<1:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedCollectionRevision')
    evidence=pr.evidence(evidence_reference,'MANUAL');note=text(internal_note,'internalNote',cash.config()['message_max_length'])
    hashed=digest(['post',id,expected_collection_revision,expected.isoformat(),str(evidence),note])
    previous=prior(user,ref,hashed)
    if previous:return previous
    order=cash.order_for(user,id,staff=True);record=CodCollection.objects.filter(placement=order).first()
    eligible(user,order,record,expected_collection_revision);native=read(order,for_posting=True);unpaid(native,order,record,expected)
    row,previous=reserve(request,id,ref,hashed,expected_collection_revision,expected,native,evidence,note)
    if previous:return previous
    try:
        actor(request)
        # Record the frozen, actually collected amount. A concurrent price change cannot
        # make this request record an amount that was never collected.
        payload=dict(name='COD cash (admin verified)',pspReference=correlation(row),availableActions=[],
            amountCharged=dict(amount=format(row.collection.amount,'f'),currency=row.collection.currency))
        data=order_client.query(CREATE,{'id':row.placement.native_order_id,'transaction':payload})
        result=data.get('transactionCreate') if isinstance(data,dict) else None
        if not isinstance(result,dict) or not isinstance(result.get('errors'),list):orders.invalid_provider()
        item=result.get('transaction')
        if not isinstance(item,dict) or not isinstance(item.get('order'),dict) or result['errors']:return finish(row.pk),True
        return finish(row.pk,item['order']),True
    except Exception:
        try:return finish(row.pk),True
        except Exception:raise DomainError(ErrorCode.COD_NATIVE_POSTING_UNKNOWN) from None


def reconcile(request,order_id,staff=False):
    order=cash.bound(request,order_id,staff);native=read(order)
    with transaction.atomic():
        user=cash.actor(request,'view_cod_collections' if staff else None,lock=True)
        if not staff:orders.history_gate()
        order=cash.order_for(user,order_id,staff,lock=True);cancellations.cache_native(order,native)
        before=Posting.objects.filter(placement=order).values_list('state',flat=True).first()
        row=observe_locked(order,native,user)
        return (project(row,staff) if row else None),bool(row and row.state!=before)
