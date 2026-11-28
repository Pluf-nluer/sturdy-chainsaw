# SPDX-License-Identifier: AGPL-3.0-only
"""Actual operator shipment records and retained demos; no carrier, native fulfillment, receipt or payment writes."""
import hashlib
import json
import uuid
from datetime import datetime
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from . import orders
from apps.core import provenance as pr
from .models import OrderPlacement, DemoShipment, DemoShipmentEvent, FuzcakeDelivery

TRANSITIONS={
    'CREATED':('PICKED_UP','CANCELED'),
    'PICKED_UP':('IN_TRANSIT','EXCEPTION','RETURNED'),
    'IN_TRANSIT':('IN_TRANSIT','OUT_FOR_DELIVERY','EXCEPTION','RETURNED'),
    'OUT_FOR_DELIVERY':('DELIVERED','EXCEPTION','RETURNED'),
    'EXCEPTION':('EXCEPTION','IN_TRANSIT','OUT_FOR_DELIVERY','RETURNED','CANCELED'),
    'DELIVERED':(), 'RETURNED':(), 'CANCELED':(),
}


def config():return settings.POLICY['demo_shipping']


def actor(request,admin=False,write=False,lock=False,mode='DEMO'):
    """Require an active fresh identity and dedicated administration permission, even on retries."""
    user=orders.actor(request,lock=lock)
    permission=('manage_manual_shipments' if write else 'view_manual_shipments') if mode=='MANUAL' else ('manage_demo_shipments' if write else 'view_demo_shipments')
    if admin and (user.role!='ADMIN' or not user.has_perm('commerce.'+permission)):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if not admin:orders.history_gate()
    return user


def text(value,field,maximum,required=False):
    if not isinstance(value,str):raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    value=value.strip()
    if len(value)>maximum or (required and not value) or any(ord(c)<32 or ord(c)==127 for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    return value


def reference(value):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'clientReference') from None


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def order(id,user=None,lock=False):
    rows=OrderPlacement.objects.select_for_update() if lock else OrderPlacement.objects
    if user is not None:rows=rows.filter(user=user)
    row=rows.filter(pk=identifier(id),state__in=orders.CREATED).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
    return row


def event_project(event,admin=False):
    return dict(id=event.pk,revision=event.revision,status=event.status,location=event.location,message=event.message,
        occurred_at=event.occurred_at,recorded_at=event.recorded_at,actor_id=event.actor_id if admin else None,evidence_reference=event.evidence_reference if admin else None)


def project(row,admin=False):
    return dict(handover_reference=row.handover_reference if admin else None,id=row.pk,order_id=row.placement_id,store_id=row.entitlement.store_id if row.entitlement_id else None,source=('SELLER_DEMO' if row.entitlement_id else 'ADMIN_DEMO') if row.mode=='DEMO' else ('SELLER_MANUAL' if row.entitlement_id else 'ADMIN_MANUAL'),is_demo=row.mode=='DEMO',carrier_verified=False,native_fulfillment_created=False,carrier=row.carrier,tracking_number=row.tracking_number,
        status=row.status,revision=row.revision,created_at=row.created_at,updated_at=row.updated_at,
        events=[event_project(event,admin) for event in row.events.order_by('revision')])


def listing(request,order_id,admin=False,mode='DEMO'):
    pr.validate(mode);user=actor(request,admin,mode=mode);row=order(order_id,None if admin else user)
    return [project(item,admin) for item in DemoShipment.objects.filter(placement=row,mode=mode).order_by('id')]


def admin_orders(request,first=None,before_id=None,mode='DEMO'):
    """Minimal order discovery for simulation; no contact details or native capabilities."""
    actor(request,admin=True,mode=mode)
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    rows=OrderPlacement.objects.filter(state__in=orders.CREATED)
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size+1]);items=batch[:size]
    return dict(items=[dict(id=r.pk,number=r.snapshot['number'],status=r.snapshot['status'],total=r.snapshot['total']['gross']) for r in items],
        has_next_page=len(batch)>size,end_id=items[-1].pk if items else None)


