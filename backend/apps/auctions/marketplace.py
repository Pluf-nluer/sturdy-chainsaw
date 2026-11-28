# SPDX-License-Identifier: AGPL-3.0-only
"""Transactional bidding and opt-in second-chance offers; credit settlement reuses the owner-bound order ledger."""
import hashlib
import json
from uuid import uuid4
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.conf import settings
from django.db.models import Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.catalog.models import ManagedProduct
from apps.catalog.schema import CatalogQuery
from apps.core.errors import DomainError, ErrorCode
from apps.notifications.auction_events import auction_changed, offer_changed
from . import credit_policy, stock
from .credit_holds import set_hold
from .models import MarketplaceAuction as Auction, MarketplaceBid as Bid, MarketplaceOffer as Offer, MarketplaceAuctionEvent as Event, MarketplaceOrderBinding


def fail(code=ErrorCode.CONFLICT, field=None):
    raise DomainError(code, field)


def amount(value, currency, positive=False):
    try:
        result = Decimal(str(value))
        scale = Decimal('1') if currency == 'VND' else Decimal('.01')
        if not result.is_finite() or result < 0 or result > Decimal('99999999999999') or (positive and result <= 0) or result != result.quantize(scale):
            raise ValueError()
        return result
    except (ValueError, InvalidOperation):
        fail(ErrorCode.VALIDATION_INVALID, 'amount')


def gate():
    if not settings.POLICY['marketplace_auctions']['enabled']:
        fail(ErrorCode.FEATURE_DISABLED)


def actor(request):
    from apps.commerce.orders import actor as current_identity
    return current_identity(request)


def eligible(row):
    store = row.product.store
    return store.is_active and not store.is_suspended and row.owner.is_active and row.owner.role in ("SELLER","ADMIN")


def advance(row, now=None):
    """Must hold auction lock. Time closes bids; nonpayment needs seller review before SCO."""
    now = timezone.now() if now is None else now
    if row.status == 'OPEN' and now >= row.ends_at:
        leader = row.bids.order_by('-amount', 'id').first()
        credit_policy.release_losers(row, leader.bidder_id if leader else None)
        if leader:
            winner_offer = Offer.objects.create(auction=row, buyer=leader.bidder, bid=leader, kind='WINNER',
                status='PAYMENT_DUE', amount=leader.amount, fee=row.buyer_fee,
                expires_at=row.ends_at + timedelta(hours=row.payment_hours))
            offer_changed(winner_offer)
            row.status = 'AWAITING_PAYMENT'
        else:
            row.status = 'UNSOLD'
            stock.request_release(row.pk)
        row.revision += 1
        row.save()
        auction_changed(row,'CLOSED')
    if row.status == 'SCO_OFFERED':
        offer = row.offers.filter(status='OFFERED').first()
        if offer and now >= offer.expires_at:
            offer.status = 'EXPIRED'; offer.save(); offer_changed(offer)
            row.status = 'SCO_READY'; row.revision += 1; row.save()
    if row.status == 'AWAITING_PAYMENT' and credit_policy.uses_credit(row):
        offer = row.offers.filter(
            status='PAYMENT_DUE', expires_at__lte=now, review_required_at__isnull=True,
        ).first()
        if offer and not MarketplaceOrderBinding.objects.filter(offer=offer,active=True).exists():
            offer.review_required_at = now
            offer.save(update_fields=['review_required_at'])
            row.revision += 1
            row.save(update_fields=['revision'])
            offer_changed(offer, 'DEADLINE_PASSED')



def offer_view(o, include_dispute_reason=False):
    return dict(id=str(o.pk), kind=o.kind, status=o.status, amount=str(o.amount), fee=str(o.fee),
        total=str(o.amount+o.fee), expiresAt=o.expires_at.isoformat(), paymentExpired=timezone.now() >= o.expires_at,
        paidAt=o.paid_at.isoformat() if o.paid_at else None,
        paymentReviewRequired=o.review_required_at is not None,
        paymentDisputed=o.payment_disputed_at is not None,
        **({'paymentDisputeReason':o.payment_dispute_reason or None} if include_dispute_reason else {}))


