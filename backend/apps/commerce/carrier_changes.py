# SPDX-License-Identifier: AGPL-3.0-only
"""Buyer-approved carrier changes before handover; no booking, fulfillment or money writes.

Lock order is actor, order, store, entitlement, work, request, option. One pending
proposal blocks handover, while packing may continue. Terminal requests never
reopen, and successful retries only return the existing action's request.
"""
import copy
import hashlib
import json
import unicodedata
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.accounts.backends import LocalAwareBackend
from apps.core import provenance
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store
from . import orders, cancellations, seller_delivery, seller_orders
from .models import (OrderPlacement, OrderSellerEntitlement, SellerOrderWork, SellerOrderWorkEvent,
                     StoreDeliveryOption, DemoShipment, OrderCarrierChange, OrderCarrierChangeEvent)

STATUSES = ('PENDING', 'ACCEPTED', 'DECLINED', 'WITHDRAWN')


def config():
    return settings.POLICY['carrier_changes']


def actor(request, seller=False, lock=False, write=False):
    user = orders.actor(request, lock=lock)
    if seller and user.role not in ('SELLER', 'ADMIN'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    # Disabling new actions must not hide existing agreements and history.
    if write and not (config()['enabled'] and seller_delivery.enabled() and seller_orders.config()['enabled']):
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def scoped(user, seller):
    rows = OrderCarrierChange.objects.select_related('entitlement__placement', 'entitlement__store', 'proposed_by')
    if seller:
        return rows.filter(entitlement__seller=user, entitlement__store__owner=user)
    return rows.filter(entitlement__placement__user=user)


def get_row(user, id, seller=False):
    row = scoped(user, seller).filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    return row


def arrangement(value):
    return dict(option_name=value.get('name',''), carrier_code=value.get('carrier_code',''),
        carrier_name=(value.get('carrier') or {}).get('name',''), fee_payer=value.get('fee_payer',''),
        fee_notice=value.get('fee_notice',''), instructions=value.get('instructions',''))


def project(row):
    ent = row.entitlement
    return dict(id=row.pk, order_id=ent.placement_id, entitlement_id=ent.pk, store_id=ent.store_id,
        store_name=ent.store.name, status=row.status, revision=row.revision, base_delivery_revision=row.base_revision,
        applied_delivery_revision=row.applied_revision, reason=row.reason,
        previous=arrangement(row.previous_arrangement), proposed=arrangement(row.proposed_arrangement),
        requested_by=row.proposed_by.display_name, created_at=row.created_at, decided_at=row.decided_at,
        events=[dict(status=e.status, display_name=e.actor.display_name, created_at=e.created_at)
                for e in row.events.select_related('actor').order_by('id')])


def detail(request, id, seller=False):
    return project(get_row(actor(request,seller), id, seller))


def listing(request, seller=False, first=None, before_id=None, order_id=None, status=None):
    user = actor(request,seller)
    size = config()['page_size'] if first is None else first
    if type(size) is not int or not 1 <= size <= config()['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    rows = scoped(user,seller)
    if order_id is not None:
        rows = rows.filter(entitlement__placement_id=identifier(order_id,'orderId'))
    if status is not None:
        if status not in STATUSES:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows = rows.filter(status=status)
    count = rows.count()
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch = list(rows.order_by('-pk')[:size+1]); visible = batch[:size]
    return dict(items=[project(r) for r in visible], total_count=count,
                has_next_page=len(batch)>size, end_id=visible[-1].pk if visible else None)


def nonce(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'clientReference') from None


def revision(value, field, minimum=0):
    if type(value) is not int or not minimum <= value < 2**31:
        raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    return value


def digest(values):
    return hashlib.sha256(json.dumps(values,separators=(',',':')).encode()).hexdigest()


def replay(user, reference, hashed, seller):
    event = OrderCarrierChangeEvent.objects.filter(actor=user,client_reference=reference).first()
    if event:
        if event.digest != hashed:
            raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return get_row(user,event.change_id,seller)


def lock_entitlement(user, preview, seller, operator=False):
    order = OrderPlacement.objects.select_for_update().get(pk=preview.placement_id)
    Store.objects.select_for_update().get(pk=preview.store_id)
    ent = OrderSellerEntitlement.objects.select_for_update(of=('self',)).select_related('store').get(pk=preview.pk)
    ent.placement = order
    if operator:
        permitted=user.role=='ADMIN' and user.has_perm('commerce.manage_fuzcake_delivery')
    elif seller:
        permitted = ent.seller_id == user.pk and ent.store.owner_id == user.pk
    else:
        permitted = order.user_id == user.pk
    if not permitted:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    work = SellerOrderWork.objects.select_for_update().filter(entitlement=ent).first()
    return ent, work


def lock_participants(request, preview, seller, write=False):
    """Lock both fixed participants in PK order before any order/store locks."""
    list(User.objects.select_for_update().filter(pk__in=[preview.seller_id,preview.placement.user_id]).order_by('pk'))
    return actor(request,seller,write=write)


def eligible(ent, work, native):
    """Validate fresh native line identity and local holds without cache/state writes."""
    order = ent.placement
    if order.state not in orders.CREATED:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    seller = User.objects.get(pk=ent.seller_id)
    if not LocalAwareBackend().user_can_authenticate(seller) or seller.role not in ('SELLER','ADMIN') or ent.store.owner_id != seller.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if ent.store.is_suspended:
        raise DomainError(ErrorCode.SELLER_ORDER_HOLD)
    if work is None:
        raise DomainError(ErrorCode.CONFLICT,'id','Refresh the seller order before requesting a delivery change.')
    provenance.require(work,'MANUAL')
    if work.status == 'HANDED_OVER' or DemoShipment.objects.filter(placement=order).filter(
            Q(entitlement=ent) | Q(entitlement__isnull=True)).exists():
        raise DomainError(ErrorCode.SELLER_ORDER_STATE)
    observed = seller_orders.slice_snapshot(native,order,ent)
    if parse_datetime(observed['native_updated_at']) < parse_datetime(order.snapshot['updated_at']):
        raise DomainError(ErrorCode.CONFLICT,'id','Refresh the order and try again.')
    blockers = [b for b in seller_orders.holds(ent,work) if b != 'CARRIER_CHANGE_PENDING']
    if blockers or observed['native_status'] not in ('UNCONFIRMED','UNFULFILLED'):
        raise DomainError(ErrorCode.SELLER_ORDER_HOLD)


def option_snapshot(ent, option_id, expected_revision):
    option = StoreDeliveryOption.objects.select_for_update().filter(pk=option_id,store_id=ent.store_id,active=True).first()
    if option is None or option.carrier_code not in seller_delivery.available_carriers():
        raise DomainError(ErrorCode.NOT_FOUND,'optionId')
    if option.revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT,'expectedOptionRevision')
    return dict(store_id=ent.store_id, store_name=ent.store.name, **seller_delivery.project(option))


def propose(request, entitlement_id, option_id, expected_option_revision, expected_delivery_revision, reason, client_reference):
    user = actor(request,True)
    ent = seller_orders.scoped(user).select_related('placement','store').filter(pk=identifier(entitlement_id,'entitlementId')).first()
    if ent is None:
        raise DomainError(ErrorCode.NOT_FOUND,'entitlementId')
    option_id = identifier(option_id,'optionId')
    revision(expected_option_revision,'expectedOptionRevision',1)
    revision(expected_delivery_revision,'expectedDeliveryRevision')
    if not isinstance(reason,str):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'reason')
    reason = unicodedata.normalize('NFC',reason).strip()
    if not 10 <= len(reason) <= 3000 or any(unicodedata.category(c) in ('Cc','Cs') for c in reason):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'reason')
    ref = nonce(client_reference)
    hashed = digest(['PROPOSE',ent.pk,option_id,expected_option_revision,expected_delivery_revision,reason])
    old = replay(user,ref,hashed,True)
    if old:return project(old),False
    if len(reason) > config()['reason_max_length']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'reason')
    actor(request,True,write=True); provenance.gate('MANUAL')
    native,_ = cancellations.read_native(ent.placement)
    with transaction.atomic():
        user = lock_participants(request,ent,True,write=True); provenance.gate('MANUAL')
        ent,work = lock_entitlement(user,ent,True)
        old = replay(user,ref,hashed,True)
        if old:return project(old),False
        eligible(ent,work,native)
        if ent.delivery_revision != expected_delivery_revision:
            raise DomainError(ErrorCode.CONFLICT,'expectedDeliveryRevision')
        rows = OrderCarrierChange.objects.filter(entitlement=ent)
        if rows.filter(status='PENDING').exists():
            raise DomainError(ErrorCode.CONFLICT,'entitlementId','A delivery change is already waiting for the buyer.')
        if rows.count() >= config()['max_requests']:
            raise DomainError(ErrorCode.RATE_LIMITED)
        previous = seller_delivery.accepted_arrangement(ent)
        proposed = option_snapshot(ent,option_id,expected_option_revision)
        if not previous.get('carrier_code') or previous['carrier_code'] == proposed['carrier_code']:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'optionId','Choose a different delivery service for an order with agreed delivery terms.')
        row = OrderCarrierChange.objects.create(entitlement=ent,proposed_by=user,option_id=option_id,
            option_revision=expected_option_revision,base_revision=ent.delivery_revision,
            previous_arrangement=copy.deepcopy(previous),proposed_arrangement=proposed,reason=reason)
        OrderCarrierChangeEvent.objects.create(change=row,actor=user,client_reference=ref,digest=hashed,status='PENDING')
        return project(row),True


