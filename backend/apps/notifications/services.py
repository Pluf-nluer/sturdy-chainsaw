# SPDX-License-Identifier: AGPL-3.0-only
"""Scoped inbox commands, validated subscriptions, public shop news and durable delivery."""
import hashlib
import json
from datetime import timedelta
from urllib.parse import quote
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q, Count, Max
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from .models import CATEGORIES, NotificationEvent as Event, Notification, NotificationPreference, Subscription, StoreNews, ProductObservation

CATEGORY_IDS = {v[0] for v in CATEGORIES}


def gate():
    if not settings.POLICY['notifications']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def actor(request):
    gate()
    return require_user(request)


def validate_category(value):
    if value is not None and value not in CATEGORY_IDS:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'category')


def emit(key, category, kind, title, body, target, audience):
    """Insert inside the domain transaction. No broker dependency or inline fanout."""
    if not settings.POLICY['notifications']['enabled']: return None
    validate_category(category)
    return Event.objects.get_or_create(key=key, defaults=dict(category=category,kind=kind,title=title[:250],
        body=body[:1000],target=target,audience=audience))[0]


def recipients(event):
    a=event.audience
    query=Q(pk__in=a.get('users',[]))
    for sub in a.get('subscriptions',[]):
        query |= Q(pk__in=Subscription.objects.filter(kind=sub['kind'],object_id=str(sub['id']),created_at__lte=event.created_at).values('user_id'))
        if sub['kind']=='PRODUCT':
            from apps.catalog.models import Favorite
            query |= Q(pk__in=Favorite.objects.filter(product_id=str(sub['id']),created_at__lte=event.created_at).values('user_id'))
        if sub['kind']=='PREVIEW':
            from apps.auctions.models import AuctionPreviewFollow
            query |= Q(pk__in=AuctionPreviewFollow.objects.filter(preview_id=sub['id'],active=True,created_at__lte=event.created_at).values('owner_id'))
    if a.get('auction'):
        from apps.auctions.models import MarketplaceBid
        query |= Q(pk__in=MarketplaceBid.objects.filter(auction_id=a['auction'],created_at__lte=event.created_at).values('bidder_id'))
    users=User.objects.filter(query,is_active=True).exclude(pk__in=a.get('exclude',[]))
    if a.get('admin_permission'):
        app,code=a['admin_permission'].split('.',1)
        from django.contrib.auth.models import Permission
        permission=Permission.objects.filter(content_type__app_label=app,codename=code).first()
        admins=User.objects.filter(role='ADMIN',is_active=True)
        if permission: admins=admins.filter(Q(is_superuser=True)|Q(user_permissions=permission)|Q(groups__permissions=permission))
        else: admins=admins.none()
        # Users created after the event do not receive historical operational alerts.
        users=User.objects.filter(Q(pk__in=users.values('pk'))|Q(pk__in=admins.filter(date_joined__lte=event.created_at).values('pk')),is_active=True)
    return users.exclude(pk__in=NotificationPreference.objects.filter(category=event.category,enabled=False).values('user_id')).distinct()


@transaction.atomic
def dispatch(limit=20, batch_size=100):
    """Checkpointed chunks, retry-safe recipient uniqueness, no skipped pending events."""
    gate()
    total=0
    # A bounded transaction checkpoints delivery; concurrent workers skip locked events.
    for _ in range(limit):
        rows=Event.objects.filter(delivered_at__isnull=True).order_by('id')
        from django.db import connection
        rows=rows.select_for_update(skip_locked=True) if connection.features.has_select_for_update_skip_locked else rows.select_for_update()
        event=rows.first()
        if not event: break
        ids=list(recipients(event).filter(pk__gt=event.recipient_after).order_by('pk').values_list('pk',flat=True)[:batch_size])
        targets=event.audience.get('targets',{})
        Notification.objects.bulk_create([Notification(user_id=uid,event=event,target=targets.get(str(uid),event.target)) for uid in ids],ignore_conflicts=True)
        total+=len(ids)
        if ids: event.recipient_after=ids[-1]
        if len(ids)<batch_size: event.delivered_at=timezone.now()
        event.save(update_fields=['recipient_after','delivered_at'])
    return total


