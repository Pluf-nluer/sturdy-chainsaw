# SPDX-License-Identifier: AGPL-3.0-only
"""Private cancellation review, explicit unpaid COD execution and read-only outcome reconciliation."""
import uuid
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from . import orders, order_client
from .demo_shipping import reference, digest, text
from .models import OrderPlacement, OrderSellerEntitlement, OrderReceiptConfirmation, OrderCancellationRequest as Request, OrderCancellationEvent as Event, OrderCancellationExecution as Execution, CodCollection

ACTIVE=('OPEN','IN_REVIEW','AWAITING_NATIVE_CANCELLATION')
TERMINAL=('COMPLETED','REJECTED','WITHDRAWN')
REASONS={'CUSTOMER':('CHANGED_MIND','ORDERED_BY_MISTAKE','WRONG_DETAILS','OTHER'),
         'SELLER':('OUT_OF_STOCK','UNAVAILABLE','OTHER')}


def config():return settings.POLICY['order_cancellations']


def actor(request,staff=False,lock=False):
    user=orders.actor(request,lock=lock)
    if staff and (user.role!='ADMIN' or not user.has_perm('commerce.manage_order_cancellations')):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def retained():
    return Request.objects.filter(Q(closed_at__isnull=True)|Q(closed_at__gte=timezone.now()-timedelta(days=config()['closed_retention_days'])))


def bound(request,id,staff=False,lock=False):
    user=actor(request,staff,lock)
    rows=retained()
    if not staff:rows=rows.filter(requester=user)
    if lock:rows=rows.select_for_update()
    row=rows.filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return user,row


def project(row,staff=False):
    execution=Execution.objects.filter(request=row).first()
    data=dict(id=row.pk,order_id=row.placement_id,requester_kind=row.requester_kind,
        store_id=row.entitlement.store_id if row.entitlement_id else None,status=row.status,revision=row.revision,reason=row.reason,message=row.message,
        context=row.context,native_status=row.native_status,native_updated_at=row.native_updated_at,observed_at=row.observed_at,
        attention_reasons=row.attention_reasons,source='CANCELLATION_INQUIRY',
        execution_state=execution.state if execution else 'NOT_REQUESTED',
        native_write_performed=bool(execution and execution.confirmation_source=='SALEOR_RESPONSE'),
        closed_at=row.closed_at,created_at=row.created_at,updated_at=row.updated_at)
    if staff:data['requester_id']=row.requester_id
    return data


def page(rows,projection,first=None,before_id=None):
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size+1]);items=batch[:size]
    return dict(items=[projection(row) for row in items],has_next_page=len(batch)>size,end_id=items[-1].pk if items else None)


def listing(request,staff=False,status=None,**values):
    user=actor(request,staff);rows=retained()
    if not staff:rows=rows.filter(requester=user)
    if status is not None:
        if status not in ACTIVE+TERMINAL:raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    return page(rows,lambda row:project(row,staff),**values)


def history(request,id,staff=False,**values):
    _,row=bound(request,id,staff)
    def event(value):
        data=dict(id=value.pk,status=value.status,reason=value.reason,source=value.source,message=value.message,revision=value.revision,created_at=value.created_at)
        if staff:data.update(actor_id=value.actor_id,internal_note=value.internal_note)
        return data
    return page(row.events.all(),event,**values)


def eligibility(order,snapshot):
    issues=[]
    if snapshot['status'] not in ('UNCONFIRMED','UNFULFILLED'):issues.append('ORDER_NOT_PRE_FULFILLMENT')
    if snapshot['is_paid'] or snapshot['charge_status']!='NONE' or Decimal(snapshot['total_charged']['amount'])!=0:issues.append('PAYMENT_REQUIRES_SEPARATE_REVIEW')
    if OrderReceiptConfirmation.objects.filter(placement=order).exists():issues.append('BUYER_RECEIPT_ALREADY_CONFIRMED')
    if CodCollection.objects.filter(placement=order,status='RECORDED').exists():issues.append('MANUAL_COD_COLLECTION_RECORDED')
    return issues


def order_for(user,id,kind,store_id=None,lock=False):
    rows=OrderPlacement.objects.select_for_update() if lock else OrderPlacement.objects
    if kind=='CUSTOMER':rows=rows.filter(user=user)
    order=rows.filter(pk=identifier(id,'orderId'),state__in=orders.CREATED).first()
    if order is None:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
    entitlement=None
    if kind=='SELLER':
        if user.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        entitlement=OrderSellerEntitlement.objects.select_related('store').filter(placement=order,store_id=identifier(store_id,'storeId'),seller=user).first()
        if entitlement is None or entitlement.store.owner_id!=user.pk:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
        if entitlement.store.is_suspended:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return order,entitlement


def append(row,user,ref,hashed,reason,message='',internal_note='',source='CXTRA_LOCAL'):
    Event.objects.create(request=row,actor=user,client_reference=ref,digest=hashed,status=row.status,revision=row.revision,
        reason=reason,message=message,internal_note=internal_note,source=source)