def decide(request, id, expected_revision, client_reference, accept=None, withdraw=False):
    if type(withdraw) is not bool or withdraw and accept is not None:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'accept')
    seller = withdraw
    user = actor(request,seller)
    preview = get_row(user,id,seller)
    revision(expected_revision,'expectedRevision',1)
    if not withdraw and type(accept) is not bool:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'accept')
    status = 'WITHDRAWN' if withdraw else 'ACCEPTED' if accept else 'DECLINED'
    ref = nonce(client_reference); hashed = digest([status,preview.pk,expected_revision])
    old = replay(user,ref,hashed,seller)
    if old:return project(old),False
    # Closing a pending request remains available after the feature is disabled.
    if accept:
        actor(request,write=True); provenance.gate('MANUAL')
        native,_ = cancellations.read_native(preview.entitlement.placement)
    with transaction.atomic():
        user = lock_participants(request,preview.entitlement,seller,write=bool(accept))
        ent,work = lock_entitlement(user,preview.entitlement,seller)
        old = replay(user,ref,hashed,seller)
        if old:return project(old),False
        row = OrderCarrierChange.objects.select_for_update().get(pk=preview.pk)
        if withdraw and row.proposed_by_id != user.pk:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        if row.status != 'PENDING' or row.revision != expected_revision:
            raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        if accept:
            provenance.gate('MANUAL'); eligible(ent,work,native)
            if ent.delivery_revision != row.base_revision or seller_delivery.accepted_arrangement(ent) != row.previous_arrangement:
                raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
            current = option_snapshot(ent,row.option_id,row.option_revision)
            if current != row.proposed_arrangement:
                raise DomainError(ErrorCode.CONFLICT,'expectedOptionRevision')
            ent.delivery_revision += 1; ent.delivery_override = copy.deepcopy(row.proposed_arrangement)
            ent.save(update_fields=['delivery_revision','delivery_override'])
            from .fuzcake_delivery import cancel_for_carrier_change
            cancel_for_carrier_change(ent,user)
            row.applied_revision = ent.delivery_revision
            # Invalidate already-open handover forms and record why its revision changed.
            work.revision += 1; work.save(update_fields=['revision','updated_at'])
            SellerOrderWorkEvent.objects.create(work=work,actor=user,client_reference=uuid.uuid4(),digest=hashed,
                revision=work.revision,snapshot_revision=work.snapshot_revision,snapshot=work.snapshot,status=work.status,
                message='The buyer approved a different delivery service.')
        row.status = status; row.revision += 1; row.decided_at = timezone.now()
        row.save(update_fields=['status','revision','decided_at','applied_revision'])
        OrderCarrierChangeEvent.objects.create(change=row,actor=user,client_reference=ref,digest=hashed,status=status)
        return project(row),True