@transaction.atomic
def create(request,order_id,client_reference,carrier,tracking_number='',mode='DEMO',operations_confirmed=None,evidence_reference=None):
    """Create a provenance-bound shipment ledger and initial event atomically; retry never edits it."""
    user=actor(request,admin=True,write=True,lock=True,mode=mode);pr.gate(mode)
    if mode=='MANUAL':pr.ack(operations_confirmed)
    evidence=pr.evidence(evidence_reference,mode)
    ref=reference(client_reference);id=identifier(order_id,'orderId');p=config()
    carrier=text(carrier,'carrier',p['carrier_max_length'],True)
    tracking=text(tracking_number,'trackingNumber',p['tracking_max_length'])
    hashed=digest(pr.bind([id,carrier,tracking],mode,evidence))
    existing=DemoShipment.objects.filter(created_by=user,client_reference=ref).first()
    if existing:
        pr.require(existing,mode)
        if existing.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing,True),False
    if mode=='MANUAL':
        from .seller_delivery import normalize_carrier
        if normalize_carrier(carrier)=='FUZCAKE_DELIVERY':
            raise DomainError(ErrorCode.SELLER_ORDER_STATE,'carrier','Manage this courier through fuzcake Delivery.')
    row=order(id,lock=True)
    if mode=='MANUAL' and row.user_id==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if row.snapshot['status']=='CANCELED':raise DomainError(ErrorCode.DEMO_SHIPMENT_STATE)
    from .seller_orders import cancellation_hold
    if cancellation_hold(row.pk,None):raise DomainError(ErrorCode.SELLER_ORDER_HOLD)
    if DemoShipment.objects.filter(placement=row).count()>=p['max_shipments']:raise DomainError(ErrorCode.DEMO_SHIPMENT_LIMIT)
    shipment=DemoShipment.objects.create(placement=row,created_by=user,client_reference=ref,digest=hashed,carrier=carrier,tracking_number=tracking,mode=mode,evidence_reference=evidence)
    DemoShipmentEvent.objects.create(shipment=shipment,actor=user,client_reference=ref,digest=hashed,revision=1,status='CREATED',occurred_at=timezone.now(),evidence_reference=evidence)
    return project(shipment,True),True


@transaction.atomic
def update(request,id,client_reference,expected_revision,status,location='',message='',occurred_at=None,mode='DEMO',operations_confirmed=None,evidence_reference=None):
    """Append chronological operator observations with revision and evidence-bound UUID retries."""
    user=actor(request,admin=True,write=True,lock=True,mode=mode);pr.gate(mode)
    if mode=='MANUAL':pr.ack(operations_confirmed)
    evidence=pr.evidence(evidence_reference,mode);ref=reference(client_reference);p=config()
    if type(expected_revision) is not int or not 1<=expected_revision<=2147483646:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    if status not in TRANSITIONS:raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
    location=text(location,'location',p['location_max_length']);message=text(message,'message',p['message_max_length'])
    if occurred_at is not None and (not isinstance(occurred_at,datetime) or timezone.is_naive(occurred_at)):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
    hashed=digest(pr.bind([expected_revision,status,location,message,occurred_at.isoformat() if occurred_at else None],mode,evidence))
    # Read identity first, then use the shared order lock before the shipment lock.
    preview=DemoShipment.objects.filter(pk=identifier(id)).first()
    if preview is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    row=order(preview.placement_id,lock=True)
    shipment=DemoShipment.objects.select_for_update().get(pk=preview.pk)
    if FuzcakeDelivery.objects.filter(shipment=shipment).exists():
        raise DomainError(ErrorCode.CONFLICT,'id','Manage this parcel through fuzcake Delivery so its fee and delivery record stay together.')
    pr.require(shipment,mode)
    if mode=='MANUAL' and row.user_id==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    event=shipment.events.filter(client_reference=ref).first()
    if event:
        if event.actor_id!=user.pk or event.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(shipment,True),False
    if shipment.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    from .seller_orders import cancellation_hold
    if cancellation_hold(row.pk,shipment.entitlement_id):raise DomainError(ErrorCode.SELLER_ORDER_HOLD)
    if row.snapshot['status']=='CANCELED' or status not in TRANSITIONS[shipment.status]:raise DomainError(ErrorCode.DEMO_SHIPMENT_STATE)
    if shipment.revision>=p['max_events']:raise DomainError(ErrorCode.DEMO_SHIPMENT_LIMIT)
    date=occurred_at or timezone.now();previous=shipment.events.order_by('-revision').first()
    if date>timezone.now() or date<previous.occurred_at:raise DomainError(ErrorCode.VALIDATION_INVALID,'occurredAt')
    shipment.status=status;shipment.revision+=1;shipment.save(update_fields=['status','revision','updated_at'])
    DemoShipmentEvent.objects.create(shipment=shipment,actor=user,client_reference=ref,digest=hashed,revision=shipment.revision,status=status,
        location=location,message=message,occurred_at=date,evidence_reference=evidence)
    return project(shipment,True),True