def view(row, user=None):
    from apps.fuzcake.models import AuctionFixture
    best = row.bids.aggregate(value=Max('amount'))['value']
    own = user and user.is_authenticated and user.pk == row.owner_id
    my_offer = row.offers.filter(buyer=user).order_by('-created_at').first() if user and user.is_authenticated else None
    my_bid = row.bids.filter(bidder=user).aggregate(value=Max('amount'))['value'] if user and user.is_authenticated else None
    return dict(id=str(row.pk), title=row.title, product=row.product_snapshot, currency=row.currency,
        terms=row.terms, policyVersion=row.policy_version, compensationLimit=str(row.compensation_limit),
        compensationRecipient='SELLER', buyerFeeRecipient='PLATFORM', status=row.status, revision=row.revision, startingPrice=str(row.starting_price),
        bidIncrement=str(row.bid_increment), buyerFee=str(row.buyer_fee), guaranteeAmount=str(row.guarantee_amount),
        currentAmount=str(best) if best is not None else None, nextMinimum=str(best + row.bid_increment if best is not None else row.starting_price),
        bidCount=row.bids.count(), startsAt=row.starts_at.isoformat(), endsAt=row.ends_at.isoformat(),
        paymentHours=row.payment_hours, isOwner=bool(own), myBid=str(my_bid) if my_bid is not None else None,
        myOffer=offer_view(my_offer, include_dispute_reason=True) if my_offer else None,
        myCredit=credit_policy.private_credit(row,user),
        creditTermsDigest=credit_terms_digest(row) if credit_policy.uses_credit(row) else None,
        scoTermsDigest=credit_terms_digest(row, my_offer)
        if credit_policy.uses_credit(row) and my_offer and my_offer.status == 'OFFERED' else None,
        offers=[offer_view(o) for o in row.offers.order_by('created_at')] if own else [],
        isFuzcakeData=AuctionFixture.objects.filter(auction=row).exists(),
        paymentMode=row.credit_policy if credit_policy.uses_credit(row) else 'SIMULATED_POSTPAID',
        realFundsHeld=False, inventoryReserved=credit_policy.uses_credit(row) and stock.Lease.objects.filter(auction=row,state='HELD',release_requested=False).exists(),
        checkoutTermsDigest=credit_terms_digest(row, my_offer) if my_offer and credit_policy.uses_credit(row) else None,
        checkoutState=(getattr(getattr(my_offer, 'checkout_preparation', None), 'state', None) if my_offer else None),
        biddingOpen=settings.POLICY['marketplace_auctions']['enabled'] and row.status=='OPEN' and row.starts_at <= timezone.now() < row.ends_at and eligible(row))


@transaction.atomic
def detail(request, id):
    row = Auction.objects.select_for_update(of=('self',)).select_related('product__store', 'owner').filter(pk=id).first()
    if not row: fail(ErrorCode.NOT_FOUND)
    if not credit_policy.uses_credit(row):gate()
    if credit_policy.uses_credit(row) and not stock.Lease.objects.filter(auction=row,published_at__isnull=False).exists():
        identity=getattr(request.user,'pk',None)
        if row.owner_id!=identity and not row.offers.filter(buyer_id=identity).exists():
            fail(ErrorCode.NOT_FOUND)
    # Credit transitions must run under a command or worker, never a public read.
    if not credit_policy.uses_credit(row):
        advance(row)
    user=actor(request) if getattr(request.user,"is_authenticated",False) else request.user
    return view(row, user)


def listing(request, mine=False, before=None):
    gate()
    rows = Auction.objects.order_by('-created_at','-id')
    if mine: rows = rows.filter(owner=actor(request))
    else: rows = rows.filter(product__store__is_active=True, product__store__is_suspended=False, owner__is_active=True).filter(Q(credit_policy='SIMULATED')|Q(stock_reservation__published_at__isnull=False))
    # UUID cursor by existing creation timestamp, stable even when new auctions arrive.
    if before:
        cursor = rows.filter(pk=before).first()
        if not cursor: fail(ErrorCode.NOT_FOUND)
        rows = rows.filter(Q(created_at__lt=cursor.created_at) | Q(created_at=cursor.created_at,id__lt=cursor.id))
    ids = list(rows.values_list('id',flat=True)[:25])
    return dict(items=[detail(request,id) for id in ids[:24]], hasNextPage=len(ids)>24, endId=str(ids[23]) if len(ids)>24 else None)