def prior(user,ref,hashed):
    value=Event.objects.filter(actor=user,client_reference=ref).select_related('request').first()
    if value:
        if value.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        if not retained().filter(pk=value.request_id).exists():raise DomainError(ErrorCode.CANCELLATION_EXPIRED,'clientReference')
    return value


def read_native(order):
    # These workflows verify the historical seller slice; core READ omits variant proof.
    data=order_client.query(orders.PROOF_READ,{'id':order.native_order_id})
    if not isinstance(data,dict) or data.get('order') is None:orders.invalid_provider()
    native=data['order'];native_id,snapshot=orders.native_order(native,order)
    if native_id!=order.native_order_id:orders.invalid_provider()
    return native,snapshot


def cache_native(order,native):
    """Update only the locked order observation; never acquire another user's lock or touch a checkout."""
    native_id,snapshot=orders.native_order(native,order)
    if native_id!=order.native_order_id or parse_datetime(snapshot['updated_at'])<parse_datetime(order.snapshot['updated_at']):
        raise DomainError(ErrorCode.CONFLICT,'order')
    order.snapshot=snapshot;order.observed_at=timezone.now()
    from .order_history import search_text
    order.search_text=search_text(snapshot)
    order.save(update_fields=['snapshot','search_text','observed_at','updated_at'])
    from .seller_entitlements import prove
    prove(order,native)


def seller_order_project(order,entitlement):
    return dict(id=entitlement.pk,order_id=order.pk,store_id=entitlement.store_id,number=order.snapshot['number'],
        native_status=order.snapshot['status'],order_updated_at=parse_datetime(order.snapshot['updated_at']),observed_at=order.observed_at,
        can_request=not eligibility(order,order.snapshot),source='CACHED_SALEOR_ORDER')


def seller_orders(request,**values):
    user=actor(request);orders.history_gate()
    if user.role!='SELLER':raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    rows=OrderSellerEntitlement.objects.select_related('placement').filter(seller=user,store__owner=user,store__is_suspended=False,placement__state__in=orders.CREATED)
    return page(rows,lambda row:seller_order_project(row.placement,row),**values)


def refresh_seller_order(request,order_id,store_id):
    user=actor(request);orders.history_gate();order,_=order_for(user,order_id,'SELLER',store_id)
    native,_=read_native(order)
    with transaction.atomic():
        user=actor(request,lock=True);orders.history_gate()
        order,entitlement=order_for(user,order_id,'SELLER',store_id,lock=True)
        cache_native(order,native)
        return seller_order_project(order,entitlement)


def open_request(request,order_id,client_reference,expected_order_updated_at,reason,message='',kind='CUSTOMER',store_id=None,counterparty_message='',share_with_counterparties=False):
    """An explicit native read precedes the inquiry; owner/store identity is rechecked under the order lock."""
    user=actor(request);orders.history_gate()
    if kind not in REASONS or reason not in REASONS[kind]:raise DomainError(ErrorCode.VALIDATION_INVALID,'reason')
    if kind=='SELLER' and user.role!='SELLER':raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    ref=reference(client_reference);updated=orders.timestamp(expected_order_updated_at)
    order_id=identifier(order_id,'orderId');store_id=identifier(store_id,'storeId') if kind=='SELLER' else None
    message=text(message,'message',config()['message_max_length'],required=reason=='OTHER')
    shared=text(counterparty_message,'counterpartyMessage',config()['message_max_length'])
    if shared and share_with_counterparties is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED,'shareWithCounterparties')
    binding=['open',kind,order_id,store_id,updated.isoformat(),reason,message]
    if shared:binding.append(shared)
    hashed=digest(binding)
    previous=prior(user,ref,hashed)
    if previous:return project(previous.request),False
    order,_=order_for(user,order_id,kind,store_id)
    native,snapshot=read_native(order)
    with transaction.atomic():
        user=actor(request,lock=True);orders.history_gate()
        previous=prior(user,ref,hashed)
        if previous:return project(previous.request),False
        order,entitlement=order_for(user,order_id,kind,store_id,lock=True)
        # A local refresh that already observed a newer state must never be overwritten.
        native_date=parse_datetime(snapshot['updated_at'])
        if native_date<parse_datetime(order.snapshot['updated_at']) or native_date!=updated:raise DomainError(ErrorCode.CONFLICT,'expectedOrderUpdatedAt')
        if eligibility(order,snapshot):raise DomainError(ErrorCode.CANCELLATION_STATE)
        scope=Request.objects.filter(placement=order,requester_kind=kind,status__in=ACTIVE)
        if kind=='SELLER':scope=scope.filter(entitlement=entitlement)
        if scope.exists():raise DomainError(ErrorCode.CONFLICT,'orderId')
        if Request.objects.filter(requester=user,status__in=ACTIVE).count()>=config()['max_open_requests']:raise DomainError(ErrorCode.CANCELLATION_LIMIT)
        if retained().filter(requester=user,placement=order).count()>=config()['max_requests_per_order']:raise DomainError(ErrorCode.CANCELLATION_LIMIT)
        cache_native(order,native)
        row=Request.objects.create(placement=order,requester=user,requester_kind=kind,entitlement=entitlement,client_reference=ref,digest=hashed,
            reason=reason,message=message,context=dict(order_number=snapshot['number'],order_status=snapshot['status'],order_updated_at=snapshot['updated_at'],**({'counterparty_message':shared} if shared else {})),
            native_status=snapshot['status'],native_updated_at=native_date,observed_at=timezone.now())
        append(row,user,ref,hashed,'REQUESTED',message)
        return project(row),True


