# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only credit statements, obligations and read-only local reconciliation.

Callers lock the current identity and wallet before reading. Every credit writer
locks that wallet before committing, so the separate SELECTs share a consistent
local accounting boundary without locking auctions or invoking native services.
"""
from decimal import Decimal

from django.conf import settings
from django.core import signing
from django.db.models import Case, F, IntegerField, OuterRef, Prefetch, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.auctions.models import AuctionCreditHold, AuctionCreditHoldEvent, MarketplaceOffer
from apps.commerce.models import WalletOrderPayment
from apps.core.errors import DomainError, ErrorCode
from .models import WalletEntry

KINDS = ('OPENING_CREDIT', 'TOPUP', 'ORDER_DEBIT', 'ORDER_CREDIT',
         'AUCTION_COMPENSATION_DEBIT', 'AUCTION_COMPENSATION_CREDIT', 'UNCLASSIFIED')
ENTRY_RELATIONS = ('topup', 'order_debit', 'order_credit',
                   'auction_compensation_debit', 'auction_compensation_credit')
CURSOR_SALT = 'fuzzy-pancake.wallet-statement.v1'
ACTIVE = ('RESERVED', 'HELD')
ORDER_STATES = (*ACTIVE, 'VOIDED', 'REFUNDED', 'RELEASED')


def invalid(field):
    raise DomainError(ErrorCode.VALIDATION_INVALID, field, 'Choose valid wallet statement filters or reload the first page.')


def entries(wallet):
    """Classify from actual bindings and amounts; unknown legacy rows stay unknown."""
    links = sum((Case(When(**{name+'__isnull': False}, then=Value(1)), default=Value(0),
                      output_field=IntegerField()) for name in ENTRY_RELATIONS), Value(0))
    fee = Coalesce(F('order_credit__auction_fee__amount'), Value(Decimal(0)))
    return WalletEntry.objects.filter(wallet=wallet).annotate(_links=links).annotate(entry_kind=Case(
        When(_links=0, reference='opening-credit', amount__gte=0, then=Value('OPENING_CREDIT')),
        When(_links=1, topup__wallet=wallet, topup__state='COMPLETED',
             amount=F('topup__amount'), then=Value('TOPUP')),
        When(_links=1, order_debit__buyer_wallet=wallet, order_debit__status='RELEASED',
             amount=-F('order_debit__amount'), then=Value('ORDER_DEBIT')),
        When(_links=1, order_credit__seller_wallet=wallet, order_credit__status='RELEASED',
             amount=F('order_credit__amount')-fee, then=Value('ORDER_CREDIT')),
        When(_links=1, auction_compensation_debit__offer__buyer_id=wallet.user_id,
             auction_compensation_debit__action='COMPENSATE', amount=-F('auction_compensation_debit__amount'),
             then=Value('AUCTION_COMPENSATION_DEBIT')),
        When(_links=1, auction_compensation_credit__offer__auction__owner_id=wallet.user_id,
             auction_compensation_credit__action='COMPENSATE', amount=F('auction_compensation_credit__amount'),
             then=Value('AUCTION_COMPENSATION_CREDIT')),
        default=Value('UNCLASSIFIED')))


def entry_rows(wallet):
    return entries(wallet).select_related('topup', 'order_debit__placement__auction_binding__offer',
        'order_credit__placement__auction_binding__offer',
        'auction_compensation_debit__offer', 'auction_compensation_credit__offer')


def entry_view(row):
    """Return only this wallet's receipt links, never counterparty balances or proof."""
    from .wallet import topup_view
    kind = row.entry_kind
    source = None
    topup = None
    if kind == 'TOPUP':
        topup = topup_view(row.topup)
        source = dict(type='TOPUP', reference=str(row.topup.client_reference))
    elif kind in ('ORDER_DEBIT', 'ORDER_CREDIT'):
        payment = row.order_debit if kind == 'ORDER_DEBIT' else row.order_credit
        source = dict(type='ORDER', paymentId=str(payment.pk), orderId=str(payment.placement_id),
                      auctionId=None, offerId=None, offerKind=None)
        binding = getattr(payment.placement, 'auction_binding', None)
        if binding:
            source.update(auctionId=str(binding.offer.auction_id), offerId=str(binding.offer_id), offerKind=binding.offer.kind)
    elif kind.startswith('AUCTION_COMPENSATION_'):
        decision = row.auction_compensation_debit if kind.endswith('_DEBIT') else row.auction_compensation_credit
        source = dict(type='AUCTION', auctionId=str(decision.offer.auction_id),
                      offerId=str(decision.offer_id), offerKind=decision.offer.kind, decisionId=str(decision.pk))
    return dict(id=str(row.pk), reference=row.reference, amount=str(row.amount), currency='VND',
                createdAt=row.created_at.isoformat(), kind=kind, topup=topup, source=source)


