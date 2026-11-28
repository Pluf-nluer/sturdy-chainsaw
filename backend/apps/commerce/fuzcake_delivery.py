# SPDX-License-Identifier: AGPL-3.0-only
"""Fuzcake-owned courier requests, quotes and explicit operator observations.

No bank, external carrier or native fulfillment mutation is performed. Pickup
alone links the existing MANUAL preparation/parcel ledgers. Contacts are frozen
and available only in the dedicated operator view (pickup also to its seller).
"""
import copy
import uuid
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Count
from django.utils import timezone

from apps.accounts.models import User, Address
from apps.core.errors import DomainError, ErrorCode
from apps.core import provenance
from . import orders, cancellations, seller_orders, seller_delivery, carrier_changes
from .models import (OrderPlacement, OrderSellerEntitlement, SellerOrderWork, SellerOrderWorkEvent,
    DemoShipment, DemoShipmentEvent, FuzcakeDelivery as Delivery, FuzcakeDeliveryEvent as Event)

CARRIER = 'FUZCAKE_DELIVERY'
TERMINAL = ('DELIVERED','RETURNED','CANCELED')
TRANSITIONS = {
    'REQUESTED':('PICKED_UP','CANCELED'),
    'PICKED_UP':('IN_TRANSIT','EXCEPTION','RETURNED'),
    'IN_TRANSIT':('IN_TRANSIT','OUT_FOR_DELIVERY','EXCEPTION','RETURNED'),
    'OUT_FOR_DELIVERY':('DELIVERED','EXCEPTION','RETURNED'),
    'EXCEPTION':('EXCEPTION','IN_TRANSIT','OUT_FOR_DELIVERY','RETURNED','CANCELED'),
    'DELIVERED':(), 'RETURNED':(), 'CANCELED':(),
}


def config():return settings.POLICY['fuzcake_delivery']