def categories(request):
    user=actor(request)
    rows=Notification.objects.filter(user=user).values('event__category').annotate(total=Count('id'),unread=Count('id',filter=Q(read_at__isnull=True)))
    counts={r['event__category']:r for r in rows}
    disabled=set(NotificationPreference.objects.filter(user=user,enabled=False).values_list('category',flat=True))
    return [dict(id=key,label=label,description=description,total_count=counts.get(key,{}).get('total',0),
        unread_count=counts.get(key,{}).get('unread',0),enabled=key not in disabled) for key,label,description in CATEGORIES]


def summary(request):
    user=actor(request)
    rows=Notification.objects.filter(user=user)
    return dict(unread_count=rows.filter(read_at__isnull=True).count(),latest_id=rows.aggregate(v=Max('id'))['v'],categories=categories(request))


def inbox(request, category=None, unread_only=False, sort='NEWEST', after=None, first=20):
    user=actor(request);validate_category(category)
    first=20 if first is None else first
    unread_only=bool(unread_only)
    if sort not in ('NEWEST','OLDEST','UNREAD_FIRST') or type(first) is not int or not 1<=first<=50:
        raise DomainError(ErrorCode.VALIDATION_INVALID)
    rows=Notification.objects.filter(user=user)
    if category: rows=rows.filter(event__category=category)
    if unread_only: rows=rows.filter(read_at__isnull=True)
    signature=[user.pk,category,unread_only,sort]
    if after:
        try:
            token=signing.loads(after,salt='notification-cursor',max_age=86400)
            if token['filter']!=signature or type(token['id']) is not int: raise ValueError()
        except (signing.BadSignature,KeyError,ValueError,TypeError): raise DomainError(ErrorCode.VALIDATION_INVALID,'after')
        from django.utils.dateparse import parse_datetime
        try:
            stamp=parse_datetime(token['time'])
            if not stamp or timezone.is_naive(stamp): raise ValueError()
        except (KeyError,ValueError,TypeError): raise DomainError(ErrorCode.VALIDATION_INVALID,'after')
        older=Q(event__created_at__lt=stamp)|Q(event__created_at=stamp,id__lt=token['id'])
        newer=Q(event__created_at__gt=stamp)|Q(event__created_at=stamp,id__gt=token['id'])
        if sort=='UNREAD_FIRST':
            rows=rows.filter((Q(read_at__isnull=True)&older)|Q(read_at__isnull=False)) if token['unread'] else rows.filter(Q(read_at__isnull=False)&older)
        else: rows=rows.filter(newer if sort=='OLDEST' else older)
    if sort=='UNREAD_FIRST':
        from django.db.models import Case, When, IntegerField, Value
        rows=rows.annotate(rank=Case(When(read_at__isnull=True,then=Value(0)),default=Value(1),output_field=IntegerField())).order_by('rank','-event__created_at','-id')
    else: rows=rows.order_by('event__created_at','id') if sort=='OLDEST' else rows.order_by('-event__created_at','-id')
    data=list(rows.select_related('event')[:first+1]);more=len(data)>first;data=data[:first]
    cursor=signing.dumps(dict(filter=signature,id=data[-1].pk,time=data[-1].event.created_at.isoformat(),unread=data[-1].read_at is None),salt='notification-cursor') if more else None
    return dict(items=data,has_next_page=more,end_cursor=cursor,latest_id=Notification.objects.filter(user=user).aggregate(v=Max('id'))['v'])


def mark_read(request, id, read=True):
    user=actor(request)
    if type(read) is not bool: raise DomainError(ErrorCode.VALIDATION_INVALID,'read')
    row=Notification.objects.filter(user=user,pk=id)
    if not row.exists(): raise DomainError(ErrorCode.NOT_FOUND)
    if read: row.filter(read_at__isnull=True).update(read_at=timezone.now())
    else: row.update(read_at=None)


def mark_all(request, up_to_id, category=None):
    user=actor(request);validate_category(category)
    if up_to_id<1: raise DomainError(ErrorCode.VALIDATION_INVALID,'upToId')
    rows=Notification.objects.filter(user=user,id__lte=up_to_id,read_at__isnull=True)
    if category: rows=rows.filter(event__category=category)
    rows.update(read_at=timezone.now())


