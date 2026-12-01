# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only native fulfillment visibility and explicit local receipt confirmation."""
import hashlib
import hmac
import json
import uuid
from collections import Counter
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from . import orders, order_client
from .models import OrderPlacement, OrderDeliverySnapshot, OrderReceiptConfirmation, DemoShipment

FULFILLMENT_STATUSES=('FULFILLED','REFUNDED','RETURNED','REPLACED','REFUNDED_AND_RETURNED','CANCELED','WAITING_FOR_APPROVAL')
READ='query($id:ID!){order(id:$id){'+orders.FIELDS+''' lines{id quantityFulfilled isShippingRequired}
    fulfillments{id status trackingNumber created lines{quantity orderLine{id}}}}}'''


def gate(receipt=False):
    p=orders.config()
    if not p['delivery_enabled'] or (receipt and not p['receipt_enabled']):raise DomainError(ErrorCode.FEATURE_DISABLED)


def owned(request,id,lock=False,receipt=False):
    """Re-read identity and ownership before any native read or private projection."""
    user=orders.actor(request,lock=lock);orders.history_gate();gate(receipt)
    from apps.accounts.administration import identifier
    rows=OrderPlacement.objects.select_for_update() if lock else OrderPlacement.objects
    row=rows.filter(pk=identifier(id),user=user,state__in=orders.CREATED).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return user,row


def reference(row,native_id):
    """Render a stable owner/order-bound handle, never the native fulfillment ID."""
    value=json.dumps(['cxtra.order.shipment.v1',row.pk,row.native_order_id,native_id],separators=(',',':'))
    return hmac.new(settings.SECRET_KEY.encode(),value.encode(),hashlib.sha256).hexdigest()


def aware(value):
    date=parse_datetime(value)
    if date is None or timezone.is_naive(date):raise ValueError('Invalid native timestamp')
    return date