def actor(request,side,write=False,gate=True):
    user=orders.actor(request)
    if not settings.FUZCAKE_ENABLED:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if side=='seller' and user.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if side=='operator':
        permission='manage_fuzcake_delivery' if write else 'view_fuzcake_delivery'
        permitted=user.has_perm('commerce.'+permission) or not write and user.has_perm('commerce.manage_fuzcake_delivery')
        if user.role!='ADMIN' or not permitted:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if write and gate and not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def participants(request,ent,side,write=False,gate=True):
    ids=[request.user.pk,ent.seller_id,ent.placement.user_id]
    list(User.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    return actor(request,side,write,gate=gate)


def scope(user,side):
    rows=Delivery.objects.select_related('entitlement__placement','entitlement__store')
    if side=='buyer':return rows.filter(entitlement__placement__user=user)
    if side=='seller':return rows.filter(entitlement__seller=user,entitlement__store__owner=user)
    return rows


def owned(user,id,side):
    row=scope(user,side).filter(pk=carrier_changes.identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return row


def project(row,side):
    ent=row.entitlement
    result=dict(id=row.pk,order_id=ent.placement_id,entitlement_id=ent.pk,store_name=ent.store.name,
        tracking_number=row.tracking_number,status=row.status,revision=row.revision,delivery_revision=row.delivery_revision,
        fee=dict(amount=format(row.fee,'f'),currency=row.currency),fee_finalized=row.fee_finalized,
        fee_payer=row.arrangement['fee_payer'],fee_notice=row.arrangement.get('fee_notice',''),source='FUZCAKE_DELIVERY',is_fuzcake=True,
        carrier_verified=False,native_fulfillment_created=False,shipment_id=row.shipment_id,
        created_at=row.created_at,updated_at=row.updated_at,
        events=[dict(status=e.status,kind=e.kind,revision=e.revision,display_name=e.actor.display_name,
            fee=dict(amount=format(e.fee,'f'),currency=row.currency),fee_finalized=e.fee_finalized,
            location=e.location,message=e.message,occurred_at=e.occurred_at,recorded_at=e.recorded_at)
                for e in row.events.select_related('actor').order_by('revision')])
    if side in ('seller','operator'):result['pickup_address']=row.pickup_address
    if side=='operator':result.update(destination=row.destination,tariff=row.tariff)
    return result


def detail(request,id,side='buyer'):return project(owned(actor(request,side),id,side),side)


def listing(request,side='buyer',first=None,before_id=None,order_id=None,status=None,search=None):
    rows=scope(actor(request,side),side)
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    if order_id is not None:rows=rows.filter(entitlement__placement_id=carrier_changes.identifier(order_id,'orderId'))
    if status is not None:
        if status not in TRANSITIONS:raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    if search is not None:
        search=seller_orders.text(search,'search',100)
        if search:rows=rows.filter(Q(tracking_number__icontains=search)|Q(entitlement__placement__snapshot__number__icontains=search))
    count=rows.count()
    if before_id is not None:rows=rows.filter(pk__lt=carrier_changes.identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size+1]);visible=batch[:size]
    return dict(items=[project(row,side) for row in visible],total_count=count,has_next_page=len(batch)>size,end_id=visible[-1].pk if visible else None)


def summary(request):
    rows=scope(actor(request,'operator'),'operator')
    return rows.aggregate(total=Count('id'),requested=Count('id',filter=Q(status='REQUESTED')),
        active=Count('id',filter=Q(status__in=['PICKED_UP','IN_TRANSIT','OUT_FOR_DELIVERY'])),
        exceptions=Count('id',filter=Q(status='EXCEPTION')),delivered=Count('id',filter=Q(status='DELIVERED')),
        returned=Count('id',filter=Q(status='RETURNED')),canceled=Count('id',filter=Q(status='CANCELED')))


def replay(user,ref,hashed,side):
    event=Event.objects.filter(actor=user,client_reference=ref).first()
    if event:
        if event.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return owned(user,event.delivery_id,side)


def append(row,user,ref,hashed,kind,message='',location='',occurred_at=None):
    Event.objects.create(delivery=row,actor=user,client_reference=ref,digest=hashed,revision=row.revision,
        status=row.status,kind=kind,fee=row.fee,fee_finalized=row.fee_finalized,location=location,message=message,
        occurred_at=occurred_at or timezone.now())


def current_terms(ent,row=None):
    terms=seller_delivery.accepted_arrangement(ent)
    if terms.get('carrier_code')!=CARRIER or row and (row.delivery_revision!=ent.delivery_revision or row.arrangement!=terms):
        raise DomainError(ErrorCode.CONFLICT,'deliveryRevision','The agreed delivery service changed. Refresh this order.')
    return terms


def pickup_eligibility(ent,work,native):
    carrier_changes.eligible(ent,work,native)
    if work.status!='READY_FOR_HANDOVER' or seller_orders.holds(ent,work):raise DomainError(ErrorCode.SELLER_ORDER_HOLD)
    if ent.placement.currency!='VND':raise DomainError(ErrorCode.VALIDATION_INVALID,'currency','Fuzcake delivery currently quotes in VND.')


def quote(quantity):
    p=config();amount=p['base_fee_vnd']+max(0,quantity-1)*p['additional_item_fee_vnd']
    if amount>p['max_fee_vnd']:raise DomainError(ErrorCode.VALIDATION_INVALID,'fee','This parcel needs a different delivery quote. Contact support.')
    return Decimal(amount),dict(base_fee_vnd=p['base_fee_vnd'],additional_item_fee_vnd=p['additional_item_fee_vnd'],quantity=quantity)


def request_pickup(request,entitlement_id,pickup_address_id,expected_address_updated_at,expected_revision,expected_snapshot_revision,client_reference):
    user=actor(request,'seller')
    ent=seller_orders.scoped(user).select_related('placement','store').filter(pk=carrier_changes.identifier(entitlement_id,'entitlementId')).first()
    if ent is None:raise DomainError(ErrorCode.NOT_FOUND,'entitlementId')
    address_id=carrier_changes.identifier(pickup_address_id,'pickupAddressId')
    for field,value in [('expectedRevision',expected_revision),('expectedSnapshotRevision',expected_snapshot_revision)]:carrier_changes.revision(value,field,1)
    if not isinstance(expected_address_updated_at,datetime) or timezone.is_naive(expected_address_updated_at):raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedAddressUpdatedAt')
    ref=carrier_changes.nonce(client_reference)
    hashed=carrier_changes.digest(['PICKUP',ent.pk,address_id,expected_address_updated_at.astimezone(dt_timezone.utc).isoformat(),expected_revision,expected_snapshot_revision])
    old=replay(user,ref,hashed,'seller')
    if old:return project(old,'seller'),False
    actor(request,'seller',True);provenance.gate('MANUAL')
    native,_=cancellations.read_native(ent.placement)
    with transaction.atomic():
        user=participants(request,ent,'seller',True)
        ent,work=carrier_changes.lock_entitlement(user,ent,True)
        old=replay(user,ref,hashed,'seller')
        if old:return project(old,'seller'),False
        pickup_eligibility(ent,work,native);terms=current_terms(ent)
        if work.revision!=expected_revision or work.snapshot_revision!=expected_snapshot_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        address=Address.objects.filter(pk=address_id,user=user).first()
        if address is None:raise DomainError(ErrorCode.NOT_FOUND,'pickupAddressId')
        if address.updated_at!=expected_address_updated_at:raise DomainError(ErrorCode.CONFLICT,'expectedAddressUpdatedAt')
        if not all(getattr(address,key).strip() for key in ('recipient','street_line1','city')):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'pickupAddressId','Complete the pickup contact and address before arranging collection.')
        if address.country!='VN':raise DomainError(ErrorCode.VALIDATION_INVALID,'pickupAddressId','Fuzcake delivery currently serves addresses in Vietnam.')
        rows=Delivery.objects.filter(entitlement=ent)
        if rows.exclude(status__in=TERMINAL).exists():raise DomainError(ErrorCode.CONFLICT,'entitlementId','A pickup is already arranged for this order.')
        if rows.count()>=config()['max_requests']:raise DomainError(ErrorCode.RATE_LIMITED)
        _,snapshot=orders.native_order(native,ent.placement);destination=snapshot['shipping_address']
        if not destination or destination['country']!='VN':raise DomainError(ErrorCode.VALIDATION_INVALID,'destination','Check the recipient delivery address.')
        fee,tariff=quote(ent.quantity)
        pickup={key:getattr(address,key) for key in ('recipient','phone_number','company','street_line1','street_line2','city','district','region','postal_code','country','delivery_note')}
        row=Delivery.objects.create(entitlement=ent,requested_by=user,delivery_revision=ent.delivery_revision,
            arrangement=copy.deepcopy(terms),pickup_address=pickup,destination=destination,
            tracking_number='FZC-'+uuid.uuid4().hex.upper(),fee=fee,tariff=tariff)
        row.tracking_number=f'FZC-{row.pk:012d}';row.save(update_fields=['tracking_number'])
        append(row,user,ref,hashed,'REQUESTED')
        return project(row,'seller'),True


