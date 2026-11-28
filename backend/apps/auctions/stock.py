# SPDX-License-Identifier: AGPL-3.0-only
"""Native inventory intents for credit auctions, with no provider writes in reads."""
import base64
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.catalog.management import scoped_product
from apps.core.errors import DomainError, ErrorCode
from apps.notifications.auction_events import auction_changed
from . import stock_provider
from .models import MarketplaceAuction as Auction, MarketplaceAuctionEvent as Event, MarketplaceStockReservation as Lease


def checkout_id(reference):
    """Encode only a server-generated reservation UUID as a native checkout capability."""
    return base64.b64encode(('Checkout:' + str(reference)).encode()).decode()


def owned(request, auction_id):
    """Require the current owner before returning a private reservation intent."""
    from .marketplace import actor
    user = actor(request)
    row = Lease.objects.select_related('auction').filter(auction_id=auction_id).first()
    if row is None or row.auction.owner_id != user.pk:
        raise DomainError(ErrorCode.NOT_FOUND)
    return row


def business_deadline(auction):
    """Return the current auction or offer deadline without treating it as stock expiry."""
    if auction.status=='OPEN':return auction.ends_at
    offer=auction.offers.filter(status__in=['PAYMENT_DUE','OFFERED']).order_by('-created_at').first()
    return offer.expires_at if offer else None


def projection(row):
    """Project recorded stock state and its observation time without native capabilities."""
    deadline=business_deadline(row.auction)
    return dict(businessDeadline=deadline.isoformat() if deadline else None,auctionId=str(row.auction_id), state=row.state, failureCode=row.failure_code or None,
                observedAt=row.observed_at.isoformat() if row.observed_at else None, stocks=row.snapshot.get('stocks') if row.observed_at and row.snapshot.get('state')==row.state else None)


def validate(row, result):
    """Reject native proof with the wrong identity, currency, quantity or reservation state."""
    if not isinstance(result, dict) or result.get('state') not in ('HELD', 'RELEASED', 'MISSING', 'CONVERTED', 'REVIEW_REQUIRED'):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    if result['state'] == 'HELD':
        if (result.get('checkoutId') != checkout_id(row.reference)
                or result.get('channel') != row.channel_slug or result.get('variantId') != row.variant_id
                or result.get('currency') != row.auction.currency
                or result.get('inventoryReserved') is not True):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        stocks = result.get('stocks')
        if not isinstance(stocks, list) or not stocks or len(stocks) > 100:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        if (any(not isinstance(item, dict) or type(item.get('quantity')) is not int or item['quantity']<0 for item in stocks)
                or sum(item['quantity'] for item in stocks) != 1):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return result


def observe(identity, result):
    """Persist only proof matching this server-bound reference."""
    with transaction.atomic():
        auction_id,owner_id=Lease.objects.values_list('auction_id','auction__owner_id').get(pk=identity)
        User.objects.select_for_update(no_key=True).get(pk=owner_id)
        Auction.objects.select_for_update().get(pk=auction_id)
        row = Lease.objects.select_for_update().select_related('auction').get(pk=identity)
        validate(row, result)
        if row.state in ('RELEASED','CONVERTED') and result['state']!=row.state:
            return row
        row.snapshot = result
        row.observed_at = timezone.now()
        row.failure_code = ''
        if result['state'] == 'HELD' and not row.release_requested:
            row.state = 'HELD'
            row.checkout_id = checkout_id(row.reference)
            if row.published_at is None:
                # Owner/product changes require a new publish intent. The native
                # quantity stays reserved until the explicit cancellation completes.
                product = row.auction.product
                if (not settings.POLICY['marketplace_auctions']['enabled'] or not settings.FUZCAKE_ENABLED
                        or not product.store.is_active or product.store.is_suspended
                        or not row.auction.owner.is_active or row.auction.owner.role not in ('SELLER','ADMIN') or product.sync_status != 'READY'):
                    row.release_requested = True
                    row.state = 'RELEASING'
                else:
                    row.published_at = timezone.now()
                    auction = row.auction
                    auction.status = 'OPEN'
                    auction.revision += 1
                    auction.save(update_fields=['status', 'revision'])
                    auction_changed(auction, 'CREATED', auction.owner_id)
        elif result['state'] == 'RELEASED' and row.release_requested:
            row.state = 'RELEASED'
            Auction.objects.filter(pk=row.auction_id, status='RESERVING').update(status='UNSOLD')
        elif result['state'] == 'CONVERTED':
            # Financial/order proof is handled by the order binding, not by a
            # stock response which happens to contain an order ID.
            row.state = 'CONVERTED'
        else:
            row.state = 'REVIEW_REQUIRED' if not row.release_requested else 'RELEASING'
        row.save()
        return row


