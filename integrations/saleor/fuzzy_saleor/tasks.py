# SPDX-License-Identifier: AGPL-3.0-only
"""Native cleanup policy which preserves auction obligations and cancellation tombstones."""
from decimal import Decimal
from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from saleor.celeryconf import app
from saleor.core.db.connection import allow_writer
from saleor.checkout.models import Checkout, CheckoutLine
from saleor.checkout.utils import delete_checkouts
from saleor.payment.models import TransactionItem

MARKER = 'fuzzy_pancake.auction_reservation'


@app.task
@allow_writer()
def delete_expired_checkouts(batch_size=2000, batch_count=5, invocation_count=1, invocation_limit=500):
    """Apply pinned native TTL/financial exclusions to ordinary checkouts only.

    Auction checkouts and released empty tombstones have explicit lifetimes.
    Keeping a tombstone prevents an old delayed reserve from creating it again.
    """
    now=timezone.now()
    lines=CheckoutLine.objects.filter(checkout_id=OuterRef('pk'))
    funds=TransactionItem.objects.filter(checkout_id=OuterRef('pk')).filter(
        Q(authorized_value__gt=Decimal(0)) | Q(authorize_pending_value__gt=Decimal(0))
        | Q(charged_value__gt=Decimal(0)) | Q(charge_pending_value__gt=Decimal(0))
        | Q(refund_pending_value__gt=Decimal(0)) | Q(cancel_pending_value__gt=Decimal(0)))
    expired=(Q(last_change__lt=now-settings.ANONYMOUS_CHECKOUTS_TIMEDELTA,email__isnull=True,user__isnull=True)
        | Q(last_change__lt=now-settings.USER_CHECKOUTS_TIMEDELTA)&(Q(email__isnull=False)|Q(user__isnull=False))
        | Q(last_change__lt=now-settings.EMPTY_CHECKOUTS_TIMEDELTA)&~Q(Exists(lines)))
    rows=Checkout.objects.filter(expired).filter(~Exists(funds)).exclude(
        metadata_storage__private_metadata__has_key=MARKER)
    deleted=0
    for _ in range(min(batch_count,5)):
        identities=list(rows.order_by('pk').values_list('pk',flat=True)[:min(batch_size,2000)])
        if not identities:break
        deleted+=delete_checkouts(identities)
    more=rows.exists()
    if more and invocation_count<min(invocation_limit,500):
        delete_expired_checkouts.delay(batch_size=batch_size,batch_count=batch_count,
            invocation_count=invocation_count+1,invocation_limit=invocation_limit)
    return deleted,more