def decode(value,row):
    """Bind every fulfillment line to this native order before publishing shipment information.

    Eligibility is a conservative prerequisite for recording an owner statement,
    never evidence that a carrier actually delivered the parcel.
    """
    orders.native_order(value,row)
    try:
        if value['id']!=row.native_order_id:raise ValueError('Wrong native order')
        native_updated=aware(value['updatedAt'])
        items={};shipping={};quantity_complete=True
        for line in value['lines']:
            id=line['id']
            if not isinstance(id,str) or not id or len(id)>255 or id in items:raise ValueError('Invalid native line identity')
            if type(line['quantityFulfilled']) is not int or not 0<=line['quantityFulfilled']<=line['quantity'] or type(line['isShippingRequired']) is not bool:
                raise ValueError('Invalid native fulfillment quantity')
            items[id]=line
            if line['isShippingRequired']:shipping[id]=line['quantity']
            quantity_complete=quantity_complete and line['quantityFulfilled']==line['quantity']
        fulfillments=value['fulfillments'];p=orders.config()
        if not isinstance(fulfillments,list) or len(fulfillments)>p['max_shipments']:raise ValueError('Invalid fulfillment list')
        seen=set();covered=Counter();shipments=[];unavailable=False;unsupported=False
        for shipment in fulfillments:
            id=shipment['id']
            if not isinstance(id,str) or not id or len(id)>255 or id in seen:raise ValueError('Invalid fulfillment identity')
            seen.add(id)
            if shipment['status'] not in FULFILLMENT_STATUSES:raise ValueError('Unknown fulfillment state')
            tracking=shipment['trackingNumber']
            if not isinstance(tracking,str) or len(tracking)>p['tracking_max_length'] or any(ord(c)<32 or ord(c)==127 for c in tracking):
                raise ValueError('Invalid tracking number')
            aware(shipment['created'])
            lines=shipment['lines']
            if lines is None:
                lines=[];unavailable=True
            if not isinstance(lines,list) or len(lines)>p['max_order_lines']:raise ValueError('Invalid fulfillment lines')
            projected=[];line_ids=set()
            for entry in lines:
                if entry['orderLine'] is None:
                    unavailable=True;continue
                line_id=entry['orderLine']['id']
                if line_id not in items or line_id in line_ids:raise ValueError('Foreign or duplicate order line')
                line_ids.add(line_id);line=items[line_id];quantity=entry['quantity']
                if type(quantity) is not int or not 1<=quantity<=line['quantity']:raise ValueError('Invalid shipment quantity')
                projected.append(dict(product_name=line['productName'],variant_name=line['variantName'],sku=line['productSku'],quantity=quantity,
                    shipping_required=line['isShippingRequired']))
                if shipment['status']=='FULFILLED' and line_id in shipping:covered[line_id]+=quantity
            if shipment['status'] not in ('FULFILLED','CANCELED'):unsupported=True
            shipments.append(dict(reference=reference(row,id),status=shipment['status'],tracking_number=tracking,created_at=shipment['created'],lines=projected))
        issues=[]
        if not value['isShippingRequired'] or not shipping:issues.append('ORDER_NOT_SHIPPING')
        if value['status']!='FULFILLED':issues.append('ORDER_NOT_FULFILLED')
        if not quantity_complete:issues.append('QUANTITY_NOT_FULFILLED')
        if dict(covered)!=shipping:issues.append('SHIPMENT_COVERAGE_INCOMPLETE')
        if unsupported:issues.append('FULFILLMENT_STATE_REQUIRES_REVIEW')
        if unavailable:issues.append('FULFILLMENT_LINES_UNAVAILABLE')
        demo_delivered=DemoShipment.objects.filter(placement=row,status='DELIVERED').exists()
        if demo_delivered:issues=[]
        shipments.sort(key=lambda item:item['reference'])
        payload=dict(order_status=value['status'],order_updated_at=value['updatedAt'],shipping_method=value['shippingMethodName'],
            shipments=shipments,can_confirm_receipt=(not issues) or demo_delivered,confirmation_issues=issues,source='SALEOR_FULFILLMENTS')
        digest=hashlib.sha256(json.dumps([row.native_order_id,payload],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        return payload,digest,native_updated
    except (KeyError,TypeError,ValueError):orders.invalid_provider()


def project(snapshot):
    """Convert JSON dates for GraphQL without adding private native identifiers."""
    payload=snapshot.payload
    shipments=[{**item,'created_at':parse_datetime(item['created_at'])} for item in payload['shipments']]
    return dict(id=snapshot.placement_id,revision=snapshot.revision,observed_at=snapshot.observed_at,
        **{k:v for k,v in payload.items() if k not in ('shipments','order_updated_at')},
        order_updated_at=parse_datetime(payload['order_updated_at']),shipments=shipments)


def receipt_project(receipt):
    return dict(source=receipt.snapshot.get('source','BUYER_NATIVE_FULFILLMENT_RECEIPT'),id=receipt.placement_id,client_reference=receipt.client_reference,delivery_revision=receipt.delivery_revision,
        confirmed_at=receipt.confirmed_at,order_status_at_confirmation=receipt.snapshot['order_status'],
        order_updated_at=parse_datetime(receipt.snapshot['order_updated_at']))


def get(request,id):
    """Read a cached delivery view; null means not refreshed, not an empty native shipment list."""
    _,row=owned(request,id)
    snapshot=OrderDeliverySnapshot.objects.filter(placement=row).first()
    return project(snapshot) if snapshot else None


def get_receipt(request,id):
    """Return the immutable owner statement, even if later native state changes."""
    _,row=owned(request,id)
    receipt=OrderReceiptConfirmation.objects.filter(placement=row).first()
    return receipt_project(receipt) if receipt else None


@transaction.atomic
def persist(request,id,value):
    """Atomically update both order and delivery snapshots after a bound native read."""
    _,row=owned(request,id,lock=True)
    payload,digest,native_updated=decode(value,row)
    if row.snapshot and native_updated<parse_datetime(row.snapshot['updated_at']):raise DomainError(ErrorCode.CONFLICT,'order')
    snapshot=OrderDeliverySnapshot.objects.select_for_update().filter(placement=row).first()
    if snapshot and native_updated<snapshot.native_updated_at:raise DomainError(ErrorCode.CONFLICT,'order')
    # The locks are already actor then placement, as in finish(); no native write is performed.
    orders.finish(row.pk,value,initial=False)
    if snapshot is None:
        snapshot=OrderDeliverySnapshot.objects.create(placement=row,digest=digest,payload=payload,native_updated_at=native_updated,observed_at=timezone.now())
    else:
        if snapshot.digest!=digest:
            snapshot.revision+=1;snapshot.digest=digest;snapshot.payload=payload
        snapshot.native_updated_at=native_updated;snapshot.observed_at=timezone.now()
        snapshot.save(update_fields=['revision','digest','payload','native_updated_at','observed_at'])
    return project(snapshot)


def refresh(request,id):
    """Explicit native query only; failure never clears cached shipments or pretends delivery."""
    _,row=owned(request,id)
    data=order_client.query(READ,{'id':row.native_order_id})
    if not isinstance(data,dict) or data.get('order') is None:orders.invalid_provider()
    return persist(request,id,data['order'])


def confirmation_input(client_reference,expected_delivery_revision,received):
    if received is not True:raise DomainError(ErrorCode.ORDER_RECEIPT_ACK_REQUIRED,'received')
    if type(expected_delivery_revision) is not int or not 1<=expected_delivery_revision<=2147483647:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedDeliveryRevision')
    try:return uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'clientReference') from None


def existing_confirmation(user,row,ref):
    receipt=OrderReceiptConfirmation.objects.filter(placement=row).first()
    if receipt:
        if receipt.client_reference!=ref:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return receipt
    if OrderReceiptConfirmation.objects.filter(confirmed_by=user,client_reference=ref).exists():
        raise DomainError(ErrorCode.CONFLICT,'clientReference')
    return None


def confirm(request,id,client_reference,expected_delivery_revision,received):
    """Record only the caller's explicit receipt of a fully fulfilled order.

    A fresh native read happens before the final local transaction. Revision and
    digest protect local concurrent refreshes; this is not a native Saleor CAS,
    courier-delivery proof or payment confirmation.
    """
    ref=confirmation_input(client_reference,expected_delivery_revision,received)
    with transaction.atomic():
        user,row=owned(request,id,lock=True,receipt=True)
        existing=existing_confirmation(user,row,ref)
        if existing:return receipt_project(existing),False
        snapshot=OrderDeliverySnapshot.objects.filter(placement=row).first()
        if snapshot is None or snapshot.revision!=expected_delivery_revision:raise DomainError(ErrorCode.CONFLICT,'expectedDeliveryRevision')
    # Network reads are outside account/order row locks. refresh rechecks identity before saving.
    fresh=refresh(request,id)
    if fresh['revision']!=expected_delivery_revision:raise DomainError(ErrorCode.CONFLICT,'expectedDeliveryRevision')
    with transaction.atomic():
        user,row=owned(request,id,lock=True,receipt=True)
        existing=existing_confirmation(user,row,ref)
        if existing:return receipt_project(existing),False
        snapshot=OrderDeliverySnapshot.objects.select_for_update().get(placement=row)
        if snapshot.revision!=expected_delivery_revision:raise DomainError(ErrorCode.CONFLICT,'expectedDeliveryRevision')
        if parse_datetime(row.snapshot['updated_at'])!=snapshot.native_updated_at or row.snapshot['status']!=snapshot.payload['order_status']:raise DomainError(ErrorCode.CONFLICT,'order')
        if not snapshot.payload['can_confirm_receipt'] and not DemoShipment.objects.filter(placement=row,status='DELIVERED').exists():
            raise DomainError(ErrorCode.ORDER_RECEIPT_NOT_READY)
        receipt=OrderReceiptConfirmation.objects.create(placement=row,confirmed_by=user,client_reference=ref,
            delivery_revision=snapshot.revision,delivery_digest=snapshot.digest,snapshot=snapshot.payload)
        return receipt_project(receipt),True