def fingerprint(action, values):
    return hashlib.sha256(json.dumps([action,values],sort_keys=True,default=str).encode()).hexdigest()


def credit_terms_digest(auction, offer=None):
    """Bind acceptance to the published policy and, for SCO, the actual offer."""
    terms = [
        auction.pk, auction.terms, auction.currency, auction.credit_policy,
        auction.starting_price, auction.bid_increment, auction.buyer_fee,
        auction.guarantee_amount, auction.starts_at.isoformat(),
        auction.ends_at.isoformat(), auction.payment_hours,
    ]
    if auction.policy_version!='1.0.0':
        terms[4:8]=[format(Decimal(str(value)).normalize(),'f') for value in terms[4:8]]
        terms.extend([auction.policy_version, format(Decimal(str(auction.compensation_limit)).normalize(),'f'), 'SELLER', 'PLATFORM_BUYER_FEE'])
    if offer is not None:
        amounts=[format(Decimal(str(value)).normalize(),'f') for value in (offer.amount,offer.fee)] if auction.policy_version!='1.0.0' else [offer.amount,offer.fee]
        terms.extend([offer.pk, *amounts, offer.expires_at.isoformat()])
    return fingerprint('AUCTION_CREDIT_TERMS_V1', terms)


def configuration(values, allow_ended=False):
    """Validate terms only; callers must separately authorize actors and ownership."""
    try:
        currency = values['currency']
        if currency not in ('VND', 'USD', 'EUR'):
            fail(ErrorCode.VALIDATION_INVALID, 'currency')
        starts, ends = parse_datetime(values['starts_at']), parse_datetime(values['ends_at'])
        if (not starts or not ends or timezone.is_naive(starts) or timezone.is_naive(ends) or
            ends <= starts or (not allow_ended and ends <= timezone.now()) or
            ends - starts > timedelta(days=settings.EXPERIENCE['MARKETPLACE_AUCTION_MAX_DAYS'])):
            fail(ErrorCode.VALIDATION_INVALID, 'endsAt')
        title, terms, hours = values['title'].strip(), values['terms'].strip(), values['payment_hours']
        if not 1 <= len(title) <= 250 or not 1 <= len(terms) <= 10000 or type(hours) is not int or not 1 <= hours <= 168:
            fail(ErrorCode.VALIDATION_INVALID)
        return dict(title=title, terms=terms, currency=currency, starts_at=starts, ends_at=ends,
            starting_price=amount(values['starting_price'], currency, True),
            bid_increment=amount(values['bid_increment'], currency, True),
            buyer_fee=amount(values['buyer_fee'], currency), guarantee_amount=amount(values['guarantee_amount'], currency),
            payment_hours=hours)
    except (KeyError, AttributeError, TypeError, ValueError):
        fail(ErrorCode.VALIDATION_INVALID)


def public_snapshot(product):
    """Read anonymous catalog display fields; never reserve inventory or create consent."""
    snapshot = CatalogQuery.resolve_product(None, None, product.saleor_id)
    if not snapshot:
        fail(ErrorCode.NOT_FOUND)
    def get(obj, key, default=None):
        return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)
    return dict(id=product.saleor_id, name=product.name, thumbnailUrl=get(snapshot, 'thumbnail_url'),
        media=[dict(url=get(m, 'url'), alt=get(m, 'alt', '')) for m in get(snapshot, 'media', []) or []],
        storeName=product.store.name)