def preference(request, category, enabled):
    user=actor(request);validate_category(category)
    NotificationPreference.objects.update_or_create(user=user,category=category,defaults={'enabled':enabled})


def canonical(kind, object_id):
    import uuid
    value=str(object_id)
    try:
        if kind in ('AUCTION','PREVIEW'): value=str(uuid.UUID(value))
        elif kind=='STORE':
            value=str(int(value))
            if not 1<=int(value)<=9223372036854775807: raise ValueError()
        elif kind!='PRODUCT' or not 1<=len(value)<=255: raise ValueError()
    except (ValueError,TypeError,AttributeError): raise DomainError(ErrorCode.VALIDATION_INVALID,'objectId')
    return value


def subscription_state(request, kind, object_id):
    user=actor(request);value=canonical(kind,object_id)
    return Subscription.objects.filter(user=user,kind=kind,object_id=value).exists()


@transaction.atomic
def set_subscription(request, kind, object_id, followed):
    user=actor(request);value=canonical(kind,object_id)
    if not followed:
        if kind=='PREVIEW':
            from apps.auctions.models import AuctionPreviewFollow
            from apps.auctions.previews import unfollow
            for legacy in AuctionPreviewFollow.objects.filter(owner=user,preview_id=value,active=True).select_related('preview__plan'):
                unfollow(request,legacy.pk,mode=legacy.preview.plan.mode)
        Subscription.objects.filter(user=user,kind=kind,object_id=value).delete();return
    user=User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if not user.is_active: raise DomainError(ErrorCode.AUTH_REQUIRED)
    if Subscription.objects.filter(user=user,kind=kind,object_id=value).exists(): return
    if Subscription.objects.filter(user=user).count()>=1000: raise DomainError(ErrorCode.RATE_LIMITED)
    if kind=='STORE':
        from apps.stores.models import Store
        obj=Store.objects.filter(pk=value,is_active=True,is_suspended=False,owner__is_active=True).first()
        label=obj.name if obj else None;target=f'/shop/{obj.slug}' if obj else ''
    elif kind=='PRODUCT':
        from apps.catalog.schema import CatalogQuery
        obj=CatalogQuery.resolve_product(None,None,value)
        label=obj['name'] if obj else None;target=f'/product/{quote(value,safe="")}'
        if obj: observe_product(value,obj,baseline=True)
    elif kind=='AUCTION':
        from apps.auctions.models import MarketplaceAuction
        obj=MarketplaceAuction.objects.filter(pk=value,product__store__is_active=True,product__store__is_suspended=False,owner__is_active=True).first()
        label=obj.title if obj else None;target=f'/auction/{value}'
    else:
        from apps.auctions.models import AuctionPreview
        from apps.auctions.previews import public
        from types import SimpleNamespace
        obj=AuctionPreview.objects.select_related('plan').filter(pk=value,status='PUBLISHED').first()
        visible=public(SimpleNamespace(context=request),obj,False) if obj else None
        label=obj.title if visible else None;target=f'/auction-preview/{value}'
    if not label: raise DomainError(ErrorCode.NOT_FOUND)
    Subscription.objects.create(user=user,kind=kind,object_id=value,label=label,target=target)


def subscriptions(request, kind=None, before_id=None, first=20):
    user=actor(request)
    if kind and kind not in ('STORE','PRODUCT','AUCTION','PREVIEW'): raise DomainError(ErrorCode.VALIDATION_INVALID,'kind')
    if type(first) is not int or not 1<=first<=50: raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    rows=Subscription.objects.filter(user=user)
    if kind: rows=rows.filter(kind=kind)
    if before_id is not None: rows=rows.filter(id__lt=before_id)
    data=list(rows.order_by('-id')[:first+1])
    return dict(items=data[:first],has_next_page=len(data)>first,end_id=data[first-1].pk if len(data)>first else None)


