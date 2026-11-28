# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded database leases, durable delivery and read-only upstream observations."""
import uuid
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from celery import shared_task
from django.db import transaction
from django.conf import settings
from django.utils import timezone
from apps.core.errors import DomainError
from .models import MaintenanceLease, ProductObservation, Subscription
from . import services as s


@contextmanager
def lease(name):
    now=timezone.now();token=str(uuid.uuid4())
    with transaction.atomic():
        row,_=MaintenanceLease.objects.get_or_create(name=name,defaults={'until':now})
        row=MaintenanceLease.objects.select_for_update().get(pk=name)
        acquired=row.until<=now
        if acquired:
            row.token=token;row.until=now+timedelta(minutes=10);row.save(update_fields=['token','until'])
    if not acquired:
        yield None;return
    try:yield row
    finally:MaintenanceLease.objects.filter(name=name,token=token).update(until=timezone.now())


def save_cursor(row,cursor):
    MaintenanceLease.objects.filter(name=row.name,token=row.token).update(cursor=str(cursor))


@shared_task
def deliver_notifications():
    if not settings.POLICY['notifications']['enabled']:return 0
    return s.dispatch(limit=20,batch_size=100)


@shared_task
def advance_notification_auctions():
    from django.conf import settings
    if not settings.POLICY['notifications']['enabled'] or not settings.POLICY['marketplace_auctions']['enabled']:return 0
    from apps.auctions.models import MarketplaceAuction, MarketplaceOffer
    from apps.auctions.marketplace import advance
    from .auction_events import auction_changed,offer_changed
    with lease('auction-clock') as job:
        if not job:return 0
        rows=MarketplaceAuction.objects.filter(status__in=['OPEN','SCO_OFFERED','AWAITING_PAYMENT'])
        if job.cursor:rows=rows.filter(pk__gt=job.cursor)
        ids=list(rows.order_by('pk').values_list('pk',flat=True)[:100])
        for id in ids:
            with transaction.atomic():
                row=MarketplaceAuction.objects.select_for_update(of=('self',)).select_related('product__store','owner').get(pk=id)
                advance(row)
                if row.status=='OPEN' and row.starts_at<=timezone.now():
                    # The start notice key must be independent of bidding revisions.
                    s.emit(f'auction-start:{row.pk}','AUCTIONS','AUCTION_STARTED','An auction has started',
                        f'{row.title}. Open the auction to review participation terms.',f'/auction/{row.pk}',
                        {'users':[row.owner_id],'auction':str(row.pk),'subscriptions':[{'kind':'AUCTION','id':str(row.pk)}]})
                for offer in MarketplaceOffer.objects.filter(auction=row,status='PAYMENT_DUE',expires_at__lte=timezone.now()).select_related('auction'):
                    offer_changed(offer,'DEADLINE_PASSED')
        save_cursor(job,ids[-1] if len(ids)==100 else '')
        return len(ids)


@shared_task
def observe_notification_orders():
    from django.conf import settings
    if not settings.POLICY['notifications']['enabled']:return 0
    from apps.commerce.models import OrderPlacement
    from apps.commerce.orders import refresh,CREATED
    with lease('order-observation') as job:
        if not job:return 0
        rows=OrderPlacement.objects.filter(state__in=CREATED,user__is_active=True)
        if job.cursor:rows=rows.filter(pk__gt=int(job.cursor))
        rows=list(rows.select_related('user').order_by('pk')[:10])
        for row in rows:
            try:refresh(SimpleNamespace(user=row.user),row.pk)
            except DomainError:continue  # Upstream failure is not an order-status event.
        save_cursor(job,rows[-1].pk if len(rows)==10 else '')
        return len(rows)


@shared_task
def observe_notification_products():
    from django.conf import settings
    if not settings.POLICY['notifications']['enabled']:return 0
    from apps.catalog.models import Favorite
    from apps.catalog.schema import CatalogQuery
    # A SQL UNION keeps both favorites and explicit follows in one bounded scan.
    with lease('product-observation') as job:
        if not job:return 0
        favorite_ids=Favorite.objects.filter(product_id__gt=job.cursor).order_by().values_list('product_id',flat=True)
        followed_ids=Subscription.objects.filter(kind='PRODUCT',object_id__gt=job.cursor).order_by().values_list('object_id',flat=True)
        candidates=list(favorite_ids.union(followed_ids).order_by('product_id')[:10])
        for product_id in candidates:
            try:product=CatalogQuery.resolve_product(None,None,product_id)
            except DomainError:continue  # A failed provider request never means unavailable.
            s.observe_product(product_id,product)
        save_cursor(job,candidates[-1] if len(candidates)==10 else '')
        return len(candidates)


@shared_task
def prune_notifications():
    return s.prune()
