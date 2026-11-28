# SPDX-License-Identifier: AGPL-3.0-only
"""Fictional provenance, permission boundaries and preservation across setup runs."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.auctions import marketplace
from apps.auctions.models import MarketplaceAuctionEvent, MarketplaceBid, MarketplaceOffer
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError
from apps.grading import services as grading
from apps.grading.models import ServicePackage, PackageRevision
from .accounts import seed_accounts
from .models import Persona, CatalogImport, GradingFixture, AuctionFixture, WalletEntry
from .showcase import seed_showcase, package_values, PACKAGES


@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ShowcaseTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 12, 8, tzinfo=dt_timezone.utc)
        self.enterContext(patch('apps.fuzcake.showcase.timezone.now', return_value=self.now))
        self.enterContext(override_settings(EXPERIENCE={**settings.EXPERIENCE, 'MARKETPLACE_AUCTION_MAX_DAYS': 730}))
        policy = deepcopy(settings.POLICY)
        policy['grading_guide']['enabled'] = True
        policy['marketplace_auctions']['enabled'] = True
        self.enterContext(override_settings(POLICY=policy))
        seed_accounts({'CUSTOMER': 'Customer-password-537!', 'SELLER': 'Seller-password-629!', 'ADMIN': 'Admin-password-918!'})
        self.admin = Persona.objects.get(index=200).user
        for index in range(161, 166):
            owner = Persona.objects.get(index=index).user
            product = ManagedProduct.objects.create(store=owner.store, saleor_id='native-'+str(index), variant_id='variant-'+str(index),
                name='Collection card '+str(index), slug='showcase-'+str(index), sku='SHOWCASE-'+str(index), price=500000,
                expected_currency='VND', product_type_id='type', desired_published=True, sync_status='READY', created_by=owner, updated_by=owner)
            CatalogImport.objects.create(source_id=50000+index, product=product, source_digest='0'*64, ready=True)
        self.catalog = self.enterContext(patch.object(marketplace.CatalogQuery, 'resolve_product', return_value={'thumbnail_url': '/card.jpg', 'media': []}))

    def test_offers_dates_provenance_without_participation_or_consent(self):
        self.assertEqual(seed_showcase(), {'packages': 8, 'auctions': 5, 'endedAuctions': 0})
        self.assertEqual(PackageRevision.objects.count(), 8)
        self.assertEqual(set(ServicePackage.objects.values_list('organization', flat=True)), {'PSA', 'Beckett', 'CGC', 'SGC'})
        self.assertTrue(all('not an official provider quote' in p.source_note for p in ServicePackage.objects.all()))
        for fixture in AuctionFixture.objects.select_related('auction__owner').order_by('slot'):
            auction = fixture.auction
            self.assertEqual(auction.owner.persona.index, 160+fixture.slot)
            self.assertEqual(auction.ends_at, datetime(2027, 12, 31, 11+fixture.slot, tzinfo=dt_timezone.utc))
            self.assertEqual(auction.starts_at, self.now-timedelta(minutes=1))
            self.assertEqual(auction.status, 'OPEN')
            self.assertTrue(marketplace.view(auction)['isFuzcakeData'])
        self.assertEqual(MarketplaceAuctionEvent.objects.filter(actor=self.admin, action='FUZCAKE_CREATE').count(), 5)
        self.assertEqual(MarketplaceBid.objects.count(), 0)
        self.assertEqual(MarketplaceOffer.objects.count(), 0)
        self.assertFalse(User.objects.filter(terms_accepted_at__isnull=False).exists())
        self.assertFalse(User.objects.filter(email_verified=True).exists())
        self.assertEqual(WalletEntry.objects.count(), 200)

    def test_rerun_preserves_edited_expired_offers_dates_and_bids(self):
        seed_showcase()
        package = GradingFixture.objects.first().package
        values = {field: getattr(package, field) for field in grading.FIELDS}
        values.update(published=False, fee_per_card='888000')
        grading.save(SimpleNamespace(user=self.admin), package.code, package.revision, values)
        original_valid_until = package.valid_until
        auction = AuctionFixture.objects.get(slot=1).auction
        auction.title = 'Owner edited title'; auction.ends_at += timedelta(hours=2); auction.save()
        buyer = Persona.objects.get(index=1).user
        MarketplaceBid.objects.create(auction=auction, bidder=buyer, amount=510000)
        count = self.catalog.call_count
        policy = deepcopy(settings.POLICY); policy['grading_guide']['max_cards'] = 5
        with override_settings(POLICY=policy, EXPERIENCE={**settings.EXPERIENCE, 'MARKETPLACE_AUCTION_MAX_DAYS': 30}), patch('apps.fuzcake.showcase.timezone.now', return_value=datetime(2028, 1, 3, tzinfo=dt_timezone.utc)):
            seed_showcase()
        package.refresh_from_db(); auction.refresh_from_db()
        self.assertFalse(package.published); self.assertEqual(package.fee_per_card, 888000)
        self.assertEqual(package.valid_until, original_valid_until)
        self.assertEqual(auction.title, 'Owner edited title')
        self.assertEqual(auction.ends_at, datetime(2027, 12, 31, 14, tzinfo=dt_timezone.utc))
        self.assertEqual(MarketplaceBid.objects.count(), 1)
        self.assertEqual(PackageRevision.objects.count(), 9)
        self.assertEqual(self.catalog.call_count, count)

    def test_missing_catalog_and_foreign_code_are_not_adopted(self):
        CatalogImport.objects.filter(product__store__owner__persona__index=165).delete()
        with self.assertRaises(CommandError): seed_showcase()
        self.assertEqual(GradingFixture.objects.count(), 0); self.assertEqual(AuctionFixture.objects.count(), 0)
        grading.save(SimpleNamespace(user=self.admin), 'fuzcake-psa-value', 0, package_values(PACKAGES[0], self.now))
        with self.assertRaisesRegex(CommandError, 'belongs'): seed_showcase()
        self.assertEqual(ServicePackage.objects.count(), 1)
        self.assertEqual(GradingFixture.objects.count(), 0)

    def test_expired_fixed_schedule_and_disabled_mode(self):
        with patch('apps.fuzcake.showcase.timezone.now', return_value=datetime(2028, 1, 3, tzinfo=dt_timezone.utc)):
            result = seed_showcase()
        self.assertEqual(result['endedAuctions'], 5)
        self.assertEqual(AuctionFixture.objects.filter(auction__status='UNSOLD').count(), 5)
        self.assertTrue(all(f.auction.ends_at.year == 2027 for f in AuctionFixture.objects.select_related('auction')))
        with override_settings(FUZCAKE_ENABLED=False), self.assertRaises(CommandError): seed_showcase()

    def test_missing_permission_or_inactive_seller_does_not_promote_or_create(self):
        self.admin.is_superuser = False; self.admin.save()
        with self.assertRaises(DomainError): seed_showcase()
        self.assertEqual(GradingFixture.objects.count(), 0)
        self.admin.is_superuser = True; self.admin.save()
        owner = Persona.objects.get(index=161).user
        owner.is_active = False; owner.save()
        with self.assertRaises(CommandError): seed_showcase()
        self.assertFalse(User.objects.get(pk=owner.pk).is_active)
        self.assertEqual(AuctionFixture.objects.count(), 0)
