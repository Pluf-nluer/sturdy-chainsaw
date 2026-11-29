# SPDX-License-Identifier: AGPL-3.0-only
"""Credit provenance, complete hold accounting, privacy and snapshot races."""
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from uuid import uuid4

from django.conf import settings
from django.core.management import call_command, CommandError
from django.db import close_old_connections, connection, connections, transaction
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.auctions.credit_holds import set_hold
from apps.auctions.models import AuctionCreditHold, MarketplaceOfferDecision
from apps.auctions.test_credit_checkout import AuctionCheckoutFixture
from apps.commerce.tests.test_wallet_payments import WalletFixture
from config.experience import load_experience
from .models import Wallet, WalletEntry, WalletTopup

BASE = '/api/fuzcake/wallet/'


class StatementMixin:
    def get(self, resource, signed_in=None, **values):
        client = Client(); client.force_login(signed_in or self.user)
        return client.get(BASE+resource, values)

    def reconcile(self, user=None):
        response = self.get('reconciliation/', user)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()


class StatementTests(StatementMixin, WalletFixture, TestCase):
    def test_operator_batch_audit_is_read_only_bounded_and_keeps_private_values_out(self):
        Wallet.objects.filter(pk=self.buyer_wallet.pk).update(held_balance=1)
        output=io.StringIO()
        with override_settings(FUZCAKE_ENABLED=False):
            call_command('check_fuzcake_wallets', batch_size=1, stdout=output)
        result=json.loads(output.getvalue())
        self.assertEqual((result['scanned'],result['reviewRequired'],result['hasNextPage']),(1,1,True))
        self.assertEqual(result['nextAfterId'],self.buyer_wallet.pk)
        self.assertNotIn('balance',output.getvalue().lower());self.assertNotIn(self.user.display_name,output.getvalue())
        self.assertEqual(Wallet.objects.get(pk=self.buyer_wallet.pk).held_balance,1)
        output=io.StringIO()
        call_command('check_fuzcake_wallets',after_id=result['nextAfterId'],batch_size=100,stdout=output)
        self.assertEqual(json.loads(output.getvalue())['matched'],2)
        for changes in ({'batch_size':0},{'batch_size':101},{'after_id':-1},{'after_id':2**63}):
            with self.assertRaises(CommandError):call_command('check_fuzcake_wallets',stdout=io.StringIO(),**changes)

    def test_opening_and_draft_do_not_claim_a_payment_or_hold(self):
        data = self.reconcile()
        self.assertEqual((data['status'], data['ledgerBalance'], data['obligationHeldBalance']), ('MATCHED', '1000', '0'))
        entry = self.get('transactions/').json()['items'][0]
        self.assertEqual(entry['kind'], 'OPENING_CREDIT'); self.assertIsNone(entry['source'])
        self.assertEqual(self.get('obligations/').json()['totalCount'], 0)
        self.assertEqual(self.get('transactions/'+entry['id']+'/').json()['reference'], 'opening-credit')

    def test_order_hold_release_and_two_wallet_statements_follow_actual_writers(self):
        self.buy(); payment = self.wallet_payment()
        data = self.reconcile()
        self.assertEqual((data['status'], data['orderHeldBalance'], data['activeOrderCount']), ('MATCHED', '100', 1))
        held = self.get('obligations/', status='HELD').json()['items'][0]
        self.assertEqual((held['orderId'], held['heldAmount']), (str(payment.placement_id), '100'))
        detail = self.get(f'obligations/ORDER/{payment.pk}/').json()
        self.assertEqual(detail['events']['totalCount'], 2)
        self.assertNotIn('buyerBalance', str(detail)); self.assertNotIn('sellerBalance', str(detail))
        self.delivered(); self.complete()
        for user, kind, balance in ((self.user, 'ORDER_DEBIT', '900'), (self.seller, 'ORDER_CREDIT', '300')):
            data = self.reconcile(user)
            self.assertEqual((data['status'], data['balance'], data['heldBalance']), ('MATCHED', balance, '0'))
            entry = self.get('transactions/', user, kind=kind).json()['items'][0]
            self.assertEqual((entry['source']['orderId'], entry['source']['paymentId']), (str(payment.placement_id), str(payment.pk)))
        seller = self.get('obligations/', self.seller, side='SELLER').json()['items'][0]
        self.assertEqual((seller['status'], seller['heldAmount']), ('RELEASED', '0'))

    def test_canceled_refund_is_a_discharge_event_not_a_second_credit_entry(self):
        self.buy(); self.cancel(); self.refund(); payment = self.wallet_payment()
        self.assertEqual(self.reconcile()['status'], 'MATCHED')
        self.assertEqual(self.get('transactions/').json()['totalCount'], 1)
        detail = self.get(f'obligations/ORDER/{payment.pk}/').json()
        self.assertEqual(detail['obligation']['status'], 'REFUNDED')
        self.assertIn('REFUNDED', [event['kind'] for event in detail['events']['items']])

    def test_local_reconciliation_reports_discrepancies_without_repair_or_native_calls(self):
        self.buy()
        Wallet.objects.filter(pk=self.buyer_wallet.pk).update(balance=1100, held_balance=150)
        before = self.provider.call_count
        data = self.reconcile()
        self.assertEqual(data['issues'], ['BALANCE_MISMATCH', 'HELD_MISMATCH'])
        self.assertEqual((data['balanceDifference'], data['heldDifference']), ('100', '50'))
        self.assertFalse(data['nativeVerified']); self.assertEqual(self.provider.call_count, before)
        self.assertEqual(Wallet.objects.get(pk=self.buyer_wallet.pk).held_balance, 150)
        self.assertEqual(self.wallet_payment().status, 'HELD')

    def test_unbound_legacy_reference_is_unknown_even_if_it_looks_like_a_payment(self):
        entry = WalletEntry.objects.create(wallet=self.buyer_wallet, reference='wallet-order:historical', amount=0)
        data = self.get('transactions/', kind='UNCLASSIFIED').json()
        self.assertEqual(data['items'][0]['id'], str(entry.pk))
        self.assertIsNone(data['items'][0]['source'])
        self.assertEqual(self.reconcile()['issues'], ['UNCLASSIFIED_ENTRIES'])

    def test_invalid_cross_wallet_receipt_binding_never_projects_foreign_topup(self):
        entry = WalletEntry.objects.get(wallet=self.buyer_wallet)
        WalletTopup.objects.create(wallet=self.seller_wallet, client_reference=uuid4(), amount=1000,
            source={'holder': 'Private other holder'}, state='COMPLETED', entry=entry,
            balance_after=1200, completed_at=timezone.now())
        data = self.get(f'transactions/{entry.pk}/').json()
        self.assertEqual(data['kind'], 'UNCLASSIFIED'); self.assertIsNone(data['topup'])
        self.assertNotIn('Private other holder', str(data))
        self.assertEqual(self.reconcile()['status'], 'REVIEW_REQUIRED')

    def test_owner_scope_no_admin_bypass_and_private_cache_for_each_endpoint(self):
        self.buy(); payment = self.wallet_payment()
        entry = WalletEntry.objects.get(wallet=self.buyer_wallet)
        for path in (f'transactions/{entry.pk}/', f'obligations/ORDER/{payment.pk}/'):
            for user in (self.other, self.admin):
                self.assertEqual(self.get(path, user).status_code, 404)
        for path in ('transactions/', 'obligations/', 'reconciliation/'):
            response = self.get(path)
            self.assertIn('no-store', response['Cache-Control']); self.assertIn('private', response['Cache-Control'])
            self.assertEqual(Client().get(BASE+path).status_code, 401)
        self.assertEqual(self.get(f'obligations/ORDER/{payment.pk}/', self.seller, side='SELLER').status_code, 200)
        self.assertEqual(self.get(f'obligations/ORDER/{payment.pk}/', self.seller).status_code, 404)

    def test_cursor_is_owner_filter_and_endpoint_bound_and_count_precedes_cursor(self):
        for index in range(5):
            WalletEntry.objects.create(wallet=self.buyer_wallet, reference=f'legacy-{index}', amount=0)
        first = self.get('transactions/', first=2, kind='UNCLASSIFIED').json()
        self.assertEqual((len(first['items']), first['totalCount']), (2, 5))
        cursor = first['nextCursor']
        second = self.get('transactions/', first=2, kind='UNCLASSIFIED', cursor=cursor).json()
        self.assertEqual(second['totalCount'], 5)
        self.assertFalse({row['id'] for row in first['items']} & {row['id'] for row in second['items']})
        for path, user, filters in [('transactions/', self.seller, {'kind':'UNCLASSIFIED'}),
                                    ('transactions/', self.user, {'kind':'OPENING_CREDIT'}),
                                    ('obligations/', self.user, {})]:
            self.assertEqual(self.get(path, user, cursor=cursor, **filters).status_code, 400)
        self.assertEqual(self.get('transactions/', cursor=cursor+'tampered').status_code, 400)

    def test_strict_filters_bounds_and_post_are_rejected(self):
        for filters in ({'first':'0'}, {'first':'101'}, {'first':'1.0'}, {'first':'-1'}, {'first':'１２'},
                        {'cursor':''}, {'cursor':'x'*2049}, {'kind':'FAKE'}, {'user':str(self.seller.pk)}):
            self.assertEqual(self.get('transactions/', **filters).status_code, 400, filters)
        self.assertEqual(self.get('obligations/', kind='AUCTION', side='SELLER').status_code, 400)
        self.assertEqual(self.get('obligations/', status='PENDING').status_code, 400)
        client=Client();client.force_login(self.user)
        self.assertEqual(client.get(BASE+'transactions/?first=1&first=2').status_code, 400)
        self.assertEqual(client.post(BASE+'reconciliation/').status_code, 405)
        self.assertEqual(self.get('reconciliation/', userId='1').status_code, 400)
        with override_settings(EXPERIENCE={**settings.EXPERIENCE, 'FUZCAKE_WALLET_STATEMENT_PAGE_SIZE':1}):
            self.assertEqual(self.get('transactions/', first=2).status_code, 400)

    def test_seller_history_remains_wallet_history_after_store_transfer_without_order_privilege(self):
        self.buy();payment=self.wallet_payment()
        type(self.store).objects.filter(pk=self.store.pk).update(owner=self.other)
        result=self.get('obligations/', self.seller, side='SELLER').json()
        self.assertEqual(result['items'][0]['id'],str(payment.pk))
        self.assertNotIn('contact', str(result));self.assertNotIn('native',str(result))

    def test_disabled_creation_keeps_existing_wallet_records_profile_off_hides_them(self):
        self.buy()
        policy={**settings.POLICY, 'wallet_payments':{**settings.POLICY['wallet_payments'], 'enabled':False}}
        with override_settings(POLICY=policy, EXPERIENCE={**settings.EXPERIENCE, 'FUZCAKE_WALLET_TOPUP_ENABLED':False}):
            self.assertEqual(self.reconcile()['status'],'MATCHED')
            self.assertEqual(self.get('obligations/').json()['totalCount'],1)
        with override_settings(FUZCAKE_ENABLED=False):
            for path in ('transactions/', 'obligations/', 'reconciliation/'):
                self.assertEqual(self.get(path).status_code,404)


