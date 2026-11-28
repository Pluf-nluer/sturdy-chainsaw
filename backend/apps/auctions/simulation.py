# SPDX-License-Identifier: AGPL-3.0-only
"""Local-only bidding simulation with explicit admin-demo guarantees, never verified PSP funds."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from . import plans as p, previews as v
from .models import AuctionPlan, AuctionPreview, DemoAuctionSession as Session, DemoAuctionParticipant as Participant, DemoAuctionBid as Bid, DemoAuctionEvent as Event, DemoGuaranteeEvent as GuaranteeEvent


def config():return settings.POLICY['auction_simulation']


def actor(request,permission=None):
    user=p.actor(request,gated=False)
    if not config()['enabled'] or settings.FUZZY_PANCAKE_ENVIRONMENT!='local' or not settings.DEBUG:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if permission and (user.role!='ADMIN' or not user.has_perm('auctions.'+permission)):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def alive(row):
    if row.expires_at<=timezone.now():raise DomainError(ErrorCode.AUCTION_SIMULATION_EXPIRED)


def revision(row,value):
    if type(value) is not int or value<1:p.invalid('expectedRevision')
    if row.revision!=value:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')


def source(info,reference):
    candidate=AuctionPreview.objects.filter(pk=reference).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'previewId')
    plan=AuctionPlan.objects.select_for_update().filter(pk=candidate.plan_id).first()
    preview=AuctionPreview.objects.select_for_update().select_related('plan').filter(pk=reference).first()
    if plan is None or preview is None or v.public(info,preview,False) is None:raise DomainError(ErrorCode.NOT_FOUND,'previewId')
    from apps.core.provenance import require
    require(plan,'DEMO')
    return preview


def fmt(row,value):
    if value is None:return None
    return format(Decimal(value).quantize(Decimal(1).scaleb(-p.CURRENCY_SCALES[row.configuration['currency']])),'f')


def bid_amount(row,value):return Decimal(p.amount(value,'amount',p.CURRENCY_SCALES[row.configuration['currency']]))


def minimum(row):
    return Decimal(row.configuration['starting_price']) if row.highest_amount is None else row.highest_amount+Decimal(row.configuration['bid_increment'])


def required(row,value):
    if row.configuration['settlement_mode']=='FULL_COVERAGE':return value+Decimal(row.configuration['buyer_fee'])
    unit=Decimal(1).scaleb(-p.CURRENCY_SCALES[row.configuration['currency']])
    percent=(Decimal(row.configuration['starting_price'])*Decimal(row.configuration['deposit_percent'])/100).quantize(unit,rounding=ROUND_CEILING)
    return max(Decimal(row.configuration['deposit_minimum']),percent)


def project(row):
    return dict(id=row.pk,preview_id=row.preview_reference,status=row.status,revision=row.revision,currency=row.configuration['currency'],
        configuration=p.configuration(row.configuration),limits=row.limits,terms_digest=row.terms_digest,starts_at=row.starts_at,ends_at=row.ends_at,
        expires_at=row.expires_at,bid_count=row.bid_count,active_bid_count=row.active_bid_count,demo_leader_alias=row.leader_alias,current_demo_amount=fmt(row,row.highest_amount),
        next_minimum=fmt(row,minimum(row)),source='LOCAL_AUCTION_SIMULATOR',is_demo=True,real_bidding_enabled=False,
        psp_verified=False,real_funds_held=False,inventory_reserved=False,real_winner_selected=False,order_created=False)


def member_project(row,session):
    state=row.guarantee_status
    if state=='CONFIRMED' and row.guarantee_expires_at<=timezone.now():state='EXPIRED'
    need=required(session,minimum(session))
    return dict(id=row.pk,session_id=session.pk,guarantee_revision=row.revision,guarantee_status=state,
        confirmed_demo_amount=fmt(session,row.guarantee_amount),guarantee_expires_at=row.guarantee_expires_at,
        required_for_next_bid=fmt(session,need),sufficient_for_next_bid=state=='CONFIRMED' and row.guarantee_amount>=need,
        local_window_open=session.status=='OPEN' and session.starts_at<=timezone.now()<session.ends_at,bid_count=row.bid_count,
        accepted_terms_digest=row.terms_digest,source='ADMIN_DEMO',psp_verified=False,real_funds_held=False,
        guarantee_events=[dict(status=e.status,amount=fmt(session,e.amount),revision=e.revision,created_at=e.created_at)
                          for e in row.guarantee_events.order_by('revision')])


def bid_project(row,session):
    return dict(id=row.pk,session_id=session.pk,session_revision=session.revision,sequence=row.sequence,amount=fmt(session,row.amount),created_at=row.created_at,
                participant_alias=row.participant_id,withdrawn=row.withdrawn_at is not None,withdrawn_at=row.withdrawn_at,source='LOCAL_AUCTION_SIMULATOR',is_demo=True)


def lookup(id,lock=False):
    rows=Session.objects.select_for_update() if lock else Session.objects
    row=rows.filter(pk=p.reference(id,'sessionId')).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'sessionId')
    alive(row);return row


def accessible(info,row,user):
    if row.owner_id==user.pk or Participant.objects.filter(session=row,user=user).exists() or (user.role=='ADMIN' and user.has_perm('auctions.view_auction_simulations')):return
    preview=AuctionPreview.objects.select_related('plan').filter(pk=row.preview_reference).first()
    if preview is None or v.public(info,preview,False) is None:raise DomainError(ErrorCode.NOT_FOUND,'sessionId')


def detail(info,id):
    user=actor(info.context);row=lookup(id);accessible(info,row,user);return project(row)


@transaction.atomic
def create(info,preview_id,client_reference,demo_accepted):
    user=actor(info.context);p.ack(demo_accepted);ref=p.reference(preview_id,'previewId');nonce=p.reference(client_reference)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    old=Session.objects.filter(owner=user,client_reference=nonce).first()
    if old:
        alive(old)
        if old.preview_reference!=ref:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(old),False
    if Event.objects.filter(actor=user,client_reference=nonce).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
    preview=source(info,ref)
    if preview.owner_id!=user.pk:raise DomainError(ErrorCode.NOT_FOUND,'previewId')
    if Session.objects.filter(preview_reference=ref).exists():raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
    if Session.objects.filter(owner=user).count()>=config()['max_sessions_per_owner']:raise DomainError(ErrorCode.AUCTION_SIMULATION_LIMIT)
    limits={k:config()[k] for k in ('max_participants','max_bids_per_session','max_bids_per_participant','max_guarantee_updates')}
    declared=preview.configuration['max_bids']
    limits['effective_bid_limit']=min(declared,limits['max_bids_per_participant']) if declared else limits['max_bids_per_participant']
    digest=p.fingerprint(['LOCAL_SIMULATION_RULES',str(ref),preview.plan_revision,preview.revision,preview.configuration,limits])
    row=Session.objects.create(preview_reference=ref,owner=user,client_reference=nonce,configuration=preview.configuration,
        product_snapshot=preview.product_snapshot,plan_revision=preview.plan_revision,preview_revision=preview.revision,limits=limits,
        terms_digest=digest,starts_at=preview.starts_at,ends_at=preview.ends_at,expires_at=preview.ends_at+timedelta(days=config()['retention_days']))
    Event.objects.create(session=row,actor=user,client_reference=nonce,status=row.status,revision=row.revision,digest=p.fingerprint(['CREATE',str(ref)]))
    return project(row),True


@transaction.atomic
def stage(info,id,client_reference,expected_revision,status,demo_accepted):
    user=actor(info.context,'manage_auction_simulations');p.ack(demo_accepted)
    if status not in ('OPEN','CLOSED','CANCELLED'):p.invalid('status')
    candidate=lookup(id);nonce=p.reference(client_reference)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context,'manage_auction_simulations')
    digest=p.fingerprint([str(candidate.pk),status,expected_revision])
    old=Event.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.session_id!=candidate.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(lookup(id)),False
    preview=source(info,candidate.preview_reference) if status=='OPEN' else None
    row=lookup(id,True)
    revision(row,expected_revision)
    if status=='OPEN':
        if row.status!='SCHEDULED' or not row.starts_at<=timezone.now()<row.ends_at:raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
        if preview.plan_revision!=row.plan_revision or preview.revision!=row.preview_revision:raise DomainError(ErrorCode.CONFLICT,'previewRevision')
    elif status=='CLOSED':
        if row.status not in ('SCHEDULED','OPEN') or timezone.now()<row.ends_at:raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
    elif row.status not in ('SCHEDULED','OPEN'):raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
    row.status=status;row.revision+=1;row.save(update_fields=['status','revision'])
    Event.objects.create(session=row,actor=user,client_reference=nonce,status=status,revision=row.revision,digest=digest)
    return project(row),True


@transaction.atomic
def register(info,id,client_reference,terms_digest,terms_accepted,demo_accepted):
    user=actor(info.context);p.ack(demo_accepted);candidate=lookup(id);nonce=p.reference(client_reference)
    if terms_accepted is not True or terms_digest!=candidate.terms_digest:raise DomainError(ErrorCode.AUCTION_SIMULATION_TERMS)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    old=Participant.objects.select_related('session').filter(user=user,client_reference=nonce).first()
    if old:
        alive(old.session)
        if old.session_id!=candidate.pk or old.terms_digest!=terms_digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return member_project(old,old.session),False
    preview=source(info,candidate.preview_reference);row=lookup(id,True)
    if row.owner_id==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if row.status not in ('SCHEDULED','OPEN') or timezone.now()>=row.ends_at:raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
    if preview.plan_revision!=row.plan_revision or preview.revision!=row.preview_revision:raise DomainError(ErrorCode.CONFLICT,'previewRevision')
    if Participant.objects.filter(session=row,user=user).exists():raise DomainError(ErrorCode.CONFLICT,'sessionId')
    if row.participants.count()>=row.limits['max_participants']:raise DomainError(ErrorCode.AUCTION_SIMULATION_LIMIT)
    member=Participant.objects.create(session=row,user=user,client_reference=nonce,terms_digest=terms_digest)
    return member_project(member,row),True


@transaction.atomic
def guarantee(info,participant_id,client_reference,expected_revision,status,amount,demo_accepted):
    user=actor(info.context,'record_demo_auction_guarantees');p.ack(demo_accepted)
    candidate=Participant.objects.select_related('session').filter(pk=p.reference(participant_id,'participantId')).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'participantId')
    list(User.objects.select_for_update().filter(pk__in=[user.pk,candidate.user_id]).order_by('pk'))
    user=actor(info.context,'record_demo_auction_guarantees');row=lookup(candidate.session_id,True)
    member=Participant.objects.select_for_update().get(pk=candidate.pk)
    if user.pk==member.user_id:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if status not in ('CONFIRMED','RELEASED'):p.invalid('status')
    value=Decimal(p.amount(amount,'amount',p.CURRENCY_SCALES[row.configuration['currency']],Decimal('2000000000000')))
    nonce=p.reference(client_reference);digest=p.fingerprint([str(member.pk),expected_revision,status,str(value)])
    old=GuaranteeEvent.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.participant_id!=member.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return member_project(member,row),False
    revision(member,expected_revision)
    if status=='CONFIRMED':
        if not User.objects.filter(pk=member.user_id,is_active=True).exists():raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        if row.status not in ('SCHEDULED','OPEN') or timezone.now()>=row.ends_at:raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
        if value<=0 or value<member.guarantee_amount:raise DomainError(ErrorCode.AUCTION_DEMO_GUARANTEE)
        if member.guarantee_events.count()>=row.limits['max_guarantee_updates']:raise DomainError(ErrorCode.AUCTION_SIMULATION_LIMIT)
        member.guarantee_expires_at=row.ends_at
    else:
        if row.status not in ('CLOSED','CANCELLED') or value!=0 or member.guarantee_status=='RELEASED':raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
        member.guarantee_expires_at=None
    member.guarantee_status=status;member.guarantee_amount=value;member.revision+=1
    member.save(update_fields=['guarantee_status','guarantee_amount','guarantee_expires_at','revision'])
    GuaranteeEvent.objects.create(participant=member,actor=user,client_reference=nonce,digest=digest,status=status,amount=value,revision=member.revision)
    return member_project(member,row),True


@transaction.atomic
def bid(info,id,client_reference,expected_revision,amount,demo_accepted):
    user=actor(info.context);p.ack(demo_accepted);candidate=lookup(id);nonce=p.reference(client_reference)
    value=bid_amount(candidate,amount)
    list(User.objects.select_for_update().filter(pk=user.pk));user=actor(info.context)
    old=Bid.objects.select_related('session').filter(user=user,client_reference=nonce).first()
    if old:
        alive(old.session)
        if old.session_id!=candidate.pk or old.amount!=value:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return bid_project(old,old.session),False
    preview=source(info,candidate.preview_reference);row=lookup(id,True)
    member=Participant.objects.select_for_update().filter(session=row,user=user).first()
    if member is None:raise DomainError(ErrorCode.NOT_FOUND,'participation')
    if row.owner_id==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    revision(row,expected_revision)
    if row.status!='OPEN' or not row.starts_at<=timezone.now()<row.ends_at:raise DomainError(ErrorCode.AUCTION_SIMULATION_STATE)
    if preview.plan_revision!=row.plan_revision or preview.revision!=row.preview_revision:raise DomainError(ErrorCode.CONFLICT,'previewRevision')
    if value<minimum(row) or (value-Decimal(row.configuration['starting_price']))%Decimal(row.configuration['bid_increment']):
        raise DomainError(ErrorCode.AUCTION_BID_INVALID)
    if row.bid_count>=row.limits['max_bids_per_session'] or member.bid_count>=row.limits['effective_bid_limit']:
        raise DomainError(ErrorCode.AUCTION_SIMULATION_LIMIT)
    if member.guarantee_status!='CONFIRMED' or member.guarantee_expires_at<=timezone.now() or member.guarantee_amount<required(row,value):
        raise DomainError(ErrorCode.AUCTION_DEMO_GUARANTEE)
    row.bid_count+=1;row.active_bid_count+=1;row.highest_amount=value;row.leader_alias=member.pk;row.revision+=1
    row.save(update_fields=['bid_count','active_bid_count','highest_amount','leader_alias','revision'])
    member.bid_count+=1;member.save(update_fields=['bid_count'])
    accepted=Bid.objects.create(session=row,participant=member,user=user,client_reference=nonce,amount=value,sequence=row.bid_count)
    return bid_project(accepted,row),True


def mine(info,id):
    user=actor(info.context);row=lookup(id)
    member=Participant.objects.filter(session=row,user=user).first()
    if member is None:return None
    return member_project(member,row)


def my_bids(info,id):
    user=actor(info.context);row=lookup(id)
    return [bid_project(b,row) for b in Bid.objects.filter(session=row,user=user).order_by('-sequence')]


def participants(info,id):
    actor(info.context,'view_auction_simulations');row=lookup(id)
    return [dict(**member_project(m,row),user_id=m.user_id) for m in row.participants.order_by('created_at')]


def prune():
    ids=list(Session.objects.filter(expires_at__lte=timezone.now()).order_by('expires_at').values_list('pk','owner_id')[:config()['cleanup_batch_size']]);count=0
    for id,owner_id in ids:
        with transaction.atomic():
            list(User.objects.select_for_update().filter(pk=owner_id))
            row=Session.objects.select_for_update().filter(pk=id,expires_at__lte=timezone.now()).first()
            if row:row.delete();count+=1
    return count


def for_preview(info,id):
    user=actor(info.context);reference=p.reference(id,'previewId')
    row=Session.objects.filter(preview_reference=reference).first()
    if row is None:
        v.detail(info,reference)
        return None
    alive(row);accessible(info,row,user);return project(row)
