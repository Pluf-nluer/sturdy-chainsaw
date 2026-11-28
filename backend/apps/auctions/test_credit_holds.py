# SPDX-License-Identifier: AGPL-3.0-only
"""Auction holds must coexist with other obligations in the same wallet."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Persona, Wallet, WalletEntry
from apps.stores.models import Store

from .credit_holds import set_hold
from .models import AuctionCreditHold, AuctionCreditHoldEvent, MarketplaceAuction


def fixture():
    seller = User.objects.create_user('credit_seller', 'seller@example.test', 'isolated-test-secret',
                                      display_name='Seller', role='SELLER')
    buyer = User.objects.create_user('credit_buyer', 'buyer@example.test', 'isolated-test-secret',
                                     display_name='Buyer')
    store = Store.objects.create(owner=seller, name='Credit Shop', slug='credit-shop')
    Persona.objects.create(index=1, user=buyer)
    wallet = Wallet.objects.create(user=buyer, balance=200, held_balance=30)
    now = timezone.now()
    auctions = []
    for index in range(2):
        product = ManagedProduct.objects.create(
            store=store, name='Card', slug=f'credit-card-{index}', sku=f'credit-card-{index}',
            product_type_id='type', price=100, created_by=seller, updated_by=seller,
        )
        auctions.append(MarketplaceAuction.objects.create(
            owner=seller, product=product, title='Credit auction', terms='Credit tests only.',
            currency='VND', starting_price=100, bid_increment=10, starts_at=now,
            ends_at=now + timedelta(hours=1),
        ))
    return wallet, auctions


@override_settings(FUZCAKE_ENABLED=True)
class AuctionCreditTests(TestCase):
    def setUp(self):
        self.wallet, self.auctions = fixture()

    def hold(self, value, reference=None, index=0):
        return set_hold(self.auctions[index].pk, self.wallet.user_id, value, reference or uuid4())

    def test_adjust_and_release_preserve_other_holds_and_balance(self):
        first, recorded = self.hold(80)
        self.assertTrue(recorded)
        second, _ = self.hold(120)
        self.assertEqual((first.amount, second.previous_amount, second.wallet_held), (80, 80, 150))
        self.hold(50, index=1)
        released, _ = self.hold(0)
        self.wallet.refresh_from_db()
        self.assertEqual((released.amount, self.wallet.balance, self.wallet.held_balance), (0, 200, 80))
        self.assertFalse(WalletEntry.objects.exists())

    def test_insufficient_credit_preserves_previous_state(self):
        self.hold(100)
        with self.assertRaises(DomainError) as error:
            self.hold(71, index=1)
        self.assertEqual(error.exception.code, ErrorCode.WALLET_INSUFFICIENT_FUNDS)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 130)
        self.assertEqual(AuctionCreditHold.objects.count(), 1)
        self.assertEqual(AuctionCreditHoldEvent.objects.count(), 1)

    def test_replay_returns_original_event_without_restoring_a_release(self):
        reference = uuid4()
        original, _ = self.hold(90, reference)
        self.hold(0)
        replay, recorded = self.hold(90, reference)
        self.assertFalse(recorded)
        self.assertEqual(replay.pk, original.pk)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 30)
        for amount, index in ((91, 0), (90, 1)):
            with self.subTest(index=index), self.assertRaises(DomainError) as error:
                self.hold(amount, reference, index)
            self.assertEqual(error.exception.code, ErrorCode.CONFLICT)

    def test_reject_fractional_and_non_fuzcake_operations(self):
        with self.assertRaises(DomainError) as malformed:
            self.hold('12.5')
        self.assertEqual(malformed.exception.code, ErrorCode.VALIDATION_INVALID)
        with self.settings(FUZCAKE_ENABLED=False), self.assertRaises(DomainError) as disabled:
            self.hold(10)
        self.assertEqual(disabled.exception.code, ErrorCode.FEATURE_DISABLED)
        self.assertFalse(AuctionCreditHold.objects.exists())


@override_settings(FUZCAKE_ENABLED=True)
@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL wallet row locks are required.')
class AuctionCreditConcurrencyTests(TransactionTestCase):
    def test_concurrent_auctions_cannot_spend_the_same_available_credit(self):
        wallet, auctions = fixture()
        gate = Barrier(2, timeout=10)

        def reserve(auction_id):
            close_old_connections()
            try:
                gate.wait()
                set_hold(auction_id, wallet.user_id, 100, uuid4())
                return 'HELD'
            except DomainError as error:
                return error.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(reserve, [auction.pk for auction in auctions]))
        self.assertCountEqual(outcomes, ['HELD', ErrorCode.WALLET_INSUFFICIENT_FUNDS])
        wallet.refresh_from_db()
        self.assertEqual(wallet.held_balance, 130)
        self.assertEqual(AuctionCreditHoldEvent.objects.count(), 1)


@override_settings(FUZCAKE_ENABLED=True)
class MarketplaceCreditPolicyTests(TestCase):
    def setUp(self):
        # These tests isolate wallet policy. Native inventory is covered separately.
        self.enterContext(patch("apps.auctions.stock.require_held"))
        self.wallet, (self.auction, _) = fixture()
        from .models import MarketplaceStockReservation
        MarketplaceStockReservation.objects.create(auction=self.auction,channel_slug='test',variant_id='test',
            state='HELD',published_at=timezone.now())
        self.bidder = self.wallet.user
        self.other = User.objects.create_user(
            'second_credit_buyer', 'second@example.test', 'isolated-test-secret', display_name='Second Buyer',
        )
        Persona.objects.create(index=2, user=self.other)
        self.other_wallet = Wallet.objects.create(user=self.other, balance=200)
        self.auction.buyer_fee = 5
        self.auction.guarantee_amount = 20
        self.auction.save(update_fields=['buyer_fee', 'guarantee_amount'])

    def policy(self, value):
        self.auction.credit_policy = value
        self.auction.save(update_fields=['credit_policy'])

    def act(self, action, value, user=None, reference=None):
        from types import SimpleNamespace
        from .marketplace import command, credit_terms_digest

        self.auction.refresh_from_db()
        return command(SimpleNamespace(user=user or self.bidder), self.auction.pk, action,
                       self.auction.revision, reference or uuid4(), True, value=value,
                       terms_accepted=True, guarantee_accepted=True,
                       terms_digest=credit_terms_digest(self.auction))

    def test_fixed_deposit_and_loser_release_at_close(self):
        from types import SimpleNamespace
        from .marketplace import advance, detail

        self.policy('PARTICIPATION')
        self.act('BID', '100')
        self.act('BID', '110', self.other)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 50)
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(
            starts_at=timezone.now() - timedelta(hours=2), ends_at=timezone.now() - timedelta(hours=1),
        )
        view = detail(SimpleNamespace(user=self.other), self.auction.pk)
        self.assertEqual(view['status'], 'OPEN')
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 50)
        with transaction.atomic():
            advance(MarketplaceAuction.objects.select_for_update().get(pk=self.auction.pk))
        self.wallet.refresh_from_db()
        self.other_wallet.refresh_from_db()
        self.assertEqual((self.wallet.held_balance, self.other_wallet.held_balance), (30, 20))

    def test_incremental_bid_releases_outbid_wallet_and_preserves_it_on_rejection(self):
        self.policy('BID_TOTAL')
        self.act('BID', '100')
        Wallet.objects.filter(pk=self.other_wallet.pk).update(balance=100)
        with self.assertRaises(DomainError) as error:
            self.act('BID', '110', self.other)
        self.assertEqual(error.exception.code, ErrorCode.WALLET_INSUFFICIENT_FUNDS)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 135)
        self.assertEqual(self.auction.bids.count(), 1)
        Wallet.objects.filter(pk=self.other_wallet.pk).update(balance=200)
        self.act('BID', '110', self.other)
        self.wallet.refresh_from_db()
        self.other_wallet.refresh_from_db()
        self.assertEqual((self.wallet.held_balance, self.other_wallet.held_balance), (30, 115))

    def test_limit_is_explicit_and_never_auto_increased(self):
        self.policy('PREFUNDED_LIMIT')
        with self.assertRaises(DomainError):
            self.act('BID', '100')
        self.act('REGISTER_LIMIT', '110')
        self.act('BID', '100')
        with self.assertRaises(DomainError):
            self.act('BID', '110')
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 140)
        self.act('REGISTER_LIMIT', '115')
        self.act('BID', '110')
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 145)

    def test_sco_acceptance_reestablishes_credit_and_cannot_use_simulated_payment(self):
        from types import SimpleNamespace
        from .marketplace import command, detail
        from .models import MarketplaceBid, MarketplaceOffer

        self.policy('BID_TOTAL')
        bid = MarketplaceBid.objects.create(auction=self.auction, bidder=self.bidder, amount=100)
        offer = MarketplaceOffer.objects.create(
            auction=self.auction, buyer=self.bidder, bid=bid, kind='SCO', status='OFFERED',
            amount=bid.amount, fee=self.auction.buyer_fee, expires_at=timezone.now() + timedelta(hours=1),
        )
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(status='SCO_OFFERED')
        request = SimpleNamespace(user=self.bidder)
        for action in ('ACCEPT_SCO', 'DECLINE_SCO', 'PAY_SIMULATED'):
            with self.subTest(action=action), self.assertRaises(DomainError) as foreign:
                command(SimpleNamespace(user=self.other), self.auction.pk, action, 0, uuid4(), True, offer_id=offer.pk)
            self.assertEqual(foreign.exception.code, ErrorCode.NOT_FOUND)
        terms_digest = detail(request, self.auction.pk)['scoTermsDigest']
        self.assertEqual(len(terms_digest), 64)
        self.assertIsNone(detail(SimpleNamespace(user=self.other), self.auction.pk)['scoTermsDigest'])
        for supplied, code in ((None, ErrorCode.VALIDATION_REQUIRED),
                               ('0' * 64, ErrorCode.CONFLICT)):
            with self.assertRaises(DomainError) as invalid:
                command(request, self.auction.pk, 'ACCEPT_SCO', 1, uuid4(), False,
                        offer_id=offer.pk, terms_accepted=True, guarantee_accepted=True, terms_digest=supplied)
            self.assertEqual(invalid.exception.code, code)
        Wallet.objects.filter(pk=self.wallet.pk).update(balance=130)
        with self.assertRaises(DomainError) as rejected:
            command(request, self.auction.pk, 'ACCEPT_SCO', 1, uuid4(), True,
                    offer_id=offer.pk, terms_accepted=True, guarantee_accepted=True, terms_digest=terms_digest)
        self.assertEqual(rejected.exception.code, ErrorCode.WALLET_INSUFFICIENT_FUNDS)
        offer.refresh_from_db()
        self.assertEqual(offer.status, 'OFFERED')
        Wallet.objects.filter(pk=self.wallet.pk).update(balance=200)
        reference = uuid4()
        result = command(request, self.auction.pk, 'ACCEPT_SCO', 1, reference, False,
                         offer_id=offer.pk, terms_accepted=True, guarantee_accepted=True, terms_digest=terms_digest)
        self.assertEqual(result['status'], 'AWAITING_PAYMENT')
        with self.assertRaises(DomainError) as rejected:
            command(request, self.auction.pk, 'PAY_SIMULATED', 2, uuid4(), True, offer_id=offer.pk)
        self.assertEqual(rejected.exception.code, ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.balance, self.wallet.held_balance), (200, 135))
        MarketplaceOffer.objects.filter(pk=offer.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        replay = command(request, self.auction.pk, 'ACCEPT_SCO', 1, reference, False,
                         offer_id=offer.pk, terms_accepted=True, guarantee_accepted=True, terms_digest=terms_digest)
        offer.refresh_from_db()
        self.assertEqual(replay['revision'], result['revision'])
        self.assertIsNone(offer.review_required_at)
        self.assertEqual(AuctionCreditHoldEvent.objects.filter(client_reference=reference).count(), 1)

    def test_deadline_worker_closes_and_flags_overdue_winner_without_releasing(self):
        from apps.core.tasks import advance_credit_auction_deadlines
        from apps.notifications.models import NotificationEvent

        self.policy('PARTICIPATION')
        self.act('BID', '100')
        self.act('BID', '110', self.other)
        now = timezone.now()
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(
            starts_at=now - timedelta(hours=27), ends_at=now - timedelta(hours=26),
        )
        self.assertEqual(advance_credit_auction_deadlines.run(), 1)
        self.auction.refresh_from_db()
        offer = self.auction.offers.get()
        self.assertEqual((self.auction.status, offer.status), ('AWAITING_PAYMENT', 'PAYMENT_DUE'))
        self.assertIsNotNone(offer.review_required_at)
        self.wallet.refresh_from_db()
        self.other_wallet.refresh_from_db()
        self.assertEqual((self.wallet.held_balance, self.other_wallet.held_balance), (30, 20))
        self.assertFalse(WalletEntry.objects.exists())

        event = NotificationEvent.objects.get(kind='AUCTION_OFFER_DEADLINE_PASSED')
        self.assertCountEqual(event.audience['users'], [self.other.pk, self.auction.owner_id])
        revision = self.auction.revision
        self.assertEqual(advance_credit_auction_deadlines.run(), 0)
        self.auction.refresh_from_db()
        self.assertEqual(self.auction.revision, revision)

    def test_deadline_worker_expires_unaccepted_sco_and_ignores_simulated_auctions(self):
        from apps.auctions.credit_deadlines import advance_due
        from .models import MarketplaceBid, MarketplaceOffer

        self.policy('BID_TOTAL')
        bid = MarketplaceBid.objects.create(auction=self.auction, bidder=self.bidder, amount=100)
        offer = MarketplaceOffer.objects.create(
            auction=self.auction, buyer=self.bidder, bid=bid, kind='SCO', status='OFFERED',
            amount=bid.amount, fee=5, expires_at=timezone.now() - timedelta(seconds=1),
        )
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(status='SCO_OFFERED')
        MarketplaceAuction.objects.exclude(pk=self.auction.pk).update(
            starts_at=timezone.now() - timedelta(hours=2), ends_at=timezone.now() - timedelta(hours=1),
        )
        self.assertEqual(advance_due(), 1)
        offer.refresh_from_db()
        self.auction.refresh_from_db()
        self.assertEqual((offer.status, self.auction.status), ('EXPIRED', 'SCO_READY'))
        self.assertFalse(AuctionCreditHoldEvent.objects.exists())
        self.assertEqual(MarketplaceAuction.objects.exclude(pk=self.auction.pk).get().status, 'OPEN')
        self.assertEqual(advance_due(), 0)

    def test_buyer_dispute_keeps_credit_held_and_routes_only_private_notice(self):
        from types import SimpleNamespace
        from apps.notifications.models import NotificationEvent
        from .marketplace import advance, command, detail

        self.policy('PARTICIPATION')
        self.act('BID', '100')
        now = timezone.now()
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(
            starts_at=now - timedelta(hours=27), ends_at=now - timedelta(hours=26),
        )
        with transaction.atomic():
            advance(MarketplaceAuction.objects.select_for_update().get(pk=self.auction.pk))
        self.auction.refresh_from_db()
        offer = self.auction.offers.get()
        Store.objects.filter(pk=self.auction.product.store_id).update(is_active=False)
        args = dict(
            id=self.auction.pk, action='DISPUTE_PAYMENT', expected_revision=self.auction.revision,
            client_reference=uuid4(), simulation_accepted=False, offer_id=offer.pk, reason='ITEM_MISMATCH',
        )
        with self.assertRaises(DomainError) as foreign:
            command(SimpleNamespace(user=self.other), **args)
        self.assertEqual(foreign.exception.code, ErrorCode.NOT_FOUND)
        with self.assertRaises(DomainError) as stale_foreign:
            command(SimpleNamespace(user=self.other), **{**args, 'expected_revision': 0})
        self.assertEqual(stale_foreign.exception.code, ErrorCode.NOT_FOUND)

        buyer = SimpleNamespace(user=self.bidder)
        result = command(buyer, **args)
        self.assertTrue(result['myOffer']['paymentDisputed'])
        self.assertEqual(result['myOffer']['paymentDisputeReason'], 'ITEM_MISMATCH')
        self.assertEqual(command(buyer, **args)['revision'], result['revision'])
        with self.assertRaises(DomainError) as changed:
            command(buyer, **{**args, 'reason': 'OTHER'})
        self.assertEqual(changed.exception.code, ErrorCode.CONFLICT)
        owner_view = detail(SimpleNamespace(user=self.auction.owner), self.auction.pk)
        self.assertTrue(owner_view['offers'][0]['paymentDisputed'])
        self.assertNotIn('paymentDisputeReason', owner_view['offers'][0])
        self.assertIsNone(detail(SimpleNamespace(user=self.other), self.auction.pk)['myOffer'])
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.balance, self.wallet.held_balance), (200, 50))
        self.assertFalse(WalletEntry.objects.exists())
        notice = NotificationEvent.objects.get(kind='AUCTION_OFFER_PAYMENT_DISPUTED')
        self.assertCountEqual(notice.audience['users'], [self.bidder.pk, self.auction.owner_id])
        self.assertFalse(NotificationEvent.objects.filter(kind='AUCTION_DISPUTE_PAYMENT').exists())

    def test_operator_release_replays_and_enables_seller_sco_without_a_debit(self):
        from types import SimpleNamespace
        from django.contrib.auth.models import Permission
        from apps.notifications.models import NotificationEvent
        from .credit_deadlines import advance_due
        from .marketplace import command, release_reviewed_offer

        self.policy('PARTICIPATION')
        self.act('BID', '100', user=self.other)
        self.act('BID', '110')
        now = timezone.now()
        MarketplaceAuction.objects.filter(pk=self.auction.pk).update(
            starts_at=now - timedelta(hours=27), ends_at=now - timedelta(hours=26),
        )
        advance_due()
        self.auction.refresh_from_db()
        offer = self.auction.offers.get()
        reviewer = User.objects.create_user(
            'credit_reviewer', 'reviewer@example.test', 'isolated-test-secret',
            role='ADMIN', display_name='Credit Reviewer',
        )
        args = dict(
            id=self.auction.pk, offer_id=offer.pk, expected_revision=self.auction.revision,
            client_reference=uuid4(), reason='Evidence supports release without a charge.',
        )
        with self.assertRaises(DomainError) as forbidden:
            release_reviewed_offer(SimpleNamespace(user=reviewer), **args)
        self.assertEqual(forbidden.exception.code, ErrorCode.AUTH_FORBIDDEN)
        reviewer.user_permissions.add(Permission.objects.get(
            content_type__app_label='auctions', codename='resolve_credit_offer',
        ))
        request = SimpleNamespace(user=reviewer)
        with self.assertRaises(DomainError) as stale:
            release_reviewed_offer(request, **{**args, 'expected_revision': 1})
        self.assertEqual(stale.exception.code, ErrorCode.CONFLICT)
        result = release_reviewed_offer(request, **args)
        self.assertEqual(result['status'], 'SCO_READY')
        self.assertEqual(release_reviewed_offer(request, **args)['revision'], result['revision'])
        offer.refresh_from_db()
        self.wallet.refresh_from_db()
        self.assertEqual(offer.status, 'FAILED')
        self.assertEqual((self.wallet.balance, self.wallet.held_balance), (200, 30))
        self.assertFalse(WalletEntry.objects.exists())
        notice = NotificationEvent.objects.get(kind='AUCTION_OFFER_REVIEW_RELEASED')
        self.assertCountEqual(notice.audience['users'], [self.bidder.pk, self.auction.owner_id])
        command(SimpleNamespace(user=self.auction.owner), self.auction.pk, 'INVITE_SCO',
                result['revision'], uuid4(), True)
        self.assertEqual(self.auction.offers.get(kind='SCO').buyer_id, self.other.pk)

    def test_invalid_hold_does_not_stop_other_deadlines(self):
        from .credit_deadlines import advance_due

        self.policy('PREFUNDED_LIMIT')
        self.act('REGISTER_LIMIT', '120')
        second = MarketplaceAuction.objects.exclude(pk=self.auction.pk).get()
        now = timezone.now()
        MarketplaceAuction.objects.update(
            credit_policy='PREFUNDED_LIMIT', starts_at=now - timedelta(hours=2),
            ends_at=now - timedelta(hours=1),
        )
        # An inconsistent imported aggregate requires review. The worker must
        # preserve that obligation while still processing the other auction.
        Wallet.objects.filter(pk=self.wallet.pk).update(held_balance=30)
        with self.assertLogs('apps.auctions.credit_deadlines', level='WARNING') as captured:
            self.assertEqual(advance_due(), 1)
        self.assertIn('WALLET_PAYMENT_REVIEW_REQUIRED', captured.output[0])
        self.auction.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((self.auction.status, second.status), ('OPEN', 'UNSOLD'))
        hold = AuctionCreditHold.objects.get(auction=self.auction, wallet=self.wallet)
        self.assertEqual(hold.amount, 120)