class AuctionStatementTests(StatementMixin, AuctionCheckoutFixture, TestCase):
    def test_unknown_order_preserves_split_obligations_and_read_does_not_reconcile_native(self):
        from apps.auctions import marketplace
        from apps.auctions.models import MarketplaceCheckoutPreparation
        self.auction.credit_policy='PREFUNDED_LIMIT';self.auction.save(update_fields=['credit_policy'])
        MarketplaceCheckoutPreparation.objects.filter(offer=self.offer).update(terms_digest=marketplace.credit_terms_digest(self.auction,self.offer))
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        self.fail_after=True;self.assertEqual(self.buy()['status'],'UNKNOWN')
        before=self.provider.call_count
        data=self.reconcile()
        self.assertEqual((data['status'],data['auctionHeldBalance'],data['orderHeldBalance']),('MATCHED','200','100'))
        self.assertEqual(self.get('obligations/').json()['items'][0]['status'],'RESERVED')
        self.assertEqual(self.provider.call_count,before)
        self.assertEqual(self.wallet_payment().status,'RESERVED')

    def test_auction_hold_history_and_order_conversion_are_not_counted_twice(self):
        self.assertEqual((self.reconcile()['auctionHeldBalance'],self.reconcile()['orderHeldBalance']),('100','0'))
        hold=AuctionCreditHold.objects.get(wallet=self.buyer_wallet)
        detail=self.get(f'obligations/AUCTION/{hold.pk}/').json()
        self.assertEqual(detail['obligation']['offerId'],str(self.offer.pk))
        self.assertEqual(detail['events']['items'][0]['amount'],'100')
        self.buy()
        data=self.reconcile()
        self.assertEqual((data['status'],data['auctionHeldBalance'],data['orderHeldBalance']),('MATCHED','0','100'))
        self.assertEqual(self.get('obligations/', kind='AUCTION', status='RELEASED').json()['totalCount'],1)
        self.assertEqual(self.get('obligations/', kind='AUCTION', status='HELD').json()['totalCount'],0)

    def test_prefunded_excess_remains_an_auction_obligation_until_native_proof(self):
        self.auction.credit_policy='PREFUNDED_LIMIT';self.auction.save(update_fields=['credit_policy'])
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        # A wallet read never changes the funded limit or submits a native order.
        before=self.provider.call_count
        data=self.reconcile()
        self.assertEqual((data['status'],data['auctionHeldBalance']),('MATCHED','300'))
        self.assertEqual(self.provider.call_count,before)

    def test_sco_order_and_frozen_platform_fee_keep_exact_provenance(self):
        from apps.auctions import marketplace
        from apps.auctions.models import MarketplaceCheckoutPreparation
        self.offer.kind='SCO';self.offer.save(update_fields=['kind'])
        MarketplaceCheckoutPreparation.objects.filter(offer=self.offer).update(terms_digest=marketplace.credit_terms_digest(self.auction,self.offer))
        self.buy();self.delivered();self.complete()
        for user,kind in ((self.user,'ORDER_DEBIT'),(self.seller,'ORDER_CREDIT')):
            self.assertEqual(self.reconcile(user)['status'],'MATCHED')
            row=self.get('transactions/',user,kind=kind).json()['items'][0]
            self.assertEqual((row['source']['offerKind'],row['source']['auctionId']),('SCO',str(self.auction.pk)))
            self.assertEqual(row['amount'],'-100' if user==self.user else '95')

    def test_compensation_receipts_keep_private_evidence_out_of_the_statement(self):
        self.offer.review_required_at=timezone.now();self.offer.save(update_fields=['review_required_at'])
        self.decision('COMPENSATE','10')
        decision=MarketplaceOfferDecision.objects.get()
        for user,kind in ((self.user,'AUCTION_COMPENSATION_DEBIT'),(self.seller,'AUCTION_COMPENSATION_CREDIT')):
            self.assertEqual(self.reconcile(user)['status'],'MATCHED')
            row=self.get('transactions/',user,kind=kind).json()['items'][0]
            self.assertEqual(row['source']['decisionId'],str(decision.pk))
            self.assertNotIn('statement',str(row));self.assertNotIn('reason',str(row));self.assertNotIn('evidence',str(row))

    def test_hold_events_paginate_with_bound_source_and_hide_aggregate_wallet_held(self):
        for target in (110,120,130):set_hold(self.auction.pk,self.user.pk,target,uuid4())
        hold=AuctionCreditHold.objects.get(wallet=self.buyer_wallet)
        data=self.get(f'obligations/AUCTION/{hold.pk}/', first=2).json()
        self.assertEqual(data['events']['totalCount'],4)
        self.assertTrue(data['events']['hasNextPage'])
        self.assertNotIn('walletHeld',str(data))
        next_page=self.get(f'obligations/AUCTION/{hold.pk}/', first=2, cursor=data['events']['nextCursor']).json()
        self.assertEqual(len(next_page['events']['items']),2)
        self.assertFalse(next_page['events']['hasNextPage'])


