# SPDX-License-Identifier: AGPL-3.0-only
"""Operator-created fictional grading offers and fixed-schedule auction examples."""
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from apps.accounts.models import User
from apps.auctions import marketplace
from apps.auctions.models import MarketplaceAuction, MarketplaceAuctionEvent
from apps.catalog.models import ManagedProduct
from apps.core.builtin_dataset import dataset_lock
from apps.grading import services as grading
from apps.grading.models import ServicePackage
from .models import Persona, CatalogImport, GradingFixture, AuctionFixture

NAMESPACE = uuid.UUID('676c1bea-dc5e-4b19-9860-e4b93b123fc6')
PACKAGES = (
    ('psa-value', 'PSA', 'Value', '650000', 20, 45, 1),
    ('psa-regular', 'PSA', 'Regular', '1800000', 10, 20, 1),
    ('bgs-base', 'Beckett', 'Base', '700000', 30, 60, 1),
    ('bgs-standard', 'Beckett', 'Standard', '1500000', 10, 20, 1),
    ('cgc-bulk', 'CGC', 'Bulk', '350000', 20, 40, 10),
    ('cgc-standard', 'CGC', 'Standard', '900000', 10, 20, 1),
    ('sgc-standard', 'SGC', 'Standard', '600000', 10, 20, 1),
    ('sgc-express', 'SGC', 'Express', '1600000', 3, 7, 1),
)
OPEN_AUCTIONS = ('OPEN', 'AWAITING_PAYMENT', 'SCO_READY', 'SCO_OFFERED')


def package_values(row, now):
    key, organization, name, fee, minimum_days, maximum_days, minimum_cards = row
    return dict(organization=organization, name=name + ' · Fuzcake example',
        description='A fictional service offer for comparing grading choices in Fuzcake. No cards have been received or graded.',
        currency='VND', fee_per_card=fee, handling_fee='100000', minimum_cards=minimum_cards,
        maximum_declared_value=None, business_days_min=minimum_days, business_days_max=maximum_days,
        timeline_note='Example working-day estimate after acceptance. Transit and provider delays may add time.',
        delay_notice='Contact the service team for an updated estimate if your submission is delayed.',
        included_fees='The example grading charge and platform handling shown here.',
        excluded_fees='Shipping, insurance, taxes and any charges confirmed separately before you proceed.',
        source_note='Fuzcake fictional platform offer. Organization names identify commonly used grading services. These prices and timelines are example data, not an official provider quote. Check current terms before sending cards.',
        valid_from=now, valid_until=now + timedelta(days=min(90, settings.POLICY['grading_guide']['max_validity_days'])), published=True)


def auction_values(product, slot, now):
    # 19:00 through 23:00 UTC+07:00; never roll the deadline into a later year.
    ends = datetime(2027, 12, 31, 11 + slot, tzinfo=dt_timezone.utc)
    starts = now - timedelta(minutes=1) if now < ends else ends - timedelta(days=7)
    return marketplace.configuration(dict(title=product.name + ' · Fuzcake auction',
        terms='A fictional Fuzcake auction. Payment is due after the auction ends. Second-chance offers are optional and use the invited buyer\'s own bid. Payments are simulated; no real money is collected. Wallet payments are not available yet.',
        currency='VND', starting_price=str(product.price), bid_increment='10000', buyer_fee='0',
        guarantee_amount='0', starts_at=starts.isoformat(), ends_at=ends.isoformat(), payment_hours=24), allow_ended=True)


