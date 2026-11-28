# SPDX-License-Identifier: AGPL-3.0-only
"""Apply a frozen credit policy within the marketplace auction transaction."""
from uuid import uuid4

from django.conf import settings

from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Wallet

from .credit_holds import set_hold
from .models import AuctionCreditHold, MarketplaceAuction


Policy = MarketplaceAuction.CreditPolicy


def uses_credit(auction):
    return auction.credit_policy != Policy.SIMULATED


def require_credit():
    if not settings.FUZCAKE_ENABLED:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def lock_wallets(*bidders):
    """Acquire a bid's participating wallets in primary-key order."""
    list(Wallet.objects.select_for_update().filter(user_id__in=bidders).order_by('pk'))


def fund_bid(auction, bidder_id, amount, previous_leader, reference):
    if not uses_credit(auction):
        return
    require_credit()
    policy = auction.credit_policy
    if policy == Policy.PREFUNDED_LIMIT:
        held = AuctionCreditHold.objects.filter(
            auction=auction, wallet__user_id=bidder_id,
        ).values_list('amount', flat=True).first()
        if held is None or held < amount + auction.buyer_fee:
            raise DomainError(ErrorCode.WALLET_INSUFFICIENT_FUNDS, 'value')
        return
    if policy == Policy.BID_TOTAL and previous_leader is not None and previous_leader != bidder_id:
        lock_wallets(bidder_id, previous_leader)
        set_hold(auction.pk, previous_leader, 0, uuid4())
    target = auction.guarantee_amount if policy == Policy.PARTICIPATION else amount + auction.buyer_fee
    set_hold(auction.pk, bidder_id, target, reference)


def register_limit(auction, bidder_id, limit, reference):
    require_credit()
    if auction.credit_policy != Policy.PREFUNDED_LIMIT:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'action')
    bid = auction.bids.filter(bidder_id=bidder_id).order_by('-amount').first()
    minimum = (bid.amount if bid else auction.starting_price) + auction.buyer_fee
    if limit < minimum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'value')
    set_hold(auction.pk, bidder_id, limit, reference)


def release_losers(auction, winner_id):
    if not uses_credit(auction):
        return
    bidders = list(AuctionCreditHold.objects.filter(auction=auction, amount__gt=0)
                   .exclude(wallet__user_id=winner_id).order_by('wallet_id')
                   .values_list('wallet__user_id', flat=True))
    lock_wallets(*bidders)
    for bidder in bidders:
        set_hold(auction.pk, bidder, 0, uuid4())


def fund_offer(auction, offer, reference):
    if not uses_credit(auction):
        return
    require_credit()
    target = auction.guarantee_amount if auction.credit_policy == Policy.PARTICIPATION else offer.amount + offer.fee
    set_hold(auction.pk, offer.buyer_id, target, reference)


def private_credit(auction,user):
    """Read one buyer's auction/order contribution in a single database snapshot."""
    if not uses_credit(auction) or user is None or not user.is_authenticated:
        return None
    from decimal import Decimal
    from django.db.models import OuterRef,Subquery,Value,DecimalField
    from django.db.models.functions import Coalesce
    from apps.commerce.models import WalletOrderPayment
    from .models import MarketplaceOrderBinding
    holds=AuctionCreditHold.objects.filter(auction=auction,wallet_id=OuterRef('pk'))
    bindings=MarketplaceOrderBinding.objects.filter(offer__auction=auction,offer__buyer_id=OuterRef('user_id'),active=True)
    payments=WalletOrderPayment.objects.filter(buyer_wallet_id=OuterRef('pk'),
        placement__auction_binding__offer__auction=auction,placement__auction_binding__active=True)
    money=DecimalField(max_digits=18,decimal_places=0)
    row=Wallet.objects.filter(user=user).annotate(
        auction_held=Coalesce(Subquery(holds.values('amount')[:1]),Value(Decimal(0)),output_field=money),
        order_held=Coalesce(Subquery(payments.filter(status__in=['RESERVED','HELD']).values('amount')[:1]),Value(Decimal(0)),output_field=money),
        bound_order=Subquery(bindings.values('placement_id')[:1]),
        placement_state=Subquery(bindings.values('placement__state')[:1]),
        payment_state=Subquery(payments.values('status')[:1]),
    ).values('auction_held','order_held','bound_order','placement_state','payment_state').first()
    if row is None:return None
    return dict(auctionHeld=str(row['auction_held']),orderHeld=str(row['order_held']),
        heldTotal=str(row['auction_held']+row['order_held']),currency='VND',
        orderId=str(row['bound_order']) if row['bound_order'] is not None else None,
        placementState=row['placement_state'],paymentState=row['payment_state'])
