# SPDX-License-Identifier: AGPL-3.0-only
"""Seller/admin warehouse observations without exposing native checkout capabilities."""
import re
from uuid import uuid4,UUID
from datetime import datetime
from django.utils import timezone
from django.db.models import Q
from django.conf import settings
from apps.commerce.orders import actor as require_user
from apps.catalog.management import scoped_product, platform_admin
from apps.core.errors import DomainError, ErrorCode
from apps.commerce.models import OrderPlacement
from .models import MarketplaceStockReservation as Lease
from .stock_provider import call


def get(request, product_id, warehouse_id=None, kind=None, before=None,created_from=None,created_until=None,expires_before=None):
    """Read native warehouse totals and authorized source links without exposing checkout capabilities."""
    user=require_user(request)
    product=scoped_product(user,product_id)
    if not product.variant_id:
        raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    if before is not None and (not isinstance(before,str) or not re.fullmatch(r'[AR]:[1-9][0-9]{0,18}',before)):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'before')
    if kind not in (None,'AUCTION','CHECKOUT','ORDER'):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'kind')
    dates=checked_dates(created_from=created_from,created_until=created_until,expires_before=expires_before)
    result=call('INVENTORY',uuid4(),channel=settings.SALEOR_CHANNEL,variantId=product.variant_id,
                warehouseId=str(warehouse_id) if warehouse_id else None,kind=kind,before=before,
                createdFrom=dates['created_from'],createdUntil=dates['created_until'],expiresBefore=dates['expires_before'])
    if (not isinstance(result.get('stocks'),list) or not isinstance(result.get('sources'),list)
            or type(result.get('totalCount')) is not int or len(result['sources'])>50 or len(result['stocks'])>100):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    result=sanitize(result)
    for source in result['sources']:
        reference=source.pop('sourceReference',None)
        source['sourceId']=None
        if source['kind']=='AUCTION':
            lease=Lease.objects.filter(reference=reference,auction__product=product,variant_id=product.variant_id).first()
            if lease:
                from .stock import business_deadline
                deadline=business_deadline(lease.auction)
                source.update(sourceId=str(lease.auction_id),state=lease.state,
                    observedAt=lease.observed_at.isoformat() if lease.observed_at else None,
                    releaseRequested=lease.release_requested,expiresAt=None,businessDeadline=deadline.isoformat() if deadline else None,
                    releaseRule='UNTIL_OBLIGATION_DISCHARGED')
        elif source['kind']=='ORDER':
            import base64
            native_id=base64.b64encode(('Order:'+str(reference)).encode()).decode()
            orders=OrderPlacement.objects.filter(native_order_id=native_id,
                seller_entitlements__store=product.store,seller_entitlements__seller_id=product.store.owner_id).distinct()
            order=orders.first()
            if order:source['sourceId']=str(order.pk)
    # Native data was read after authorization. Recheck ownership before projection.
    user=require_user(request)
    current=scoped_product(user,product_id)
    if current.store.owner_id!=product.store.owner_id and not platform_admin(user):
        raise DomainError(ErrorCode.NOT_FOUND)
    return dict(productId=str(product.pk),variantId=product.variant_id,**result)