def seed_showcase():
    """Preserve bound examples and all later edits; never invent participation.

    Local state and provenance commit together. Public native reads create no
    custody, seller consent, bids, guarantees, receipts or payments.
    """
    if not settings.FUZCAKE_ENABLED:
        raise CommandError('Fuzcake data is disabled in this deployment.')
    with dataset_lock(), transaction.atomic():
        personas = {p.index: p.user for p in Persona.objects.select_related('user').filter(index__in=[161, 162, 163, 164, 165, 200])}
        if set(personas) != {161, 162, 163, 164, 165, 200}:
            raise CommandError('Prepare the fuzcake administrator and five seller accounts first.')
        locked = {u.pk: u for u in User.objects.select_for_update().filter(pk__in=[u.pk for u in personas.values()]).order_by('pk')}
        admin = locked[personas[200].pk]
        if not admin.is_active or admin.role != 'ADMIN':
            raise CommandError('The fuzcake administrator is unavailable. No account was reactivated or promoted.')
        request = SimpleNamespace(user=admin)
        grading.administrator(request)
        marketplace.gate()
        now = timezone.now()
        for row in PACKAGES:
            key = 'fuzcake-' + row[0]
            if GradingFixture.objects.filter(key=key).exists():
                continue
            if ServicePackage.objects.filter(code=key).exists():
                raise CommandError('A grading package code belongs to an existing offer; no package was adopted.')
            grading.validate(package_values(row, now))
        planned = []
        for slot in range(1, 6):
            if AuctionFixture.objects.filter(slot=slot).exists():
                continue
            owner = locked[personas[160 + slot].pk]
            if not owner.is_active or owner.role != 'SELLER':
                raise CommandError('A fixture seller is unavailable; no role or status was changed.')
            busy = MarketplaceAuction.objects.filter(status__in=OPEN_AUCTIONS).values('product_id')
            entry = (CatalogImport.objects.select_related('product__store__owner')
                .filter(ready=True, product__store__owner=owner, product__store__is_active=True,
                        product__store__is_suspended=False, product__sync_status='READY', product__desired_published=True,
                        product__expected_currency='VND').filter(Q(inventory_plan={}) | Q(inventory_plan__quantity__gt=0))
                .exclude(product_id__in=busy).order_by('source_id').first())
            if entry is None:
                raise CommandError('Each of the five fixture sellers needs an available imported VND product. Complete the catalog import first.')
            product = entry.product
            reference = uuid.uuid5(NAMESPACE, 'auction:' + str(slot))
            if MarketplaceAuctionEvent.objects.filter(actor=admin, client_reference=reference).exists():
                raise CommandError('A fixture auction reference is already in use without its binding. Review it before continuing.')
            planned.append((slot, owner, product, reference, auction_values(product, slot, now), marketplace.public_snapshot(product)))
        for row in PACKAGES:
            key = 'fuzcake-' + row[0]
            if GradingFixture.objects.filter(key=key).exists():
                continue
            saved, _ = grading.save(request, key, 0, package_values(row, now))
            GradingFixture.objects.create(key=key, package=ServicePackage.objects.get(code=saved['code']))
        for slot, owner, product, reference, values, snapshot in planned:
            # Normal auction writers also lock the owner before the product.
            current = ManagedProduct.objects.select_for_update(of=('self',)).select_related('store').get(pk=product.pk)
            if (current.revision != product.revision or current.store.owner_id != owner.pk or
                current.sync_status != 'READY' or not current.desired_published or
                not current.store.is_active or current.store.is_suspended):
                raise CommandError('A fixture product changed during preparation. No stale auction was created.')
            auction = MarketplaceAuction.objects.create(owner=owner, product=current, product_snapshot=snapshot,
                status='UNSOLD' if now >= values['ends_at'] else 'OPEN', **values)
            MarketplaceAuctionEvent.objects.create(auction=auction, actor=admin, client_reference=reference,
                digest=marketplace.fingerprint('FUZCAKE_CREATE', [slot, str(current.pk), values]), action='FUZCAKE_CREATE')
            AuctionFixture.objects.create(slot=slot, auction=auction)
            marketplace.auction_changed(auction, 'CREATED', admin.pk)
    return {'packages': GradingFixture.objects.count(), 'auctions': AuctionFixture.objects.count(),
            'endedAuctions': AuctionFixture.objects.filter(auction__ends_at__lte=now).count()}
