# SPDX-License-Identifier: AGPL-3.0-only
"""Private manual simulated-bid withdrawal, with atomic active-leader recalculation and unchanged attempt quotas."""
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.grading.submissions import text
from . import simulation as s, plans as p
from .models import DemoAuctionBid as Bid, DemoAuctionSession as Session, DemoBidWithdrawalRequest as Request, DemoBidWithdrawalEvent as Event

REASONS=('INPUT_MISTAKE','ITEM_INFORMATION','OTHER')


def project(row,session,staff=False):
    """Project private case history; actor identities are restricted to staff views."""
    value=dict(id=row.pk,session_id=row.session_id,bid_id=row.bid_id,status=row.status,revision=row.revision,
        reason=row.reason,details=row.details,evidence_reference=row.evidence_reference,context=row.context,
        decision_message=row.decision_message,created_at=row.created_at,closed_at=row.closed_at,
        source='LOCAL_BID_WITHDRAWAL_REVIEW',is_demo=True,real_bid_withdrawn=False,real_guarantee_released=False,
        demo_bid_withdrawn=row.bid.withdrawn_at is not None,
        events=[dict(status=e.status,revision=e.revision,session_revision=e.session_revision,demo_leader_alias=e.demo_leader_alias,
            demo_amount=s.fmt(session,e.demo_amount),created_at=e.created_at,actor_id=e.actor_id if staff else None)
            for e in row.events.filter(revision__lte=row.revision).order_by('revision')])
    if staff:value['requester_user_id']=row.requester_id
    return value


def event(row,session,user,nonce,digest):
    Event.objects.create(request=row,actor=user,client_reference=nonce,digest=digest,status=row.status,revision=row.revision,
        session_revision=session.revision,demo_leader_alias=session.leader_alias,demo_amount=session.highest_amount)


@transaction.atomic
def request(info,bid_id,client_reference,expected_session_revision,reason,details,demo_accepted,evidence_reference=None):
    """Create an own-bid inquiry without withdrawing it; enforce window, revision and retained quotas."""
    user=s.actor(info.context);p.ack(demo_accepted);nonce=p.reference(client_reference)
    bid_id=p.identifier(bid_id,'bidId')
    if reason not in REASONS:p.invalid('reason')
    details=text(details,'details',s.config()['withdrawal_text_max_length'])
    evidence_reference=p.reference(evidence_reference,'evidenceReference') if evidence_reference is not None else None
    list(User.objects.select_for_update().filter(pk=user.pk));user=s.actor(info.context)
    digest=p.fingerprint([user.pk,'REQUEST',bid_id,expected_session_revision,reason,details,str(evidence_reference) if evidence_reference else None])
    old=Request.objects.select_related('session','bid').filter(requester=user,client_reference=nonce).first()
    if old:
        s.alive(old.session)
        if old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(old,old.session),False
    if Event.objects.filter(actor=user,client_reference=nonce).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
    candidate=Bid.objects.filter(pk=bid_id,user=user).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'bidId')
    session=s.lookup(candidate.session_id,True)
    s.revision(session,expected_session_revision)
    bid=Bid.objects.select_for_update().filter(pk=bid_id,user=user,session=session).first()
    if bid is None:raise DomainError(ErrorCode.NOT_FOUND,'bidId')
    if session.status!='OPEN' or not session.starts_at<=timezone.now()<session.ends_at or bid.withdrawn_at is not None:
        raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
    if Request.objects.filter(bid=bid,status='PENDING').exists():raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
    if Request.objects.filter(session=session).count()>=s.config()['max_withdrawal_requests'] or Request.objects.filter(session=session,requester=user).count()>=s.config()['max_withdrawals_per_user']:
        raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_LIMIT)
    context=dict(bid_amount=s.fmt(session,bid.amount),bid_sequence=bid.sequence,session_revision=session.revision,
        demo_leader_alias=str(session.leader_alias) if session.leader_alias else None,current_demo_amount=s.fmt(session,session.highest_amount),
        terms_digest=session.terms_digest,withdrawal_rules=session.configuration['withdrawal_rules'])
    row=Request.objects.create(session=session,bid=bid,requester=user,client_reference=nonce,digest=digest,
        reason=reason,details=details,evidence_reference=evidence_reference,context=context)
    event(row,session,user,nonce,digest)
    return project(row,session),True


