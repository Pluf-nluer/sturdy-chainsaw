# SPDX-License-Identifier: AGPL-3.0-only
"""Provenance-bound configuration publications with fresh visibility and private, non-notifying follows."""
import hashlib
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Q, F
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User, RateBucket
from apps.accounts.administration import identifier
from apps.catalog.models import ManagedProduct
from apps.catalog.schema import CatalogQuery
from apps.core.errors import DomainError, ErrorCode
from . import plans as p
from apps.core import provenance as pr
from .models import AuctionPlan as Plan, AuctionPreview as Preview, AuctionPreviewEvent as Event, AuctionPreviewFollow as Follow


def config():return settings.POLICY['auction_previews']


def actor(request,permission=None,gated=True):
    user=p.actor(request,gated=False)
    if permission and (user.role!='ADMIN' or not user.has_perm('auctions.'+permission)):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if gated and not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def gate():
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)


def acknowledgment(demo_accepted,public_accepted=True):
    if demo_accepted is not True or public_accepted is not True:
        raise DomainError(ErrorCode.AUCTION_PREVIEW_ACK_REQUIRED)


def base():
    return Preview.objects.select_related('plan').filter(status='PUBLISHED',plan__status='APPROVED',plan__revision=F('plan_revision'),
        plan__owner_id=F('owner_id'),ends_at__gt=timezone.now())


def public(info,row,detail=True):
    """Only this projection is public; source-plan IDs, actors and moderation reasons stay private."""
    if not config()['enabled'] or row.status!='PUBLISHED' or row.ends_at<=timezone.now() or row.plan.status!='APPROVED' or row.plan.revision!=row.plan_revision or row.plan.owner_id!=row.owner_id:
        return None
    product=ManagedProduct.objects.select_related('store').filter(pk=row.plan.product_id,store__owner_id=row.owner_id,
        store__owner__is_active=True,store__owner__role='SELLER',store__is_active=True,store__is_suspended=False,
        sync_status='READY',desired_published=True).first()
    if product is None or p.snapshot(product)!=row.product_snapshot:return None
    native=CatalogQuery.resolve_product(None,info,id=product.saleor_id)
    if native is None:return None
    if native.get('id')!=product.saleor_id or not isinstance(native.get('variants'),list) or any(not isinstance(v,dict) or not isinstance(v.get('id'),str) for v in native['variants']):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    if not any(v['id']==product.variant_id for v in native['variants']):return None
    result=dict(id=row.pk,title=row.title,currency=row.currency,starts_at=row.starts_at,ends_at=row.ends_at,
        store=dict(id=product.store_id,name=product.store.name,slug=product.store.slug),
        product=dict(id=native['id'],name=native['name'],slug=native['slug'],thumbnail_url=native.get('thumbnail_url')),
        source='AUCTION_PREVIEW_DEMO' if row.plan.mode=='DEMO' else 'AUCTION_CONFIGURATION_PUBLICATION',is_demo=row.plan.mode=='DEMO',bidding_enabled=False,inventory_reserved=False,
        guarantee_verified=False,approval_scope='CONFIGURATION_ONLY',created_at=row.created_at)
    if detail:result['configuration']=p.configuration(row.configuration)
    return result


def private(row,staff=False):
    result=dict(id=row.pk,plan_id=row.plan_id,plan_revision=row.plan_revision,status=row.status,revision=row.revision,
        configuration=p.configuration(row.configuration),product_snapshot=row.product_snapshot,is_demo=row.plan.mode=='DEMO',bidding_enabled=False,
        events=[dict(status=e.status,reason=e.reason,revision=e.revision,actor_id=e.actor_id if staff else None,created_at=e.created_at)
                for e in row.events.filter(revision__lte=row.revision).order_by('revision')],created_at=row.created_at)
    if staff:result['owner_id']=row.owner_id
    return result


def event(row,user,nonce,digest,reason=''):
    Event.objects.create(preview=row,actor=user,client_reference=nonce,digest=digest,status=row.status,reason=reason,revision=row.revision)


def replay(user,nonce,digest,reference=None):
    old=Event.objects.select_related('preview__plan').filter(actor=user,client_reference=nonce).first()
    if old:
        if p.expired(old.preview.plan):raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
        if old.digest!=digest or (reference is not None and old.preview_id!=reference):raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return old.preview