@transaction.atomic
def create(request, product_id, input, client_reference, simulation_accepted):
    gate()
    user = actor(request)
    # Lock owner before product to serialize nonce replay even across different products.
    user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    actor(request)
    if not user.is_active: fail(ErrorCode.AUTH_REQUIRED)
    digest = fingerprint('CREATE', [product_id,input,simulation_accepted])
    old = Event.objects.filter(actor=user,client_reference=client_reference).first()
    if old:
        if old.digest != digest: fail()
        return detail(request,old.auction_id)
    if user.role not in ('SELLER','ADMIN'): fail(ErrorCode.AUTH_FORBIDDEN)
    if not simulation_accepted: fail(ErrorCode.VALIDATION_REQUIRED, 'simulationAccepted')
    product = ManagedProduct.objects.select_for_update(of=('self',)).select_related('store').filter(pk=product_id, store__owner=user).first()
    if not product or not product.store.is_active or product.store.is_suspended or product.sync_status != 'READY': fail(ErrorCode.NOT_FOUND)
    for old_row in Auction.objects.select_for_update().filter(product=product).exclude(status__in=['PAID_SIMULATED','UNSOLD','ORDERED']):
        advance(old_row)
        if old_row.status not in ('PAID_SIMULATED','UNSOLD','ORDERED'): fail()
    values = configuration(input)
    if product.expected_currency and values['currency'] != product.expected_currency:
        fail(ErrorCode.VALIDATION_INVALID, 'currency')
    row = Auction.objects.create(owner=user, product=product, product_snapshot=public_snapshot(product), **values)
    Event.objects.create(auction=row,actor=user,client_reference=client_reference,digest=digest,action='CREATE')
    auction_changed(row,'CREATED',user.pk)
    return view(row,user)


def dispute_payment(row, offer, reason, now):
    """Open a private review on an outstanding, owner-bound credit obligation."""
    if not credit_policy.uses_credit(row):
        fail(ErrorCode.VALIDATION_INVALID, 'action')
    if row.status != 'AWAITING_PAYMENT' or offer.status != 'PAYMENT_DUE' or offer.payment_disputed_at is not None:
        fail()
    if reason not in ('ITEM_MISMATCH', 'SELLER_ISSUE', 'AUCTION_ISSUE', 'PAYMENT_ISSUE', 'OTHER'):
        fail(ErrorCode.VALIDATION_INVALID, 'reason')
    offer.payment_disputed_at = now
    offer.payment_dispute_reason = reason
    offer.review_required_at = offer.review_required_at or now
    offer.save(update_fields=['payment_disputed_at', 'payment_dispute_reason', 'review_required_at'])
    binding=MarketplaceOrderBinding.objects.filter(offer=offer,active=True).select_related('placement').first()
    if binding:
        from apps.commerce.wallet_payments import pause_for_complaint
        pause_for_complaint(binding.placement,offer.buyer,offer,case_kind="AUCTION_OFFER")
    offer_changed(offer, 'PAYMENT_DISPUTED')


