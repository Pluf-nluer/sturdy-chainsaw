# SPDX-License-Identifier: AGPL-3.0-only
"""Private participant evidence and authorized, bounded auction-credit decisions."""
from datetime import timedelta
from uuid import uuid4
import unicodedata

from django.db import transaction
from django.db.models import Q
from django.conf import settings
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Wallet, WalletEntry
from apps.fuzcake.wallet import CAPACITY
from .credit_holds import credit_amount, set_hold
from .models import (MarketplaceAuction as Auction, MarketplaceOffer as Offer,
    MarketplaceAuctionEvent as Event, MarketplaceOrderBinding as Binding,
    MarketplaceCheckoutPreparation as Preparation, MarketplaceOfferEvidence as Evidence,
    MarketplaceOfferDecision as Decision, AuctionCreditHold)
from .marketplace import actor, fingerprint, view


def text(value, maximum, field):
    """Validate bounded plain-text evidence or reasons without interpreting markup."""
    if (not isinstance(value,str) or not 10<=len(value.strip())<=maximum
            or any(unicodedata.category(c) in ('Cs',) or (unicodedata.category(c)=='Cc' and c not in '\n\t') for c in value)):
        raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    return value.strip()


def reviewer(request, charge=False):
    """Require current admin identity and the dedicated review or compensation permission."""
    user=actor(request)
    if (user.role!='ADMIN' or not user.has_perm('auctions.review_credit_offer')
            or charge and not user.has_perm('auctions.charge_auction_compensation')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def evidence_view(row):
    """Project a statement with its actual author relationship, never another party consent."""
    return dict(id=row.pk,statement=row.statement,createdAt=row.created_at.isoformat(),
                participant='BUYER' if row.actor_id==row.offer.buyer_id else 'SELLER' if row.actor_id==row.offer.auction.owner_id else 'REVIEWER')


@transaction.atomic
def submit(request,offer_id,client_reference,statement):
    """Record an immutable statement from a participant or permitted reviewer under their own identity."""
    user=User.objects.select_for_update(no_key=True).get(pk=actor(request).pk)
    actor(request)
    offer=Offer.objects.select_related('auction').filter(pk=offer_id).first()
    if offer is None:raise DomainError(ErrorCode.NOT_FOUND)
    if user.pk not in (offer.buyer_id,offer.auction.owner_id) and (user.role!='ADMIN' or not user.has_perm('auctions.review_credit_offer')):
        raise DomainError(ErrorCode.NOT_FOUND)
    statement=text(statement,settings.POLICY['marketplace_auctions']['evidence_max_length'],'statement')
    hashed=fingerprint('OFFER_EVIDENCE',[offer_id,statement])
    previous=Evidence.objects.filter(actor=user,client_reference=client_reference).first()
    if previous:
        if previous.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return evidence_view(previous)
    Auction.objects.select_for_update().get(pk=offer.auction_id)
    offer.refresh_from_db()
    if offer.status not in ('PAYMENT_DUE','ORDERED') or (offer.status=='ORDERED' and offer.payment_disputed_at is None) or offer.evidence.filter(actor=user).count()>=settings.POLICY['marketplace_auctions']['evidence_max_count']:
        raise DomainError(ErrorCode.CONFLICT)
    row=Evidence.objects.create(offer=offer,actor=user,client_reference=client_reference,digest=hashed,statement=statement)
    return evidence_view(row)


def detail(request,offer_id,before_evidence=None,first=None):
    """Read only authorized evidence with complete counts and a bounded cursor page."""
    user=actor(request)
    offers=Offer.objects.select_related('auction').filter(pk=offer_id)
    if user.role!='ADMIN' or not user.has_perm('auctions.review_credit_offer'):
        offers=offers.filter(Q(buyer=user)|Q(auction__owner=user))
    offer=offers.first()
    if offer is None:raise DomainError(ErrorCode.NOT_FOUND)
    if user.pk in (offer.buyer_id,offer.auction.owner_id):
        evidence=offer.evidence.filter(actor=user)
    else:
        reviewer(request)
        evidence=offer.evidence.all()
    first=settings.POLICY['marketplace_auctions']['page_size'] if first is None else first
    if type(first) is not int or not 1<=first<=settings.POLICY['marketplace_auctions']['page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    count=evidence.count()
    if before_evidence is not None:
        if not str(before_evidence).isdigit() or not 0<int(before_evidence)<2**63:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'beforeEvidence')
        evidence=evidence.filter(pk__lt=int(before_evidence))
    batch=list(evidence.select_related('offer__auction').order_by('-id')[:first+1])
    return dict(offerId=str(offer.pk),revision=offer.auction.revision,
        evidenceCount=count,hasNextPage=len(batch)>first,endId=str(batch[first-1].pk) if len(batch)>first else None,
        reviewRequired=offer.review_required_at is not None,
        evidence=[evidence_view(row) for row in batch[:first]],
        decisions=[dict(action=row.action,amount=str(row.amount),createdAt=row.created_at.isoformat())
                   for row in offer.decisions.order_by('id')])


def decide(request,offer_id,action,expected_revision,client_reference,reason,evidence_ids,
           verified,compensation_amount='0'):
    """Review never discharges a native create or an unresolved price preparation."""
    if action not in ('RELEASE','RESUME','COMPENSATE'):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'action')
    user=reviewer(request,action=='COMPENSATE')
    reason=text(reason,settings.POLICY['marketplace_auctions']['review_reason_max_length'],'reason')
    amount=credit_amount(compensation_amount)
    if verified is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED,'verified')
    if not isinstance(evidence_ids,list) or not evidence_ids or len(evidence_ids)>100:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED,'evidenceIds')
    try:
        evidence_ids=sorted({int(value) for value in evidence_ids})
        if any(not 1<=value<2**63 for value in evidence_ids):raise ValueError()
    except (TypeError,ValueError):raise DomainError(ErrorCode.VALIDATION_INVALID,'evidenceIds') from None
    preview=Offer.objects.select_related('auction').filter(pk=offer_id).first()
    if preview is None:raise DomainError(ErrorCode.NOT_FOUND)
    hashed=fingerprint('REVIEW_OFFER',[offer_id,action,expected_revision,reason,evidence_ids,amount,verified])
    with transaction.atomic():
        # Every multi-wallet writer locks all participating identities first.
        list(User.objects.select_for_update(no_key=True).filter(
            pk__in=[user.pk,preview.buyer_id,preview.auction.owner_id]).order_by('pk'))
        user=reviewer(request,action=='COMPENSATE')
        active_binding=Binding.objects.filter(offer_id=preview.pk,active=True).first()
        if active_binding:
            from apps.commerce.models import OrderPlacement
            placement=OrderPlacement.objects.select_for_update().get(pk=active_binding.placement_id)
        auction=Auction.objects.select_for_update().get(pk=preview.auction_id)
        offer=Offer.objects.select_for_update().get(pk=preview.pk)
        offer.auction=auction
        if user.pk in (offer.buyer_id,auction.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        previous=Event.objects.filter(actor=user,client_reference=client_reference).first()
        if previous:
            if previous.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
            return view(auction,user)
        if auction.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        ordered=auction.status=='ORDERED' and offer.status=='ORDERED'
        if auction.credit_policy=='SIMULATED' or (not ordered and (auction.status!='AWAITING_PAYMENT' or offer.status!='PAYMENT_DUE')) or offer.review_required_at is None:
            raise DomainError(ErrorCode.CONFLICT)
        if active_binding and (not ordered or placement.state!='CREATED'):
            raise DomainError(ErrorCode.ORDER_OUTCOME_UNKNOWN)
        if ordered and action!='RESUME':
            raise DomainError(ErrorCode.ORDER_CONSENT_REQUIRED)
        if Preparation.objects.filter(offer=offer,state__in=['SUBMITTING','UNKNOWN']).exists():
            raise DomainError(ErrorCode.ORDER_OUTCOME_UNKNOWN)
        if not ordered and auction.policy_version!='1.0.0':
            from .stock import require_held
            require_held(auction)
        if Evidence.objects.filter(offer=offer,pk__in=evidence_ids).count()!=len(evidence_ids):
            raise DomainError(ErrorCode.NOT_FOUND,'evidenceIds')
        if action!='COMPENSATE' and amount or action=='COMPENSATE' and (amount<=0 or amount>auction.compensation_limit):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'compensationAmount')
        event=Event.objects.create(auction=auction,actor=user,client_reference=client_reference,digest=hashed,action='REVIEW_'+action)
        decision=Decision.objects.create(event=event,offer=offer,action=action,amount=amount,reason=reason,evidence_ids=evidence_ids)
        if action=='COMPENSATE':
            wallets={row.user_id:row for row in Wallet.objects.select_for_update().filter(
                user_id__in=[offer.buyer_id,auction.owner_id]).order_by('pk')}
            buyer=wallets.get(offer.buyer_id);seller=wallets.get(auction.owner_id)
            hold=AuctionCreditHold.objects.filter(auction=auction,wallet=buyer).first()
            if buyer is None or seller is None or hold is None or amount>hold.amount or buyer.held_balance<hold.amount:
                raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
            if seller.balance+amount>CAPACITY:raise DomainError(ErrorCode.WALLET_RECIPIENT_LIMIT)
            # Release this obligation, then debit/credit exactly the approved part.
            # All changes and immutable entries remain in this outer transaction.
            set_hold(auction.pk,offer.buyer_id,0,uuid4())
            buyer.refresh_from_db()
            buyer.balance-=amount;seller.balance+=amount
            buyer.save(update_fields=['balance']);seller.save(update_fields=['balance'])
            decision.debit_entry=WalletEntry.objects.create(wallet=buyer,reference=f'auction-review:{decision.pk}:debit',amount=-amount)
            decision.credit_entry=WalletEntry.objects.create(wallet=seller,reference=f'auction-review:{decision.pk}:credit',amount=amount)
            decision.save(update_fields=['debit_entry','credit_entry'])
        elif action=='RELEASE':
            set_hold(auction.pk,offer.buyer_id,0,uuid4())
        if action=='RESUME':
            offer.review_required_at=None;offer.payment_disputed_at=None;offer.payment_dispute_reason=''
            if not ordered:
                offer.expires_at=timezone.now()+timedelta(hours=auction.payment_hours)
                # A changed deadline requires fresh price/terms confirmation.
                Preparation.objects.filter(offer=offer).update(state='NEEDS_CONSENT',failure_code='')
        else:
            offer.status='FAILED';offer.failure_reason=reason
            auction.status='SCO_READY'
        offer.save()
        auction.revision+=1;auction.save(update_fields=['status','revision'])
        from apps.notifications.auction_events import offer_changed
        offer_changed(offer,'REVIEW_'+action+'_'+str(auction.revision))
        return view(auction,user)