@transaction.atomic
def publish(info,plan_id,expected_plan_revision,client_reference,demo_accepted,public_accepted,mode='DEMO'):
    user=actor(info.context);pr.gate(mode)
    if mode=='MANUAL':pr.ack(demo_accepted)
    acknowledgment(demo_accepted,public_accepted)
    plan_id=identifier(plan_id,'planId');nonce=p.reference(client_reference)
    if type(expected_plan_revision) is not int or expected_plan_revision<1:p.invalid('expectedPlanRevision')
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    digest=p.fingerprint(pr.bind([user.pk,'PUBLISH_PREVIEW',plan_id,expected_plan_revision],mode))
    old=replay(user,nonce,digest)
    if old:return private(old),False
    plan=Plan.objects.select_for_update().filter(pk=plan_id,owner=user).first()
    if plan is None:raise DomainError(ErrorCode.NOT_FOUND,'planId')
    pr.require(plan,mode)
    if p.expired(plan):raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
    if plan.revision!=expected_plan_revision:raise DomainError(ErrorCode.CONFLICT,'expectedPlanRevision')
    if plan.status!='APPROVED' or Preview.objects.filter(plan=plan).exists():raise DomainError(ErrorCode.AUCTION_PREVIEW_STATE)
    p.schedule(plan.configuration);p.proof(info,plan,user)
    row=Preview.objects.create(plan=plan,owner=user,plan_revision=plan.revision,configuration=plan.configuration,
        product_snapshot=plan.product_snapshot,title=plan.configuration['title'],currency=plan.configuration['currency'],
        starts_at=parse_datetime(plan.configuration['starts_at']),ends_at=parse_datetime(plan.configuration['ends_at']))
    event(row,user,nonce,digest)
    return private(row),True