@transaction.atomic
def command(request, id, action, expected_revision, client_reference, simulation_accepted, value=None, offer_id=None, terms_accepted=False, guarantee_accepted=False, reason='', terms_digest=None):
    user=actor(request)
    # NO KEY UPDATE serializes actor nonces while permitting FK KEY SHARE checks.
    # Lock only the auction, never joined owner/store rows (which could invert lock order).
    user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    actor(request)
    if not user.is_active: fail(ErrorCode.AUTH_REQUIRED)
    if action=='DISPUTE_PAYMENT':
        binding=MarketplaceOrderBinding.objects.filter(offer_id=offer_id,offer__buyer=user,offer__auction_id=id,active=True).first()
        if binding:
            from apps.commerce.models import OrderPlacement
            OrderPlacement.objects.select_for_update().get(pk=binding.placement_id)
    row=Auction.objects.select_for_update(of=('self',)).select_related('product__store','owner').filter(pk=id).first()
    if not row: fail(ErrorCode.NOT_FOUND)
    if not credit_policy.uses_credit(row) or action in ('BID','REGISTER_LIMIT','INVITE_SCO','ACCEPT_SCO','PAY_SIMULATED'):gate()
    values = [str(id), expected_revision, simulation_accepted, value,
              str(offer_id) if offer_id else None, terms_accepted, guarantee_accepted, reason]
    if terms_digest is not None:
        values.append(terms_digest)
    digest = fingerprint(action, values)
    old=Event.objects.filter(actor=user,client_reference=client_reference).first()
    if old:
        if old.digest!=digest: fail()
        if action != 'DISPUTE_PAYMENT' and not credit_policy.uses_credit(row):
            advance(row)
        return view(row,user)
    if action in ('DISPUTE_PAYMENT', 'ACCEPT_SCO', 'DECLINE_SCO', 'PAY_SIMULATED'):
        offer = row.offers.select_for_update().filter(pk=offer_id, buyer=user).first()
        if offer is None:
            fail(ErrorCode.NOT_FOUND, 'offerId')
    if action != 'DISPUTE_PAYMENT':
        if not credit_policy.uses_credit(row) and not simulation_accepted:
            fail(ErrorCode.VALIDATION_REQUIRED, 'simulationAccepted')
        advance(row)
    if row.revision!=expected_revision: fail(ErrorCode.CONFLICT,'expectedRevision')
    if action not in ('DISPUTE_PAYMENT','DECLINE_SCO','CLOSE_UNSOLD') and not eligible(row): fail(ErrorCode.AUTH_FORBIDDEN)
    if credit_policy.uses_credit(row) and action in ('BID', 'REGISTER_LIMIT', 'ACCEPT_SCO'):
        if terms_digest is None:
            fail(ErrorCode.VALIDATION_REQUIRED, 'termsDigest')
        if terms_digest != credit_terms_digest(row, offer if action == 'ACCEPT_SCO' else None):
            fail(ErrorCode.CONFLICT, 'termsDigest')
    if credit_policy.uses_credit(row) and action in ('BID','REGISTER_LIMIT','ACCEPT_SCO','INVITE_SCO'):
        stock.require_held(row)
    now=timezone.now()
    owner=row.owner_id==user.pk
    if action=='DISPUTE_PAYMENT':
        dispute_payment(row, offer, reason, now)
    elif action=='REGISTER_LIMIT':
        if owner: fail(ErrorCode.AUTH_FORBIDDEN)
        if row.status != 'OPEN' or now >= row.ends_at: fail()
        if not terms_accepted or not guarantee_accepted: fail(ErrorCode.VALIDATION_REQUIRED,'termsAccepted')
        credit_policy.register_limit(row, user.pk, amount(value, row.currency, True), client_reference)
    elif action=='BID':
        if owner: fail(ErrorCode.AUTH_FORBIDDEN)
        if row.status!='OPEN' or not row.starts_at <= now < row.ends_at: fail()
        if not terms_accepted or not guarantee_accepted: fail(ErrorCode.VALIDATION_REQUIRED,'termsAccepted')
        leader=row.bids.order_by('-amount', 'id').first()
        minimum=leader.amount+row.bid_increment if leader is not None else row.starting_price
        bid_amount=amount(value,row.currency,True)
        if bid_amount < minimum or (bid_amount-row.starting_price)%row.bid_increment: fail(ErrorCode.AUCTION_BID_INVALID,'value')
        if row.bids.count()>=10000: fail(ErrorCode.RATE_LIMITED)
        credit_policy.fund_bid(row, user.pk, bid_amount, leader.bidder_id if leader else None, client_reference)
        Bid.objects.create(auction=row,bidder=user,amount=bid_amount,guarantee_accepted=True)
    elif action=='RESOLVE_FAILURE':
        if credit_policy.uses_credit(row):
            fail(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
        if not owner: fail(ErrorCode.AUTH_FORBIDDEN)
        offer=row.offers.filter(status='PAYMENT_DUE').first()
        if row.status!='AWAITING_PAYMENT' or not offer or now < offer.expires_at or not 10 <= len(reason.strip()) <= 1000: fail()
        offer.status='FAILED'; offer.failure_reason=reason.strip(); offer.save(); offer_changed(offer)
        row.status='SCO_READY'
    elif action=='CLOSE_UNSOLD':
        if not owner: fail(ErrorCode.AUTH_FORBIDDEN)
        if row.status!='SCO_READY' and not (row.status=='OPEN' and not row.bids.exists()):fail()
        credit_policy.release_losers(row,None)
        row.status='UNSOLD'
        stock.request_release(row.pk)
    elif action=='INVITE_SCO':
        if not owner: fail(ErrorCode.AUTH_FORBIDDEN)
        if row.status!='SCO_READY': fail()
        excluded=row.offers.values_list('buyer_id',flat=True)
        bid=row.bids.exclude(bidder_id__in=excluded).filter(bidder__is_active=True).order_by('-amount','id').first()
        if not bid:
            row.status='UNSOLD'
            stock.request_release(row.pk)
        else:
            invitation=Offer.objects.create(auction=row,buyer=bid.bidder,bid=bid,kind='SCO',status='OFFERED',amount=bid.amount,fee=row.buyer_fee,expires_at=now+timedelta(hours=row.payment_hours))
            offer_changed(invitation)
            row.status='SCO_OFFERED'
    elif action in ('ACCEPT_SCO','DECLINE_SCO','PAY_SIMULATED'):
        if now >= offer.expires_at: fail()
        if action in ('ACCEPT_SCO','DECLINE_SCO'):
            if row.status!='SCO_OFFERED' or offer.status!='OFFERED': fail()
            if action=='ACCEPT_SCO':
                if not terms_accepted or not guarantee_accepted: fail(ErrorCode.VALIDATION_REQUIRED,'guaranteeAccepted')
                credit_policy.fund_offer(row, offer, client_reference)
                offer.status='PAYMENT_DUE'; offer.expires_at=now+timedelta(hours=row.payment_hours)
                row.status='AWAITING_PAYMENT'
            else:
                offer.status='DECLINED'; row.status='SCO_READY'
        else:
            if credit_policy.uses_credit(row):
                fail(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
            if row.status!='AWAITING_PAYMENT' or offer.status!='PAYMENT_DUE': fail()
            offer.status='PAID_SIMULATED'; offer.paid_at=now; row.status='PAID_SIMULATED'
        offer.save()
        offer_changed(offer)
    else: fail(ErrorCode.VALIDATION_INVALID,'action')
    row.revision+=1; row.save()
    Event.objects.create(auction=row,actor=user,client_reference=client_reference,digest=digest,action=action)
    if action != 'DISPUTE_PAYMENT':
        auction_changed(row,action,user.pk)
    return view(row,user)


@transaction.atomic
def release_reviewed_offer(request, id, offer_id, expected_revision, client_reference, reason):
    """Close a reviewed local credit obligation without debiting either participant."""
    user = User.objects.select_for_update(no_key=True).get(pk=actor(request).pk)
    actor(request)
    if not user.is_active or user.role != 'ADMIN' or not user.has_perm('auctions.resolve_credit_offer'):
        fail(ErrorCode.AUTH_FORBIDDEN)
    row = Auction.objects.select_for_update().filter(pk=id).first()
    if row is None or not credit_policy.uses_credit(row):
        fail(ErrorCode.NOT_FOUND)
    offer = row.offers.select_for_update().filter(pk=offer_id).first()
    if offer is None:
        fail(ErrorCode.NOT_FOUND, 'offerId')
    if user.pk in (row.owner_id, offer.buyer_id):
        fail(ErrorCode.AUTH_FORBIDDEN)
    reason = reason.strip()
    if not 10 <= len(reason) <= 1000:
        fail(ErrorCode.VALIDATION_INVALID, 'reason')
    action = 'RELEASE_REVIEWED_OFFER'
    digest = fingerprint(action, [id, offer_id, expected_revision, reason])
    previous = Event.objects.filter(actor=user, client_reference=client_reference).first()
    if previous:
        if previous.digest != digest:
            fail(ErrorCode.CONFLICT, 'clientReference')
        return view(row, user)
    if row.revision != expected_revision:
        fail(ErrorCode.CONFLICT, 'expectedRevision')
    if row.status != 'AWAITING_PAYMENT' or offer.status != 'PAYMENT_DUE' or not offer.review_required_at:
        fail()
    if MarketplaceOrderBinding.objects.filter(offer=offer,active=True).exists():
        fail(ErrorCode.ORDER_OUTCOME_UNKNOWN)
    from .models import MarketplaceCheckoutPreparation
    if MarketplaceCheckoutPreparation.objects.filter(offer=offer,state__in=['SUBMITTING','UNKNOWN']).exists():
        fail(ErrorCode.ORDER_OUTCOME_UNKNOWN)
    if row.policy_version!='1.0.0':
        fail(ErrorCode.VALIDATION_REQUIRED,'evidenceIds')
    set_hold(row.pk, offer.buyer_id, 0, uuid4())
    offer.status = 'FAILED'
    offer.failure_reason = reason
    offer.save(update_fields=['status', 'failure_reason'])
    row.status = 'SCO_READY'
    row.revision += 1
    row.save(update_fields=['status', 'revision'])
    Event.objects.create(auction=row, actor=user, client_reference=client_reference, digest=digest, action=action)
    offer_changed(offer, 'REVIEW_RELEASED')
    return view(row, user)