def page(rows, wallet, section, filters, first=None, cursor=None):
    """Bound pagination to owner, endpoint and filters; count is before cursor."""
    from .wallet import wallet_scope
    limit = settings.EXPERIENCE['FUZCAKE_WALLET_STATEMENT_PAGE_SIZE']
    if first is None:
        first = limit
    if type(first) is not int or not 1 <= first <= limit:
        invalid('first')
    context = dict(version=1, owner=wallet_scope(wallet), section=section, filters=filters)
    count = rows.count()
    if cursor is not None:
        try:
            data = signing.loads(cursor, salt=CURSOR_SALT)
            if not isinstance(data, dict) or set(data) != {*context, 'last'} or any(data[key] != value for key, value in context.items()):
                raise ValueError
            last = data['last']
            if type(last) is not int or not 0 < last < 2**63:
                raise ValueError
        except (signing.BadSignature, ValueError, TypeError):
            invalid('cursor')
        rows = rows.filter(pk__lt=last)
    batch = list(rows.order_by('-pk')[:first+1])
    more = len(batch) > first
    items = batch[:first]
    end = signing.dumps({**context, 'last': items[-1].pk}, salt=CURSOR_SALT) if more else None
    return items, dict(totalCount=count, hasNextPage=more, nextCursor=end)


def transactions(wallet, first=None, cursor=None, kind=None):
    """Page this locked wallet's entries, optionally by one validated source kind."""
    if kind is not None and kind not in KINDS:
        invalid('kind')
    rows = entry_rows(wallet)
    if kind is not None:
        rows = rows.filter(entry_kind=kind)
    items, metadata = page(rows, wallet, 'transactions', dict(kind=kind), first, cursor)
    return dict(items=[entry_view(row) for row in items], **metadata)


def transaction_detail(wallet, identifier):
    """Look up a local entry ID within the wallet; foreign IDs remain NOT_FOUND."""
    row = entry_rows(wallet).filter(pk=identifier).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND)
    return entry_view(row)


def obligation_rows(wallet, kind, side):
    """Select historical credit ownership, not permission to operate the source."""
    if side not in ('BUYER', 'SELLER'):
        invalid('side')
    if kind == 'ORDER':
        field = 'buyer_wallet' if side == 'BUYER' else 'seller_wallet'
        return WalletOrderPayment.objects.filter(**{field: wallet}).select_related('placement__auction_binding__offer', 'auction_fee')
    if kind == 'AUCTION' and side == 'BUYER':
        events = AuctionCreditHoldEvent.objects.filter(hold_id=OuterRef('pk'))
        return AuctionCreditHold.objects.filter(wallet=wallet).select_related('auction').annotate(
            started_at=Subquery(events.order_by('pk').values('created_at')[:1]),
            changed_at=Subquery(events.order_by('-pk').values('created_at')[:1])).prefetch_related(
            Prefetch('auction__offers', queryset=MarketplaceOffer.objects.filter(buyer_id=wallet.user_id), to_attr='wallet_offers'))
    invalid('kind')