@transaction.atomic
def remove(request,id,client_reference,expected_revision,demo_accepted,staff=False,reason='',mode='DEMO'):
    user=actor(request,'moderate_auction_previews' if staff else None,gated=staff);pr.validate(mode)
    (acknowledgment if mode=='DEMO' else pr.ack)(demo_accepted)
    if staff and mode=='MANUAL':
        pr.gate(mode)
        if not user.has_perm('auctions.moderate_manual_auction_previews'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    reference=p.reference(id,'id');nonce=p.reference(client_reference)
    if type(expected_revision) is not int or expected_revision<1:p.invalid('expectedRevision')
    if (staff and reason not in ('SPAM','MISLEADING','PROHIBITED','OTHER')) or (not staff and reason):p.invalid('reason')
    rows=Preview.objects if staff else Preview.objects.filter(owner=user)
    candidate=rows.filter(pk=reference).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    list(User.objects.select_for_update().filter(pk__in=[user.pk,candidate.owner_id]).order_by('pk'))
    user=actor(request,'moderate_auction_previews' if staff else None,gated=staff)
    if staff and mode=='MANUAL' and not user.has_perm('auctions.moderate_manual_auction_previews'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    plan=Plan.objects.select_for_update().filter(pk=candidate.plan_id).first()
    row=Preview.objects.select_for_update().select_related('plan').filter(pk=reference).first()
    if plan is None or row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    pr.require(plan,mode)
    if staff and row.owner_id==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if p.expired(plan):raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
    digest=p.fingerprint(pr.bind([user.pk,'HIDE' if staff else 'WITHDRAW',str(reference),expected_revision,reason],mode))
    old=replay(user,nonce,digest,reference)
    if old:return private(old,staff),False
    if row.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    if row.status!='PUBLISHED':raise DomainError(ErrorCode.AUCTION_PREVIEW_STATE)
    row.status='HIDDEN' if staff else 'WITHDRAWN';row.revision+=1;row.save(update_fields=['status','revision'])
    event(row,user,nonce,digest,reason)
    return private(row,staff),True


def listing(info,before_id=None,search=None,currency=None,mode='DEMO'):
    pr.validate(mode);gate();rows=base().filter(plan__mode=mode)
    if before_id is not None:rows=rows.filter(reference__lt=p.reference(before_id,'beforeId'))
    if search is not None:
        if not isinstance(search,str) or len(search)>100:p.invalid('search')
        rows=rows.filter(title__icontains=search.strip())
    if currency is not None:
        if currency not in p.CURRENCY_SCALES:p.invalid('currency')
        rows=rows.filter(currency=currency)
    limit=config()['scan_limit'];size=config()['page_size']
    candidates=list(rows.order_by('-reference')[:limit+1]);values=[]
    for row in candidates[:limit]:
        value=public(info,row,False)
        if value is not None:values.append(value)
        if len(values)>size:break
    if len(values)<=size and len(candidates)>limit:raise DomainError(ErrorCode.AUCTION_PREVIEW_SCAN_LIMIT)
    more=len(values)>size;values=values[:size]
    return dict(items=values,has_next_page=more,end_id=values[-1]['id'] if values else None)


def detail(info,id,mode='DEMO'):
    pr.validate(mode);gate();row=base().filter(plan__mode=mode,pk=p.reference(id,'id')).first()
    value=public(info,row) if row else None
    if value is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return value


def private_detail(request,id,staff=False):
    user=actor(request,'view_auction_previews' if staff else None,gated=False)
    rows=Preview.objects.select_related('plan') if staff else Preview.objects.select_related('plan').filter(owner=user)
    row=rows.filter(pk=p.reference(id,'id')).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if p.expired(row.plan):raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
    return private(row,staff)


def follow_project(info,row):
    available=public(info,row.preview,False) if config()['enabled'] else None
    return dict(id=row.pk,preview_id=row.preview_id,active=row.active,created_at=row.created_at,
        withdrawn_at=row.withdrawn_at,expires_at=row.expires_at,available=available is not None,preview=available)


def follow_budget(user):
    now=timezone.now();key=hashlib.sha256(f'auction-preview-follows:{user.pk}'.encode()).hexdigest()
    bucket,_=RateBucket.objects.get_or_create(key=key,defaults={'resets_at':now+timedelta(seconds=config()['window_seconds'])})
    if bucket.resets_at<=now:bucket.count=0;bucket.resets_at=now+timedelta(seconds=config()['window_seconds'])
    if bucket.count>=config()['follows_per_window']:raise DomainError(ErrorCode.RATE_LIMITED)
    bucket.count+=1;bucket.save(update_fields=['count','resets_at'])


@transaction.atomic
def follow(info,id,client_reference,demo_accepted,mode='DEMO'):
    user=actor(info.context);pr.gate(mode)
    (acknowledgment if mode=='DEMO' else pr.ack)(demo_accepted)
    reference=p.reference(id,'id');nonce=p.reference(client_reference)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    old=Follow.objects.select_related('preview__plan').filter(owner=user,client_reference=nonce).first()
    if old:
        if old.expires_at and old.expires_at<=timezone.now():raise DomainError(ErrorCode.AUCTION_FOLLOW_EXPIRED)
        if old.preview_id!=reference:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        pr.require(old.preview.plan,mode)
        return follow_project(info,old),False
    candidate=Preview.objects.filter(pk=reference).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    # Serialize with plan cancellation/cleanup and preview withdrawal on plan -> preview order.
    plan=Plan.objects.select_for_update().filter(pk=candidate.plan_id).first()
    row=Preview.objects.select_for_update().select_related('plan').filter(pk=reference).first()
    if plan is None or row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    pr.require(plan,mode)
    public_value=public(info,row,False)
    if public_value is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if Follow.objects.filter(owner=user,preview=row,active=True).exists():raise DomainError(ErrorCode.CONFLICT,'id')
    if Follow.objects.filter(owner=user,active=True).count()>=config()['max_follows'] or Follow.objects.filter(owner=user).count()>=config()['max_retained_follows']:
        raise DomainError(ErrorCode.AUCTION_FOLLOW_LIMIT)
    follow_budget(user)
    value=Follow.objects.create(owner=user,preview=row,client_reference=nonce)
    # Reuse the already authorized public read for the returned follow projection.
    return dict(id=value.pk,preview_id=row.pk,active=True,created_at=value.created_at,withdrawn_at=None,expires_at=None,
        available=True,preview=public_value),True


@transaction.atomic
def unfollow(request,id,mode='DEMO'):
    user=actor(request,gated=False);list(User.objects.select_for_update().filter(pk=user.pk));user=actor(request,gated=False)
    row=Follow.objects.select_for_update().filter(pk=identifier(id),owner=user).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    pr.require(row.preview.plan,mode)
    if row.expires_at and row.expires_at<=timezone.now():raise DomainError(ErrorCode.AUCTION_FOLLOW_EXPIRED)
    changed=row.active
    if changed:
        row.active=False;row.withdrawn_at=timezone.now();row.expires_at=row.withdrawn_at+timedelta(days=config()['unfollowed_retention_days'])
        row.save(update_fields=['active','withdrawn_at','expires_at'])
    # Unfollow never needs a remote product read; hidden content stays omitted.
    return dict(id=row.pk,preview_id=row.preview_id,active=False,created_at=row.created_at,withdrawn_at=row.withdrawn_at,
        expires_at=row.expires_at,available=None,preview=None),changed


def follows(info,before_id=None,include_unfollowed=False,mode='DEMO'):
    user=actor(info.context,gated=False)
    if type(include_unfollowed) is not bool:p.invalid('includeUnfollowed')
    rows=Follow.objects.filter(owner=user,preview__plan__mode=mode).select_related('preview__plan')
    rows=rows.filter(Q(active=True)|Q(expires_at__gt=timezone.now())) if include_unfollowed else rows.filter(active=True)
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    size=config()['page_size'];batch=list(rows.order_by('-pk')[:size+1])
    return dict(items=[follow_project(info,r) for r in batch[:size]],has_next_page=len(batch)>size,end_id=batch[min(size,len(batch))-1].pk if batch else None)


def prune_follows():
    ids=list(Follow.objects.filter(active=False,expires_at__lte=timezone.now()).order_by('expires_at').values_list('pk','owner_id')[:config()['cleanup_batch_size']]);count=0
    for id,owner_id in ids:
        with transaction.atomic():
            list(User.objects.select_for_update().filter(pk=owner_id))
            row=Follow.objects.select_for_update().filter(pk=id,active=False,expires_at__lte=timezone.now()).first()
            if row:row.delete();count+=1
    return count