def cancel(request,id,expected_revision,client_reference):
    user=actor(request,'seller');preview=owned(user,id,'seller')
    carrier_changes.revision(expected_revision,'expectedRevision',1)
    ref=carrier_changes.nonce(client_reference);hashed=carrier_changes.digest(['CANCEL',preview.pk,expected_revision])
    old=replay(user,ref,hashed,'seller')
    if old:return project(old,'seller'),False
    with transaction.atomic():
        user=participants(request,preview.entitlement,'seller')
        ent,_=carrier_changes.lock_entitlement(user,preview.entitlement,True)
        row=Delivery.objects.select_for_update().get(pk=preview.pk)
        old=replay(user,ref,hashed,'seller')
        if old:return project(old,'seller'),False
        if row.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        if row.status!='REQUESTED' or row.shipment_id:raise DomainError(ErrorCode.SELLER_ORDER_STATE)
        row.status='CANCELED';row.revision+=1;row.save(update_fields=['status','revision','updated_at'])
        append(row,user,ref,hashed,'CANCELED')
        return project(row,'seller'),True


def cancel_for_carrier_change(ent,user):
    """Caller holds participants/order/work locks in the buyer approval transaction."""
    for row in Delivery.objects.select_for_update().filter(entitlement=ent,status='REQUESTED',shipment__isnull=True).order_by('id'):
        row.status='CANCELED';row.revision+=1;row.save(update_fields=['status','revision','updated_at'])
        append(row,user,uuid.uuid4(),carrier_changes.digest(['CARRIER_CHANGED',row.pk,ent.delivery_revision]),'DELIVERY_CHANGED',
            message='The buyer approved a different delivery service. This pickup was canceled.')


