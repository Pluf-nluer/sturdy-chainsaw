# SPDX-License-Identifier: AGPL-3.0-only
"""Process due credit auctions without depending on storefront reads."""
import logging

from django.db import transaction
from django.conf import settings
from django.db.models import Exists, OuterRef, Q, F
from django.utils import timezone

from apps.core.errors import DomainError

from .marketplace import advance
from .models import MarketplaceAuction, MarketplaceOffer, MarketplaceOrderBinding


logger = logging.getLogger(__name__)


def due_auctions(now):
    bound=MarketplaceOrderBinding.objects.filter(offer_id=OuterRef('pk'),active=True)
    due_offers = MarketplaceOffer.objects.filter(auction_id=OuterRef('pk'), expires_at__lte=now).filter(~Exists(bound))
    return MarketplaceAuction.objects.exclude(credit_policy=MarketplaceAuction.CreditPolicy.SIMULATED).filter(
        Q(status='OPEN', ends_at__lte=now)
        | (Q(status='SCO_OFFERED') & Exists(due_offers.filter(status='OFFERED')))
        | (Q(status='AWAITING_PAYMENT') & Exists(
            due_offers.filter(status='PAYMENT_DUE', review_required_at__isnull=True),
        ))
    )


def advance_due():
    """Lock and recheck each candidate; repeated or overlapping runs are safe."""
    from .stock import maintain
    maintain()
    now = timezone.now()
    due = due_auctions(now)
    candidates = list(due.order_by(F('last_maintenance_at').asc(nulls_first=True), 'pk').values_list('pk', flat=True)[:settings.POLICY['marketplace_auctions']['batch_size']])
    advanced = 0
    for pk in candidates:
        MarketplaceAuction.objects.filter(pk=pk).update(last_maintenance_at=now)
        try:
            with transaction.atomic():
                auction = due.select_for_update(skip_locked=True).filter(pk=pk).first()
                if auction is not None:
                    advance(auction, now=now)
                    advanced += 1
        except DomainError as error:
            logger.warning('Credit auction deadline requires review auction=%s code=%s', pk, error.code.value)
    return advanced