def publish(request, product_id, input, credit_policy, expected_revision, client_reference, accepted_terms, compensation_limit="0"):
    """Authorize seller consent and revision, commit an intent, then reserve one native unit."""
    from .marketplace import configuration, fingerprint, public_snapshot, actor, gate
    gate()
    user = actor(request)
    if not settings.FUZCAKE_ENABLED:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if accepted_terms is not True:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'acceptedTerms')
    if credit_policy not in ('PARTICIPATION', 'BID_TOTAL', 'PREFUNDED_LIMIT'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'creditPolicy')
    if not isinstance(client_reference, uuid.UUID):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference')
    from .credit_holds import credit_amount
    compensation_limit=credit_amount(compensation_limit)
    digest = fingerprint('PUBLISH_CREDIT', [product_id, input, credit_policy, expected_revision, accepted_terms, compensation_limit])
    with transaction.atomic(durable=True):
        user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
        actor(request)
        if not user.is_active:
            raise DomainError(ErrorCode.AUTH_REQUIRED)
        previous = Event.objects.filter(actor=user, client_reference=client_reference).first()
        if previous:
            if previous.digest != digest:
                raise DomainError(ErrorCode.CONFLICT, 'clientReference')
            return projection(Lease.objects.get(auction_id=previous.auction_id))
        from apps.fuzcake.models import Persona,Wallet
        if not Persona.objects.filter(user=user).exists() or not Wallet.objects.filter(user=user).exists():
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        product = scoped_product(user, product_id, lock=True)
        if product.store.owner_id != user.pk or not product.store.is_active or product.store.is_suspended:
            raise DomainError(ErrorCode.NOT_FOUND)
        values = configuration(dict(input))
        if (product.revision != expected_revision or product.sync_status != 'READY'
                or not product.variant_id or not product.saleor_id or not product.desired_published):
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        maximum=values['guarantee_amount'] if credit_policy=='PARTICIPATION' else values['starting_price']+values['buyer_fee']
        if compensation_limit>maximum:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'compensationLimit')
        if values['currency'] != 'VND' or product.expected_currency not in ('', 'VND'):
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'currency')
        if Auction.objects.filter(product=product).exclude(status__in=['UNSOLD', 'PAID_SIMULATED', 'ORDERED']).exists():
            raise DomainError(ErrorCode.CONFLICT, 'productId')
        snapshot = public_snapshot(product)
        readiness=stock_provider.call('READ',uuid.uuid4())
        if readiness.get('reservationEnabled') is not True:
            raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED,'inventory')
        auction = Auction.objects.create(owner=user, product=product, product_snapshot=snapshot,
                                          status='RESERVING', credit_policy=credit_policy, compensation_limit=compensation_limit,policy_version='2.0.0',**values)
        row = Lease.objects.create(auction=auction, channel_slug=settings.SALEOR_CHANNEL, variant_id=product.variant_id)
        Event.objects.create(auction=auction, actor=user, client_reference=client_reference,
                             digest=digest, action='PUBLISH_CREDIT')
    try:
        result = stock_provider.call('RESERVE', row.reference, channel=row.channel_slug, variantId=row.variant_id)
        row = observe(row.pk, result)
    except DomainError as error:
        Lease.objects.filter(pk=row.pk,state__in=['SUBMITTING','UNKNOWN','REVIEW_REQUIRED']).update(state='UNKNOWN', failure_code=error.code.value)
        row.refresh_from_db()
        # A definite provider rejection still needs a cancellation tombstone
        # before the application can discharge a potentially delayed request.
        if error.code == ErrorCode.STOCK_INSUFFICIENT and row.published_at is None and row.state not in ('RELEASED','CONVERTED'):
            request_release(row.auction_id)
            reconcile_row(row.pk)
        row.refresh_from_db()
    actor(request)
    return projection(row)


