# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-bound actual and demo configuration plans with human review; no bidding or inventory writes."""
import json
import uuid
from datetime import datetime, timedelta, timezone as utc
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.dateparse import parse_datetime
from apps.accounts.services import require_user
from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.catalog.models import ManagedProduct
from apps.catalog.schema import CatalogQuery
from apps.core.errors import DomainError, ErrorCode
from apps.grading.contract import CURRENCY_SCALES
from apps.grading.submissions import text
from .models import AuctionPlan as Plan, AuctionPlanEvent as Event
from apps.core import provenance as pr

OPEN = ('DRAFT','NEEDS_INFO','SUBMITTED','APPROVED')
TERMINAL = ('CANCELLED','REJECTED')
TEXTS = ('title','participation_terms','fee_notice','cancellation_rules','withdrawal_rules','compensation_rules','sco_rules')
MONEY = ('starting_price','bid_increment','buyer_fee','deposit_minimum')
KEYS = set(TEXTS) | set(MONEY) | {'currency','deposit_percent','settlement_mode','max_bids','payment_hours','starts_at','ends_at'}


def config():
    return settings.POLICY['auction_plans']


def actor(request, permission=None, gated=True):
    user = User.objects.get(pk=require_user(request).pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if permission and (user.role != 'ADMIN' or not user.has_perm('auctions.'+permission)):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if gated and not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def ack(value):
    if value is not True:
        raise DomainError(ErrorCode.AUCTION_PLAN_ACK_REQUIRED,'demoAccepted')


def reference(value,field='clientReference'):
    try:
        return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def invalid(field):
    raise DomainError(ErrorCode.VALIDATION_INVALID,field)


def amount(value,field,scale,ceiling=Decimal('1000000000000')):
    try:
        if not isinstance(value,str) or len(value)>32:
            raise ValueError
        number = Decimal(value)
        if not number.is_finite() or not 0<=number<=ceiling:
            raise ValueError
        unit = Decimal(1).scaleb(-scale)
        rounded = number.quantize(unit)
        if rounded != number:
            raise ValueError
        return format(rounded,'f')
    except (ValueError,InvalidOperation):
        invalid(field)


def normalize(values):
    if not isinstance(values,dict) or set(values)!=KEYS:
        invalid('input')
    currency = values['currency']
    if not isinstance(currency,str) or currency not in CURRENCY_SCALES:
        invalid('currency')
    data = {k:text(values[k],k,250 if k=='title' else config()['text_max_length']) for k in TEXTS}
    data.update({k:amount(values[k],k,CURRENCY_SCALES[currency]) for k in MONEY})
    if Decimal(data['starting_price'])<=0 or Decimal(data['bid_increment'])<=0:
        invalid('startingPrice' if Decimal(data['starting_price'])<=0 else 'bidIncrement')
    percent = amount(values['deposit_percent'],'depositPercent',2,Decimal('100'))
    mode = values['settlement_mode']
    if mode not in ('POSTPAID_DEPOSIT','FULL_COVERAGE'):
        invalid('settlementMode')
    if (mode=='FULL_COVERAGE' and (Decimal(percent) or Decimal(data['deposit_minimum']))) or (mode=='POSTPAID_DEPOSIT' and not (Decimal(percent) or Decimal(data['deposit_minimum']))):
        invalid('depositPercent')
    for key,maximum,minimum in (('max_bids',1000000,0),('payment_hours',168,1)):
        if type(values[key]) is not int or not minimum<=values[key]<=maximum:
            invalid(key)
        data[key]=values[key]
    start,end=values['starts_at'],values['ends_at']
    if any(not isinstance(t,datetime) or timezone.is_naive(t) for t in (start,end)) or not timedelta(0)<end-start<=timedelta(hours=config()['max_duration_hours']):
        invalid('endsAt')
    data.update(currency=currency,deposit_percent=percent,settlement_mode=mode,
        starts_at=start.astimezone(utc.utc).isoformat(),ends_at=end.astimezone(utc.utc).isoformat())
    return data


def schedule(data):
    if not timezone.now()<parse_datetime(data['starts_at'])<=timezone.now()+timedelta(days=config()['max_schedule_days']):
        invalid('startsAt')


def expired(row):
    return row.expires_at is not None and row.expires_at<=timezone.now()


def fingerprint(value):
    return salted_hmac('cxtra.auction-plan.v1',json.dumps(value,sort_keys=True,separators=(',',':')),algorithm='sha256').hexdigest()


def configuration(data):
    return {**data,'starts_at':parse_datetime(data['starts_at']),'ends_at':parse_datetime(data['ends_at'])}


def project(row,staff=False,detail=True):
    result=dict(id=row.pk,status=row.status,revision=row.revision,title=row.configuration['title'],currency=row.configuration['currency'],
        starts_at=parse_datetime(row.configuration['starts_at']),ends_at=parse_datetime(row.configuration['ends_at']),
        product_id=str(row.product_id),product_name=row.product_snapshot['name'],source='AUCTION_CONFIGURATION_DEMO' if row.mode=='DEMO' else 'AUCTION_CONFIGURATION',
        is_demo=row.mode=='DEMO',bidding_enabled=False,publicly_listed=False,inventory_reserved=False,approval_scope='CONFIGURATION_ONLY',
        created_at=row.created_at,closed_at=row.closed_at,expires_at=row.expires_at)
    if staff:
        result['owner_id']=row.owner_id
    if detail:
        preview=getattr(row,'preview',None)
        result['preview_reference']=preview.pk if preview else None
        result.update(configuration=configuration(row.configuration),product_snapshot=row.product_snapshot,
            events=[dict(action=e.action,status=e.status,revision=e.revision,message=e.message,
                configuration=configuration(e.configuration),product_snapshot=e.product_snapshot,
                actor_id=e.actor_id if staff else None,created_at=e.created_at) for e in row.events.filter(revision__lte=row.revision).order_by('revision')])
    return result


def replay(user,nonce,digest,plan_id=None):
    event=Event.objects.select_related('plan').filter(actor=user,client_reference=nonce).first()
    if event:
        if expired(event.plan):
            raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
        if event.digest!=digest or (plan_id is not None and event.plan_id!=plan_id):
            raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return event.plan


def product_for(user,product_id):
    if user.role!='SELLER':
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    product=ManagedProduct.objects.select_for_update(of=('self',)).select_related('store').filter(pk=product_id,store__owner=user,
        store__is_active=True,store__is_suspended=False,sync_status='READY',desired_published=True).first()
    if product is None:
        raise DomainError(ErrorCode.NOT_FOUND,'productId')
    if not product.saleor_id or not product.variant_id:
        raise DomainError(ErrorCode.AUCTION_PLAN_PRODUCT)
    return product


def snapshot(product):
    return dict(product_id=str(product.pk),store_id=product.store_id,revision=product.revision,
        saleor_id=product.saleor_id,variant_id=product.variant_id,name=product.name)


def proof(info,row,owner):
    product=product_for(owner,row.product_id)
    if snapshot(product)!=row.product_snapshot:
        raise DomainError(ErrorCode.CONFLICT,'productRevision')
    result=CatalogQuery.resolve_product(None,info,id=product.saleor_id)
    if result is None:
        raise DomainError(ErrorCode.AUCTION_PLAN_PRODUCT)
    if result.get('id')!=product.saleor_id or not isinstance(result.get('variants'),list) or any(not isinstance(v,dict) or not isinstance(v.get('id'),str) for v in result['variants']):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    if not any(v['id']==product.variant_id for v in result['variants']):
        raise DomainError(ErrorCode.AUCTION_PLAN_PRODUCT)


def append(row,user,nonce,digest,action,message=''):
    Event.objects.create(plan=row,actor=user,client_reference=nonce,digest=digest,action=action,status=row.status,
        revision=row.revision,configuration=row.configuration,product_snapshot=row.product_snapshot,message=message)


@transaction.atomic
def create(info,product_id,client_reference,input,demo_accepted,mode='DEMO'):
    user=actor(info.context);pr.gate(mode)
    (ack if mode=='DEMO' else pr.ack)(demo_accepted)
    product_id=reference(product_id,'productId');nonce=reference(client_reference);data=normalize(input)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    digest=fingerprint(pr.bind([user.pk,'CREATE',str(product_id),data],mode))
    old=replay(user,nonce,digest)
    if old:
        return project(old),False
    product=product_for(user,product_id);schedule(data)
    if Plan.objects.filter(product=product,status__in=OPEN).exists():
        raise DomainError(ErrorCode.AUCTION_PLAN_STATE)
    if Plan.objects.filter(owner=user,status__in=OPEN).count()>=config()['max_open'] or Plan.objects.filter(owner=user).count()>=config()['max_retained']:
        raise DomainError(ErrorCode.AUCTION_PLAN_LIMIT)
    row=Plan.objects.create(owner=user,product=product,configuration=data,product_snapshot=snapshot(product),mode=mode)
    append(row,user,nonce,digest,'CREATED')
    return project(row),True


@transaction.atomic
def change(info,id,client_reference,expected_revision,action,demo_accepted,input=None,message='',mode='DEMO'):
    staff=action in ('APPROVED','NEEDS_INFO','REJECTED','ADMIN_CANCEL')
    user=actor(info.context,'review_auction_plans' if staff else None,gated=action!='CANCEL')
    pr.validate(mode)
    if action!='CANCEL':pr.gate(mode)
    (ack if mode=='DEMO' else pr.ack)(demo_accepted);id=identifier(id);nonce=reference(client_reference)
    if staff and mode=='MANUAL' and not user.has_perm('auctions.review_manual_auction_plans'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if action not in ('EDIT','SUBMIT','CANCEL','APPROVED','NEEDS_INFO','REJECTED','ADMIN_CANCEL'):
        invalid('action')
    if type(expected_revision) is not int or expected_revision<1:
        invalid('expectedRevision')
    data=normalize(input) if action=='EDIT' else None
    message=text(message,'message',config()['text_max_length'],empty=not staff)
    rows=Plan.objects if staff else Plan.objects.filter(owner=user)
    candidate=rows.filter(pk=id).first()
    if candidate is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    list(User.objects.select_for_update().filter(pk__in=[user.pk,candidate.owner_id]).order_by('pk'))
    user=actor(info.context,'review_auction_plans' if staff else None,gated=action!='CANCEL')
    if staff and mode=='MANUAL' and not user.has_perm('auctions.review_manual_auction_plans'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    row=Plan.objects.select_for_update().get(pk=id)
    pr.require(row,mode)
    if staff and row.owner_id==user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if expired(row):
        raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
    digest=fingerprint(pr.bind([user.pk,action,id,expected_revision,data,message],mode))
    old=replay(user,nonce,digest,id)
    if old:
        return project(old,staff),False
    if row.revision!=expected_revision:
        raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    allowed = ('DRAFT','NEEDS_INFO') if action in ('EDIT','SUBMIT') else OPEN if action=='CANCEL' else ('SUBMITTED','APPROVED') if action=='ADMIN_CANCEL' else ('SUBMITTED',)
    if row.status not in allowed:
        raise DomainError(ErrorCode.AUCTION_PLAN_STATE)
    if row.events.count()>=config()['max_events'] and action not in ('CANCEL','ADMIN_CANCEL','REJECTED','APPROVED'):
        raise DomainError(ErrorCode.AUCTION_PLAN_LIMIT)
    owner=User.objects.get(pk=row.owner_id)
    if action=='EDIT':
        product=product_for(user,row.product_id);schedule(data)
        row.configuration=data;row.product_snapshot=snapshot(product);row.status='DRAFT'
    elif action in ('SUBMIT','APPROVED'):
        if not owner.is_active:
            raise DomainError(ErrorCode.AUCTION_PLAN_PRODUCT)
        schedule(row.configuration);proof(info,row,owner)
        row.status='SUBMITTED' if action=='SUBMIT' else 'APPROVED'
    else:
        row.status='CANCELLED' if action in ('CANCEL','ADMIN_CANCEL') else action
    row.revision+=1
    if row.status in TERMINAL:
        row.closed_at=timezone.now();row.expires_at=row.closed_at+timedelta(days=config()['closed_retention_days'])
    row.save(update_fields=['configuration','product_snapshot','status','revision','closed_at','expires_at'])
    append(row,user,nonce,digest,action,message)
    return project(row,staff),True


def listing(request,staff=False,before_id=None,status=None):
    user=actor(request,'view_auction_plans' if staff else None)
    rows=Plan.objects.filter(Q(expires_at__isnull=True)|Q(expires_at__gt=timezone.now()))
    if not staff:
        rows=rows.filter(owner=user)
    if before_id is not None:
        rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    if status is not None:
        if status not in (*OPEN,*TERMINAL):
            invalid('status')
        rows=rows.filter(status=status)
    size=config()['page_size'];batch=list(rows.order_by('-pk')[:size+1])
    return dict(items=[project(r,staff,False) for r in batch[:size]],has_next_page=len(batch)>size,end_id=batch[min(size,len(batch))-1].pk if batch else None)


def detail(request,id,staff=False):
    user=actor(request,'view_auction_plans' if staff else None)
    rows=Plan.objects if staff else Plan.objects.filter(owner=user)
    row=rows.filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    if expired(row):
        raise DomainError(ErrorCode.AUCTION_PLAN_EXPIRED)
    return project(row,staff)


def prune():
    candidates=list(Plan.objects.filter(expires_at__lte=timezone.now()).order_by('expires_at').values_list('pk','owner_id')[:config()['cleanup_batch_size']])
    count=0
    for id,owner_id in candidates:
        with transaction.atomic():
            list(User.objects.select_for_update().filter(pk=owner_id))
            row=Plan.objects.select_for_update().filter(pk=id,expires_at__lte=timezone.now()).first()
            if row:
                row.delete();count+=1
    return count