def intents(request, product_id=None, state=None, first=None, before=None,search=None,created_from=None,created_until=None,deadline_before=None,needs_review=None):
    """Count the complete authorized scope before taking a stable local intent page."""
    user=require_user(request)
    rows=Lease.objects.select_related('auction__product','auction__owner')
    if not platform_admin(user):
        if user.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        rows=rows.filter(auction__owner=user)
    if product_id is not None:
        product=scoped_product(user,product_id)
        rows=rows.filter(auction__product=product)
    if state is not None:
        if state not in ('SUBMITTING','UNKNOWN','HELD','RELEASING','RELEASED','CONVERTED','REVIEW_REQUIRED'):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'state')
        rows=rows.filter(state=state)
    first=settings.POLICY['marketplace_auctions']['page_size'] if first is None else first
    if type(first) is not int or not 1<=first<=settings.POLICY['marketplace_auctions']['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    dates=checked_dates(created_from=created_from,created_until=created_until,deadline_before=deadline_before)
    if search is not None:
        if not isinstance(search,str) or not 1<=len(search.strip())<=255:raise DomainError(ErrorCode.VALIDATION_INVALID,'search')
        rows=rows.filter(Q(auction__product__sku__icontains=search.strip())|Q(auction__product__name__icontains=search.strip())|Q(auction__title__icontains=search.strip()))
    if dates['created_from']:rows=rows.filter(created_at__gte=created_from)
    if dates['created_until']:rows=rows.filter(created_at__lte=created_until)
    if dates['deadline_before']:
        rows=rows.filter(Q(auction__status='OPEN',auction__ends_at__lte=deadline_before)|Q(auction__offers__status__in=['PAYMENT_DUE','OFFERED'],auction__offers__expires_at__lte=deadline_before)).distinct()
    if needs_review is not None:
        if type(needs_review) is not bool:raise DomainError(ErrorCode.VALIDATION_INVALID,'needsReview')
        condition=(Q(state__in=['UNKNOWN','REVIEW_REQUIRED'])|~Q(failure_code='')|Q(auction__offers__review_required_at__isnull=False)|Q(auction__offers__order_bindings__active=True,auction__offers__order_bindings__placement__state__in=['SUBMITTING','UNKNOWN','CREATED_REVIEW_REQUIRED']))
        rows=(rows.filter(condition) if needs_review else rows.exclude(condition)).distinct()
    count=rows.count()
    if before is not None:
        if not str(before).isdigit() or not 0<int(before)<2**63:raise DomainError(ErrorCode.VALIDATION_INVALID,'before')
        rows=rows.filter(pk__lt=int(before))
    batch=list(rows.order_by('-id')[:first+1])
    from .stock import projection
    return dict(totalCount=count,hasNextPage=len(batch)>first,endId=str(batch[first-1].pk) if len(batch)>first else None,
        items=[dict(id=str(row.pk),productId=str(row.auction.product_id),productName=row.auction.product.name,
                    createdAt=row.created_at.isoformat(),**projection(row)) for row in batch[:first]])


def intent_detail(request,auction_id,before_event=None):
    """Read an owner or permitted admin timeline with a separate bounded event cursor."""
    user=require_user(request)
    row=Lease.objects.select_related('auction__product').filter(auction_id=auction_id).first()
    if row is None or (row.auction.owner_id!=user.pk and not platform_admin(user)):
        raise DomainError(ErrorCode.NOT_FOUND)
    events=row.auction.market_events.select_related('actor')
    event_count=events.count()
    if before_event is not None:
        if not str(before_event).isdigit() or not 0<int(before_event)<2**63:raise DomainError(ErrorCode.VALIDATION_INVALID,'beforeEvent')
        events=events.filter(pk__lt=int(before_event))
    batch=list(events.order_by('-id')[:51])
    from .stock import projection
    from .models import MarketplaceOrderBinding
    return dict(**projection(row),createdAt=row.created_at.isoformat(),
        releaseRequested=row.release_requested,releaseRule='UNTIL_OBLIGATION_DISCHARGED',
        orderIds=[str(binding.placement_id) for binding in MarketplaceOrderBinding.objects.filter(offer__auction=row.auction,active=True)],
        eventCount=event_count,hasNextEventPage=len(batch)>50,endEventId=str(batch[49].pk) if len(batch)>50 else None,
        events=[dict(id=str(event.pk),action=event.action,actor=event.actor.display_name,createdAt=event.created_at.isoformat())
                for event in batch[:50]])


def checked_dates(**values):
    """Require aware date filters and an ordered creation interval before native or ORM reads."""
    for field,value in values.items():
        if value is not None and (not isinstance(value,datetime) or timezone.is_naive(value)):
            raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    if values.get('created_from') and values.get('created_until') and values['created_from']>values['created_until']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'createdUntil')
    return {field:value.isoformat() if value else None for field,value in values.items()}


def sanitize(result):
    """Whitelist the native observation before projecting an owner-scoped response."""
    try:
        if result['channel']!=settings.SALEOR_CHANNEL or not re.fullmatch(r'[A-Z]{3}',result['currency']):raise ValueError()
        if type(result['trackInventory']) is not bool or type(result['hasNextPage']) is not bool or result['totalCount']<0:raise ValueError()
        stocks=[]
        for item in result['stocks']:
            if any(type(item[key]) is not int or item[key]<0 for key in ('onHand','allocated','reserved')):raise ValueError()
            if item['available'] is not None and (type(item['available']) is not int or item['available']<0):raise ValueError()
            UUID(item['warehouseId'])
            stocks.append({key:item[key] for key in ('stockId','warehouseId','onHand','allocated','reserved','available')})
        sources=[]
        for item in result['sources']:
            if item['kind'] not in ('AUCTION','CHECKOUT','ORDER') or item['state'] not in ('HELD','ALLOCATED'):raise ValueError()
            UUID(item['sourceReference']);UUID(item['warehouseId'])
            if type(item['quantity']) is not int or item['quantity']<1:raise ValueError()
            sources.append({key:item[key] for key in ('cursor','kind','state','sourceReference','warehouseId','quantity','createdAt','expiresAt')})
        return {**{key:result[key] for key in ('channel','currency','trackInventory','observedAt','totalCount','hasNextPage','endCursor')},
                'preorder':result.get('preorder'), 'stocks':stocks,'sources':sources}
    except (ValueError,KeyError,TypeError,AttributeError):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