def request_release(auction_id):
    """Mark a discharged auction for native release; the caller owns the auction transition."""
    Lease.objects.filter(auction_id=auction_id).exclude(state__in=['RELEASED', 'CONVERTED']).update(
        release_requested=True, state='RELEASING',
    )


def reconcile_row(identity):
    """Read the bound native result or continue an authorized release without releasing live credit."""
    row = Lease.objects.select_related('auction').get(pk=identity)
    Lease.objects.filter(pk=identity).update(last_attempt_at=timezone.now())
    try:
        if row.release_requested:
            from .models import AuctionCreditHold, MarketplaceOrderBinding
            if (AuctionCreditHold.objects.filter(auction_id=row.auction_id, amount__gt=0).exists()
                    or MarketplaceOrderBinding.objects.filter(offer__auction_id=row.auction_id, active=True).exists()):
                Lease.objects.filter(pk=row.pk).update(state='REVIEW_REQUIRED')
                return
            result = stock_provider.call('RELEASE', row.reference, channel=row.channel_slug, variantId=row.variant_id)
        else:
            result = stock_provider.call('READ', row.reference)
        observe(row.pk, result)
    except DomainError as error:
        Lease.objects.filter(pk=row.pk).update(failure_code=error.code.value)


def reconcile(request, id, cancel=False):
    """Let the owner refresh an intent or cancel an unpublished reservation safely."""
    row = owned(request, id)
    if cancel:
        with transaction.atomic():
            auction = Auction.objects.select_for_update().get(pk=id)
            if row.published_at is not None or (auction.status!='RESERVING' and not (auction.status=='UNSOLD' and row.release_requested)):
                raise DomainError(ErrorCode.CONFLICT)
            request_release(id)
    reconcile_row(row.pk)
    row.refresh_from_db()
    owned(request,id)
    return projection(row)


def require_held(auction):
    """Require fresh native proof before accepting a new credit obligation."""
    row = Lease.objects.filter(auction=auction, state='HELD', release_requested=False).first()
    if row is None:
        raise DomainError(ErrorCode.CONFLICT, 'inventory')
    if row.checkout_id!=checkout_id(row.reference):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    result = validate(row, stock_provider.call('READ', row.reference))
    if result['state'] != 'HELD' or result.get('reservationEnabled') is not True:
        raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED, 'inventory')
    return row


def ensure_reservation_settings():
    """Existing ordinary orders must also honor the native reservation setting."""
    row = Lease.objects.exclude(state__in=['RELEASED', 'CONVERTED']).first()
    if row is not None:
        result = stock_provider.call('READ', row.reference)
        if result.get('reservationEnabled') is not True:
            raise DomainError(ErrorCode.ORDER_INTEGRATION_UNREADY)


def maintain():
    """Rotate bounded native observations and releases so blocked intents cannot starve later rows."""
    rows = Lease.objects.exclude(state__in=['RELEASED', 'CONVERTED'])
    for identity in rows.order_by(F('last_attempt_at').asc(nulls_first=True),'pk').values_list('pk', flat=True)[:settings.POLICY['marketplace_auctions']['batch_size']]:
        reconcile_row(identity)
