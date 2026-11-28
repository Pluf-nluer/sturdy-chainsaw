# SPDX-License-Identifier: AGPL-3.0-only
"""Split only the frozen fee of an auction-backed payment at credit settlement."""
from decimal import Decimal
from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.wallet import CAPACITY
from .models import MarketplaceOrderBinding as Binding, AuctionPlatformCredit, AuctionPlatformFee


def quoted_fee(payment):
    """Read the frozen fee from the original order binding, including terminal attempts."""
    binding = Binding.objects.select_related('offer').filter(placement_id=payment.placement_id).first()
    if binding is None:
        return Decimal(0)
    if binding.offer.fee < 0 or binding.offer.fee >= payment.amount:
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    return binding.offer.fee


def fee_for(payment):
    """Require an active ordered auction binding before collecting its quoted platform fee."""
    binding=Binding.objects.select_related('offer').filter(placement_id=payment.placement_id).first()
    if binding is not None and (not binding.active or binding.offer.status!='ORDERED'):
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    return quoted_fee(payment)


def collect_fee(payment, amount):
    """Caller commits buyer debit, seller credit, entries and payment state together."""
    if not amount:
        return
    account, _ = AuctionPlatformCredit.objects.select_for_update().get_or_create(pk=1)
    if account.balance + amount > CAPACITY or AuctionPlatformFee.objects.filter(payment=payment).exists():
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    account.balance += amount
    account.save(update_fields=['balance'])
    AuctionPlatformFee.objects.create(payment=payment, account=account, amount=amount, balance_after=account.balance)