def money(value):
    try:
        if isinstance(value,bool):raise ValueError()
        result=Decimal(str(value))
        if not result.is_finite() or result<0 or result!=result.to_integral_value() or result>1000000000:raise ValueError()
        return Decimal(0) if result==0 else result.quantize(Decimal('1'))
    except (ValueError,InvalidOperation):raise DomainError(ErrorCode.VALIDATION_INVALID,'fee') from None


def update(request,id,expected_revision,status,client_reference,operations_confirmed,fee=None,location='',message='',occurred_at=None,correction=False):
    user=actor(request,'operator',True,gate=False);provenance.ack(operations_confirmed)
    preview=owned(user,id,'operator');carrier_changes.revision(expected_revision,'expectedRevision',1)
    if status not in TRANSITIONS:raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
    if type(correction) is not bool:raise DomainError(ErrorCode.VALIDATION_INVALID,'correction')
    location=seller_orders.text(location,'location',200);message=seller_orders.text(message,'message',1000)
    if occurred_at is not None and (not isinstance(occurred_at,datetime) or timezone.is_naive(occurred_at)):raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
    if fee is not None:fee=money(fee)
    ref=carrier_changes.nonce(client_reference)
    hashed=carrier_changes.digest(['UPDATE',preview.pk,expected_revision,status,format(fee,'f') if fee is not None else None,location,message,occurred_at.astimezone(dt_timezone.utc).isoformat() if occurred_at else None,correction])
    old=replay(user,ref,hashed,'operator')
    if old:return project(old,'operator'),False
    if not preview.shipment_id and status!='CANCELED':actor(request,'operator',True)
    if fee is not None and fee>config()['max_fee_vnd']:raise DomainError(ErrorCode.VALIDATION_INVALID,'fee')
    first_pickup=not preview.shipment_id and status not in ('REQUESTED','CANCELED')
    if first_pickup:native,_=cancellations.read_native(preview.entitlement.placement)
    with transaction.atomic():
        user=participants(request,preview.entitlement,'operator',True,gate=False);provenance.ack(operations_confirmed)
        ent,work=carrier_changes.lock_entitlement(user,preview.entitlement,False,operator=True)
        row=Delivery.objects.select_for_update().get(pk=preview.pk)
        old=replay(user,ref,hashed,'operator')
        if old:return project(old,'operator'),False
        if row.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        if not row.shipment_id and status!='CANCELED' and not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
        if not correction and status not in TRANSITIONS[row.status] and not (status=='REQUESTED' and row.status=='REQUESTED'):
            raise DomainError(ErrorCode.DEMO_SHIPMENT_STATE)
        if row.shipment_id and status=='REQUESTED':raise DomainError(ErrorCode.DEMO_SHIPMENT_STATE)
        if not row.shipment_id and status!='CANCELED':current_terms(ent,row)
        if status not in TERMINAL and Delivery.objects.filter(entitlement=ent).exclude(pk=row.pk).exclude(status__in=TERMINAL).exists():
            raise DomainError(ErrorCode.CONFLICT,'id')
        limit=config()['max_events'];terminal=status in TERMINAL
        if row.revision >= (limit if terminal else limit-1):raise DomainError(ErrorCode.RATE_LIMITED)
        date=occurred_at or timezone.now();previous=row.events.order_by('-revision').first()
        if date>timezone.now() or not correction and date<previous.occurred_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
        if fee is not None:
            if row.fee_finalized and not correction:raise DomainError(ErrorCode.CONFLICT,'fee','Use a courier correction to change a confirmed delivery fee.')
            row.fee=fee
        created_shipment=False
        if not row.shipment_id and status not in ('REQUESTED','CANCELED'):
            pickup_eligibility(ent,work,native);current_terms(ent,row)
            _,snapshot=orders.native_order(native,ent.placement)
            if snapshot['shipping_address']!=row.destination:raise DomainError(ErrorCode.CONFLICT,'destination','The recipient address changed. Arrange a new pickup.')
            if DemoShipment.objects.filter(placement=ent.placement).count()>=settings.POLICY['demo_shipping']['max_shipments']:raise DomainError(ErrorCode.DEMO_SHIPMENT_LIMIT)
            observed=seller_orders.slice_snapshot(native,ent.placement,ent)
            cancellations.cache_native(ent.placement,native)
            if observed!=work.snapshot:
                work.snapshot=observed;work.snapshot_digest=seller_orders.digest(observed);work.snapshot_revision+=1
            work.observed_at=timezone.now()
            shipment=DemoShipment.objects.create(placement=ent.placement,entitlement=ent,created_by=user,client_reference=uuid.uuid4(),
                digest=hashed,carrier=CARRIER,tracking_number=row.tracking_number,status=status,mode='MANUAL',
                handover_reference='Fuzcake dispatch '+row.tracking_number)
            row.shipment=shipment;row.fee_finalized=True;row.status=status;created_shipment=True
            # Link first so generic shipment/preparation notifications and updates
            # recognize the platform-managed record throughout this transaction.
            row.save(update_fields=['shipment','fee_finalized','status'])
            work.shipment=shipment;work.status='HANDED_OVER';work.revision+=1;work.shipping_fee=row.fee;work.shipping_currency='VND'
            work.save(update_fields=['shipment','status','revision','shipping_fee','shipping_currency','snapshot','snapshot_digest','snapshot_revision','observed_at','updated_at'])
            SellerOrderWorkEvent.objects.create(work=work,actor=user,client_reference=uuid.uuid4(),digest=hashed,revision=work.revision,
                snapshot_revision=work.snapshot_revision,snapshot=work.snapshot,status='HANDED_OVER',message='fuzcake Delivery recorded the parcel handover.')
        if row.shipment_id:
            shipment=DemoShipment.objects.select_for_update().get(pk=row.shipment_id)
            next_revision=1 if created_shipment else shipment.revision+1
            maximum=settings.POLICY['demo_shipping']['max_events']
            if next_revision>(maximum if terminal else maximum-1):raise DomainError(ErrorCode.DEMO_SHIPMENT_LIMIT)
            shipment.status=status
            if not created_shipment:shipment.revision+=1
            shipment.save(update_fields=['status','revision','updated_at'])
            DemoShipmentEvent.objects.create(shipment=shipment,actor=user,client_reference=uuid.uuid4(),digest=hashed,
                revision=shipment.revision,status=status,occurred_at=date,location=location,message=message)
            work.shipping_fee=row.fee;work.shipping_currency='VND';work.save(update_fields=['shipping_fee','shipping_currency'])
        row.status=status;row.revision+=1
        row.save(update_fields=['status','revision','fee','fee_finalized','shipment','updated_at'])
        append(row,user,ref,hashed,'CORRECTION' if correction else 'OBSERVATION',message,location,date)
        return project(row,'operator'),True