@transaction.atomic
def publish_news(request, title, body, client_reference):
    user=actor(request)
    user=User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if not user.is_active or user.role not in ('SELLER','ADMIN'): raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    from apps.stores.models import Store
    store=Store.objects.filter(owner=user,is_active=True,is_suspended=False).first()
    if not store: raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    old=StoreNews.objects.filter(author=user,client_reference=client_reference).first()
    title=title.strip();body=body.strip()
    if old:
        if old.title!=title or old.body!=body: raise DomainError(ErrorCode.CONFLICT)
        old.notification_created=False
        return old
    if not 1<=len(title)<=200 or not 1<=len(body)<=5000: raise DomainError(ErrorCode.VALIDATION_INVALID)
    if StoreNews.objects.filter(author=user,created_at__gte=timezone.now()-timedelta(days=1)).count()>=20: raise DomainError(ErrorCode.RATE_LIMITED)
    row=StoreNews.objects.create(store=store,author=user,title=title,body=body,client_reference=client_reference)
    emit(f'store-news:{row.pk}','SELLER_NEWS','STORE_NEWS_PUBLISHED','News from a followed shop',
        f'{store.name} published a shop update.',f'/shop/{store.slug}',
        {'subscriptions':[{'kind':'STORE','id':str(store.pk)}],'exclude':[user.pk]})
    row.notification_created=True
    return row


def withdraw_news(request,id):
    user=actor(request)
    row=StoreNews.objects.filter(pk=id,author=user,store__owner=user).first()
    if not row: raise DomainError(ErrorCode.NOT_FOUND)
    row.published=False;row.save(update_fields=['published'])


def news(request,store_id,before_id=None,first=10):
    gate()
    if type(first) is not int or not 1<=first<=50: raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    from apps.stores.models import Store
    store=Store.objects.filter(pk=store_id,is_active=True,is_suspended=False,owner__is_active=True).first()
    if not store: raise DomainError(ErrorCode.NOT_FOUND)
    rows=StoreNews.objects.filter(store=store,published=True)
    if before_id: rows=rows.filter(id__lt=before_id)
    data=list(rows.order_by('-id')[:first+1])
    return dict(items=data[:first],has_next_page=len(data)>first,end_id=data[first-1].pk if len(data)>first else None)


def observe_product(product_id, product, baseline=False):
    """Only public display/availability fields; never retain contact or checkout data."""
    value=None if product is None else {k:product.get(k) for k in ('name','description','category','thumbnail_url','media','price_from','price_to','variants')}
    if value is not None:
        from urllib.parse import urlsplit,urlunsplit
        def stable_url(url):
            parts=urlsplit(url or '')
            return urlunsplit((parts.scheme,parts.netloc,parts.path,'',''))
        value['thumbnail_url']=stable_url(value.get('thumbnail_url'))
        value['media']=[{**m,'url':stable_url(m.get('url'))} for m in (value.get('media') or [])]
    digest=hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()
    with transaction.atomic():
        row,created=ProductObservation.objects.select_for_update().get_or_create(product_id=product_id,defaults={'digest':digest,'available':product is not None})
        if not created and row.digest!=digest and not baseline:
            kind='PRODUCT_UNAVAILABLE' if product is None else 'PRODUCT_UPDATED'
            emit('product:'+hashlib.sha256(json.dumps([product_id,row.digest,digest,str(row.observed_at)]).encode()).hexdigest(),'PRODUCTS',kind,
                'A saved product has changed','Price, availability or product information has changed. Open the product to review the latest details.',
                f'/product/{quote(product_id,safe="")}',{'subscriptions':[{'kind':'PRODUCT','id':product_id}]})
        # A new follower must never reset an existing shared observation baseline.
        if not baseline or created:
            row.digest=digest;row.available=product is not None;row.save()


def prune():
    cutoff=timezone.now()-timedelta(days=90)
    deleted=Event.objects.filter(created_at__lt=cutoff,delivered_at__isnull=False).delete()[0]
    from apps.catalog.models import Favorite
    ProductObservation.objects.exclude(product_id__in=Favorite.objects.values('product_id')).exclude(
        product_id__in=Subscription.objects.filter(kind='PRODUCT').values('object_id')).delete()
    return deleted