@skipUnless(connection.vendor=='postgresql','PostgreSQL wallet locks are required.')
class StatementConcurrencyTests(StatementMixin, WalletFixture, TransactionTestCase):
    def test_read_waits_for_committed_balance_and_entries_without_a_mixed_snapshot(self):
        started=threading.Event();finished=threading.Event()
        def read():
            close_old_connections();started.set()
            try:
                result=self.reconcile();finished.set();return result
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                wallet=Wallet.objects.select_for_update().get(pk=self.buyer_wallet.pk)
                wallet.balance+=25;wallet.save(update_fields=['balance'])
                WalletEntry.objects.create(wallet=wallet,reference='topup:unknown-legacy',amount=25)
                future=pool.submit(read)
                self.assertTrue(started.wait(5));self.assertFalse(finished.wait(.2))
            result=future.result(timeout=15)
        self.assertEqual((result['balance'],result['ledgerBalance'],result['balanceDifference']),('1025','1025','0'))
        self.assertEqual(result['issues'],['UNCLASSIFIED_ENTRIES'])


class StatementConfigurationTests(SimpleTestCase):
    def test_page_bound_is_declared_validated_and_has_a_default(self):
        from django.core.exceptions import ImproperlyConfigured
        self.assertEqual(load_experience({})['FUZCAKE_WALLET_STATEMENT_PAGE_SIZE'],50)
        for value in ('0','101','invalid'):
            with self.assertRaises(ImproperlyConfigured):load_experience({'FUZCAKE_WALLET_STATEMENT_PAGE_SIZE':value})