@transaction.atomic
def decide(info,id,client_reference,expected_revision,expected_session_revision,decision,message,policy_checked,demo_accepted):
    """Review another user's case; approval atomically soft-withdraws the bid and recalculates the leader."""
    user=s.actor(info.context,'review_demo_bid_withdrawals');p.ack(demo_accepted)
    reference=p.reference(id,'id');nonce=p.reference(client_reference)
    if decision not in ('APPROVED','REJECTED'):p.invalid('decision')
    if decision=='APPROVED' and policy_checked is not True:raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_POLICY)
    message=text(message,'message',s.config()['withdrawal_text_max_length'])
    candidate=Request.objects.filter(pk=reference).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    list(User.objects.select_for_update().filter(pk__in=[user.pk,candidate.requester_id]).order_by('pk'))
    user=s.actor(info.context,'review_demo_bid_withdrawals')
    session=s.lookup(candidate.session_id,True)
    row=Request.objects.select_for_update().select_related('bid').filter(pk=reference).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if user.pk in (row.requester_id,session.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    digest=p.fingerprint([user.pk,'REVIEW',str(reference),expected_revision,expected_session_revision,decision,message,policy_checked])
    old=Event.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.request_id!=row.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(row,session,True),False
    s.revision(row,expected_revision);s.revision(session,expected_session_revision)
    if row.status!='PENDING':raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
    if decision=='APPROVED':
        if session.status!='OPEN' or not session.starts_at<=timezone.now()<session.ends_at:raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
        bid=Bid.objects.select_for_update().get(pk=row.bid_id)
        if bid.withdrawn_at is not None:raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
        bid.withdrawn_at=timezone.now();bid.save(update_fields=['withdrawn_at'])
        leader=session.bids.filter(withdrawn_at__isnull=True).order_by('-amount','-sequence').first()
        session.highest_amount=leader.amount if leader else None
        session.leader_alias=leader.participant_id if leader else None
        session.active_bid_count=session.bids.filter(withdrawn_at__isnull=True).count()
        session.revision+=1;session.save(update_fields=['active_bid_count','highest_amount','leader_alias','revision'])
        row.bid=bid
    row.status=decision;row.revision+=1;row.closed_at=timezone.now();row.decision_message=message
    row.save(update_fields=['status','revision','closed_at','decision_message'])
    event(row,session,user,nonce,digest)
    return project(row,session,True),True


@transaction.atomic
def cancel(info,id,client_reference,expected_revision,demo_accepted):
    """Close an own pending inquiry while preserving its bid and consumed request quota."""
    user=s.actor(info.context);p.ack(demo_accepted);reference=p.reference(id,'id');nonce=p.reference(client_reference)
    list(User.objects.select_for_update().filter(pk=user.pk));user=s.actor(info.context)
    candidate=Request.objects.filter(pk=reference,requester=user).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    session=s.lookup(candidate.session_id,True)
    row=Request.objects.select_for_update().select_related('bid').filter(pk=reference,requester=user).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    digest=p.fingerprint([user.pk,'CANCEL',str(reference),expected_revision])
    old=Event.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.request_id!=row.pk or old.digest!=digest:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(row,session),False
    s.revision(row,expected_revision)
    if row.status!='PENDING':raise DomainError(ErrorCode.AUCTION_WITHDRAWAL_STATE)
    row.status='WITHDRAWN';row.revision+=1;row.closed_at=timezone.now()
    row.save(update_fields=['status','revision','closed_at'])
    event(row,session,user,nonce,digest)
    return project(row,session),True


def listing(info,session_id,staff=False):
    """Read bounded retained cases for the owner or an explicitly authorized administrator."""
    user=s.actor(info.context,'view_demo_bid_withdrawals' if staff else None);session=s.lookup(session_id)
    rows=Request.objects.filter(session=session).select_related('bid')
    if not staff:rows=rows.filter(requester=user)
    return [project(row,session,staff) for row in rows.order_by('-created_at')]
