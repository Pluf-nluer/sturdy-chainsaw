# SPDX-License-Identifier: AGPL-3.0-only
"""Permissioned platform order inbox; native refresh/reconciliation is read-only."""
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from . import orders, order_client
from .models import OrderPlacement, OrderSellerEntitlement


def actor(request, lock=False):
    current=require_user(request)
    user=(User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if user.role!='ADMIN' or not user.has_perm('commerce.manage_platform_orders'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    orders.history_gate()
    return user


def row(id):
    value=OrderPlacement.objects.select_related('user').filter(pk=identifier(id)).first()
    if value is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return value


def project(value):
    snap=value.snapshot or {}
    return dict(id=value.pk,number=snap.get('number'),state=value.state,native_status=snap.get('status'),
        payment_method=value.payment_method,is_paid=snap.get('is_paid'),
        total=(snap.get('total') or {}).get('gross') or dict(amount=str(value.expected_total),currency=value.currency),
        buyer_name=value.user.display_name or value.user.username,buyer_username=value.user.username,
        created_at=value.created_at,observed_at=value.observed_at,attention_reasons=value.attention_reasons)


def listing(request, first=None, before_id=None, state=None, search=None, native_status=None):
    actor(request);size=settings.POLICY['orders']['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=settings.POLICY['orders']['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    rows=OrderPlacement.objects.select_related('user').all()
    if state:
        allowed={'PENDING':orders.PENDING,'CREATED':orders.CREATED,'REJECTED':('REJECTED',),'CREATED_REVIEW_REQUIRED':('CREATED_REVIEW_REQUIRED',)}
        if state not in allowed:raise DomainError(ErrorCode.VALIDATION_INVALID,'state')
        rows=rows.filter(state__in=allowed[state])
    if native_status:
        if native_status not in orders.STATUSES:raise DomainError(ErrorCode.VALIDATION_INVALID,'nativeStatus')
        rows=rows.filter(snapshot__status=native_status)
    if search:
        if len(search)>120:raise DomainError(ErrorCode.VALIDATION_INVALID,'search')
        term=search.strip().lstrip('#')
        rows=rows.filter(Q(snapshot__number__icontains=term)|Q(user__username__icontains=term)|Q(user__display_name__icontains=term)|Q(seller_entitlements__store__name__icontains=term)).distinct()
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-pk')[:size+1]);items=batch[:size]
    return dict(items=[project(value) for value in items],has_next_page=len(batch)>size,end_id=items[-1].pk if items else None)


def summary(request):
    actor(request)
    return OrderPlacement.objects.aggregate(total=Count('pk'),pending=Count('pk',filter=Q(state__in=orders.PENDING)),
        review_required=Count('pk',filter=Q(state='CREATED_REVIEW_REQUIRED')),
        unconfirmed=Count('pk',filter=Q(state__in=orders.CREATED,snapshot__status='UNCONFIRMED')),
        canceled=Count('pk',filter=Q(snapshot__status='CANCELED')))


def detail(request,id):
    admin=actor(request);value=row(id)
    slices=[]
    for entitlement in OrderSellerEntitlement.objects.select_related('store','seller','seller_work__shipment').filter(placement=value):
        work=getattr(entitlement,'seller_work',None)
        slices.append(dict(id=entitlement.pk,store_name=entitlement.store.name,seller_name=entitlement.seller.display_name,
            status=work.status if work else 'NEW',quantity=entitlement.quantity,
            is_demo=work.mode=='DEMO' if work else False,source=('SELLER_DEMO_WORKFLOW' if work.mode=='DEMO' else 'SELLER_ORDER_PREPARATION') if work else 'UNRECORDED',
            carrier=work.shipment.carrier if work and work.shipment_id else '',tracking_number=work.shipment.tracking_number if work and work.shipment_id else '',
            lines=work.snapshot['lines'] if work else entitlement.line_snapshot or []))
    return dict(**project(value),client_reference=value.client_reference,failure_code=value.failure_code,
        order=orders.project(value)['order'],sellers=slices,
        can_manage_cancellations=admin.has_perm('commerce.manage_order_cancellations'),
        can_manage_shipments=admin.has_perm('commerce.view_manual_shipments'))


def refresh(request,id):
    actor(request);preview=row(id)
    if preview.state in orders.PENDING:
        native=orders.find_order(preview)
    elif preview.state in orders.CREATED:
        data=order_client.query(orders.READ,{'id':preview.native_order_id});native=data.get('order')
        if not native or native.get('id')!=preview.native_order_id:orders.invalid_provider()
    else:
        return detail(request,id)
    with transaction.atomic():
        actor(request,lock=True)
        if native is not None:
            value=orders.finish(preview.pk,native,initial=preview.state not in orders.CREATED)
    if native is not None:orders.enrich_seller_proof(value,native)
    return detail(request,id)
