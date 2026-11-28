# SPDX-License-Identifier: AGPL-3.0-only
"""Wallet hold accounting for auction and SCO transitions."""
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.conf import settings
from django.db import transaction

from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Persona, Wallet

from .models import AuctionCreditHold, AuctionCreditHoldEvent, MarketplaceAuction


MAX_CREDIT = Decimal('999999999999999999')


def credit_amount(value):
    """Reject values that cannot be represented exactly by the VND wallet."""
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0 <= amount <= MAX_CREDIT or amount != amount.to_integral_value():
            raise ValueError
    except (InvalidOperation, ValueError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'amount') from None
    return amount


@transaction.atomic
def set_hold(auction_id, bidder_id, target, client_reference):
    """Change only this obligation, using the same balance and row lock as orders.

    The caller must authorize the participant and determine the target from a
    locked business transition and its frozen policy. No resolver calls this
    primitive directly. Release uses a zero target after proven discharge.
    """
    if not isinstance(client_reference, UUID):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference')
    target = credit_amount(target)
    if target and not settings.FUZCAKE_ENABLED:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    auction = MarketplaceAuction.objects.select_for_update().filter(pk=auction_id).first()
    if auction is None:
        raise DomainError(ErrorCode.NOT_FOUND)
    if auction.currency != 'VND' or bidder_id == auction.owner_id:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'bidder')
    wallet = Wallet.objects.select_for_update().filter(user_id=bidder_id).first()
    if wallet is None or not Persona.objects.filter(user_id=bidder_id).exists():
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)

    prior = AuctionCreditHoldEvent.objects.select_related('hold').filter(
        wallet=wallet, client_reference=client_reference,
    ).first()
    if prior is not None:
        if prior.hold.auction_id != auction.pk or prior.amount != target:
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return prior, False

    hold, _ = AuctionCreditHold.objects.get_or_create(auction=auction, wallet=wallet)
    if hold.amount > wallet.held_balance:
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    updated_held = wallet.held_balance - hold.amount + target
    if updated_held > wallet.balance:
        available=wallet.balance-wallet.held_balance
        additional=max(Decimal(0),target-hold.amount)
        raise DomainError(ErrorCode.WALLET_INSUFFICIENT_FUNDS,params=dict(currency='VND',
            additionalRequired=str(additional),available=str(available),shortfall=str(additional-available)))
    event = AuctionCreditHoldEvent.objects.create(
        hold=hold, wallet=wallet, client_reference=client_reference,
        previous_amount=hold.amount, amount=target, wallet_held=updated_held,
    )
    hold.amount = target
    hold.save(update_fields=['amount'])
    wallet.held_balance = updated_held
    wallet.save(update_fields=['held_balance'])
    return event, True