def obligation_view(wallet, row, kind, side):
    """History access follows wallet ownership, independently of current shop control."""
    if kind == 'ORDER':
        held = row.amount if side == 'BUYER' and row.status in ACTIVE else Decimal(0)
        binding = getattr(row.placement, 'auction_binding', None)
        fee_record = getattr(row, 'auction_fee', None)
        fee = fee_record.amount if fee_record else binding.offer.fee if binding else Decimal(0)
        return dict(id=str(row.pk), kind=kind, side=side, status=row.status, amount=str(row.amount),
                    heldAmount=str(held), currency=row.currency, orderId=str(row.placement_id),
                    platformFee=str(fee), sellerAmount=str(row.amount-fee), platformFeeCollected=fee_record is not None,
                    auctionId=str(binding.offer.auction_id) if binding else None,
                    offerId=str(binding.offer_id) if binding else None,
                    offerKind=binding.offer.kind if binding else None,
                    releaseReviewRequired=row.release_review_required, revision=row.revision,
                    createdAt=row.created_at.isoformat(), updatedAt=row.updated_at.isoformat(),
                    completedAt=row.completed_at.isoformat() if row.completed_at else None,
                    source='FUZCAKE_WALLET', testCredit=True)
    offers = row.auction.wallet_offers
    offer = offers[0] if offers else None
    return dict(id=str(row.pk), kind=kind, side=side, status='HELD' if row.amount else 'RELEASED',
                amount=str(row.amount), heldAmount=str(row.amount), currency='VND',
                auctionId=str(row.auction_id), auctionStatus=row.auction.status,
                creditPolicy=row.auction.credit_policy,
                createdAt=row.started_at.isoformat() if row.started_at else None,
                updatedAt=row.changed_at.isoformat() if row.changed_at else None,
                offerId=str(offer.pk) if offer else None, offerKind=offer.kind if offer else None,
                offerStatus=offer.status if offer else None,
                releaseReviewRequired=bool(offer and (offer.review_required_at or offer.payment_disputed_at)),
                source='FUZCAKE_WALLET', testCredit=True)


def obligations(wallet, kind='ORDER', side='BUYER', status=None, first=None, cursor=None):
    """Page one obligation family with its own state vocabulary and owner scope."""
    rows = obligation_rows(wallet, kind, side)
    if status is not None:
        allowed = ORDER_STATES if kind == 'ORDER' else ('HELD', 'RELEASED')
        if status not in allowed:
            invalid('status')
        rows = rows.filter(status=status) if kind == 'ORDER' else rows.filter(amount__gt=0) if status == 'HELD' else rows.filter(amount=0)
    items, metadata = page(rows, wallet, 'obligations', dict(kind=kind, side=side, status=status), first, cursor)
    return dict(items=[obligation_view(wallet, row, kind, side) for row in items], **metadata)


def obligation_detail(wallet, kind, identifier, side='BUYER', first=None, cursor=None):
    """Return one owned obligation and a source-bound page of minimal audit events."""
    row = obligation_rows(wallet, kind, side).filter(pk=identifier).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND)
    result = obligation_view(wallet, row, kind, side)
    rows = row.events.all()
    events, metadata = page(rows, wallet, 'obligation-events', dict(kind=kind, side=side, id=str(row.pk)), first, cursor)
    if kind == 'ORDER':
        history = [dict(id=str(event.pk), revision=event.revision, status=event.status,
                        kind=event.kind, createdAt=event.created_at.isoformat()) for event in events]
    else:
        history = [dict(id=str(event.pk), previousAmount=str(event.previous_amount), amount=str(event.amount),
                        createdAt=event.created_at.isoformat()) for event in events]
    return dict(obligation=result, events=dict(items=history, **metadata))


def reconciliation(wallet):
    """Compare complete local ledgers under the wallet lock. Never repair or settle."""
    ledger = entries(wallet)
    recorded = ledger.aggregate(total=Sum('amount'))['total'] or Decimal(0)
    orders = WalletOrderPayment.objects.filter(buyer_wallet=wallet, status__in=ACTIVE)
    auctions = AuctionCreditHold.objects.filter(wallet=wallet, amount__gt=0)
    order_total = orders.aggregate(total=Sum('amount'))['total'] or Decimal(0)
    auction_total = auctions.aggregate(total=Sum('amount'))['total'] or Decimal(0)
    unclassified = ledger.filter(entry_kind='UNCLASSIFIED').count()
    issues = []
    if recorded != wallet.balance:
        issues.append('BALANCE_MISMATCH')
    if order_total+auction_total != wallet.held_balance:
        issues.append('HELD_MISMATCH')
    if unclassified:
        issues.append('UNCLASSIFIED_ENTRIES')
    return dict(status='REVIEW_REQUIRED' if issues else 'MATCHED', issues=issues,
                balance=str(wallet.balance), ledgerBalance=str(recorded),
                balanceDifference=str(wallet.balance-recorded), heldBalance=str(wallet.held_balance),
                obligationHeldBalance=str(order_total+auction_total), heldDifference=str(wallet.held_balance-order_total-auction_total),
                orderHeldBalance=str(order_total), auctionHeldBalance=str(auction_total),
                activeOrderCount=orders.count(), activeAuctionCount=auctions.count(),
                transactionCount=ledger.count(), unclassifiedCount=unclassified,
                currency='VND', testCredit=True, nativeVerified=False, observedAt=timezone.now().isoformat())