def observe(request,id,staff=False):
    """Query only the bound native order; COMPLETED is a native observation, not approval or a refund claim."""
    _,preview=bound(request,id,staff)
    native,snapshot=read_native(preview.placement)
    with transaction.atomic():
        user=actor(request,staff,lock=True)
        order=OrderPlacement.objects.select_for_update().get(pk=preview.placement_id)
        _,row=bound(request,id,staff,lock=True)
        date=parse_datetime(snapshot['updated_at'])
        if date<row.native_updated_at or date<parse_datetime(order.snapshot['updated_at']):raise DomainError(ErrorCode.CONFLICT,'order')
        cache_native(order,native)
        row.native_status=snapshot['status'];row.native_updated_at=date;row.observed_at=timezone.now();row.attention_reasons=eligibility(order,snapshot)
        changed=row.status in ACTIVE and snapshot['status']=='CANCELED'
        if changed:
            row.status='COMPLETED';row.revision+=1;row.closed_at=timezone.now();row.attention_reasons=[]
        row.save(update_fields=['native_status','native_updated_at','observed_at','attention_reasons','status','revision','closed_at','updated_at'])
        if changed:append(row,user,uuid.uuid4(),digest(['native-canceled',row.pk,row.revision]),'NATIVE_CANCELED',source='SALEOR_READ')
        if snapshot['status']=='CANCELED':
            # The order lock serializes reconciliation with response finalization.
            Execution.objects.filter(placement=order,state__in=['SUBMITTING','UNKNOWN']).update(
                state='CONFIRMED',confirmation_source='SALEOR_READ',updated_at=timezone.now())
        return project(row,staff),changed


@transaction.atomic
def review(request,id,client_reference,expected_revision,status,message,internal_note=''):
    user=actor(request,staff=True,lock=True);ref=reference(client_reference)
    if status not in ('IN_REVIEW','AWAITING_NATIVE_CANCELLATION','REJECTED'):raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
    message=text(message,'message',config()['message_max_length'],True);note=text(internal_note,'internalNote',config()['message_max_length'])
    hashed=digest(['review',identifier(id),status,message,note])
    previous=prior(user,ref,hashed)
    if previous:return project(previous.request,True),False
    preview=retained().filter(pk=identifier(id)).first()
    if preview is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    order=OrderPlacement.objects.select_for_update().get(pk=preview.placement_id)
    _,row=bound(request,id,True,lock=True)
    if user.pk in (row.requester_id,order.user_id) and not (order.payment_method=='FUZCAKE_WALLET' and settings.FUZCAKE_ENABLED and user.has_perm('commerce.manage_wallet_payments')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    check_revision(row,expected_revision)
    if order.snapshot['status']=='CANCELED':raise DomainError(ErrorCode.CANCELLATION_STATE)
    if row.status not in ACTIVE or row.status==status:raise DomainError(ErrorCode.CANCELLATION_STATE)
    if Execution.objects.filter(placement=order,state__in=['SUBMITTING','UNKNOWN','CONFIRMED']).exists():raise DomainError(ErrorCode.CANCELLATION_STATE)
    if row.admin_updates>=config()['max_admin_updates']:raise DomainError(ErrorCode.CANCELLATION_LIMIT)
    if status=='IN_REVIEW' and row.status!='OPEN':raise DomainError(ErrorCode.CANCELLATION_STATE)
    if status=='AWAITING_NATIVE_CANCELLATION' and (eligibility(order,order.snapshot) or row.attention_reasons or row.native_updated_at!=parse_datetime(order.snapshot['updated_at'])):
        raise DomainError(ErrorCode.CANCELLATION_STATE)
    row.status=status;row.revision+=1;row.admin_updates+=1
    if status=='REJECTED':row.closed_at=timezone.now()
    row.save(update_fields=['status','revision','admin_updates','closed_at','updated_at'])
    append(row,user,ref,hashed,'ADMIN_'+status,message,note)
    return project(row,True),True


def check_revision(row,expected):
    if type(expected) is not int or expected<1:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    if row.revision!=expected:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')


@transaction.atomic
def withdraw(request,id,client_reference,expected_revision):
    user=actor(request,lock=True);ref=reference(client_reference);hashed=digest(['withdraw',identifier(id)])
    previous=prior(user,ref,hashed)
    if previous:return project(previous.request),False
    _,row=bound(request,id,lock=True)
    check_revision(row,expected_revision)
    if row.status not in ('OPEN','IN_REVIEW'):raise DomainError(ErrorCode.CANCELLATION_STATE)
    row.status='WITHDRAWN';row.revision+=1;row.closed_at=timezone.now();row.save(update_fields=['status','revision','closed_at','updated_at'])
    append(row,user,ref,hashed,'REQUESTER_WITHDREW')
    return project(row),True
