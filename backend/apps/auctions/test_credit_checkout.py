# SPDX-License-Identifier: AGPL-3.0-only
"""Auction-to-order credit transfer, recovery, fees and evidenced decisions."""
import copy
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch

from django.db import transaction
from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from apps.commerce import orders, wallet_payments as w
from apps.commerce.tests.test_wallet_payments import WalletFixture
from apps.fuzcake.models import Wallet, WalletEntry
from apps.fuzcake.wallet import snapshot
from apps.catalog.models import ManagedProduct
from . import marketplace as m, checkout as a, review, stock
from .credit_holds import set_hold
from .models import (MarketplaceAuction as Auction, MarketplaceBid as Bid, MarketplaceOffer as Offer,
    MarketplaceStockReservation as Lease, MarketplaceCheckoutPreparation as Preparation,
    MarketplaceOrderBinding as Binding, AuctionCreditHold, AuctionPlatformCredit, AuctionPlatformFee,
    MarketplaceOfferDecision, MarketplaceOfferEvidence)


class AuctionCheckoutFixture(WalletFixture):
    def setUp(self):
        super().setUp()
        self.channel['orderSettings']['expireOrdersAfter']=None
        self.row['lines'][0]['quantity']=1
        self.product=ManagedProduct.objects.get(store=self.store)
        now=timezone.now()
        self.auction=Auction.objects.create(owner=self.seller,product=self.product,title='Secured edition',
            terms='Frozen auction and compensation terms.',currency='VND',credit_policy='BID_TOTAL',
            starting_price=95,bid_increment=5,buyer_fee=5,guarantee_amount=20,compensation_limit=10,
            policy_version='2.0.0',starts_at=now-timedelta(hours=1),ends_at=now-timedelta(minutes=1),status='AWAITING_PAYMENT')
        bid=Bid.objects.create(auction=self.auction,bidder=self.user,amount=95,guarantee_accepted=True)
        self.offer=Offer.objects.create(auction=self.auction,buyer=self.user,bid=bid,kind='WINNER',status='PAYMENT_DUE',
            amount=95,fee=5,expires_at=now+timedelta(hours=24))
        self.lease=Lease.objects.create(auction=self.auction,reference=orders.checkout_token(self.checkout_id),
            channel_slug=self.link.channel_slug,variant_id='v1',checkout_id=self.checkout_id,state='HELD',published_at=now)
        Preparation.objects.create(offer=self.offer,state='READY',terms_digest=m.credit_terms_digest(self.auction,self.offer))
        self.stock_proof=dict(state='HELD',checkoutId=self.checkout_id,channel=self.link.channel_slug,variantId='v1',
            currency='VND',inventoryReserved=True,reservationEnabled=True,buyerContext=str(self.offer.pk),stocks=[dict(quantity=1)])
        self.inventory=self.enterContext(patch('apps.auctions.stock_provider.call',return_value=self.stock_proof))
        set_hold(self.auction.pk,self.user.pk,100,uuid4())

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id);row['lines'][0]['quantity']=1
        return row

    def native_wallet(self,document,variables):
        create=orders.CREATE.replace('value:"COD"','value:"FUZCAKE_WALLET"')
        if document==create:
            result=self.native(orders.CREATE,variables)
            payload=(result.get('orderCreateFromCheckout') or {}).get('order')
            if payload:
                for key in ('authorizeStatus','totalAuthorized','transactions','payments','giftCards','fulfillments','metadata'):
                    payload.pop(key,None)
            return result
        return super().native_wallet(document,variables)

    def buy(self,**changes):
        changes.setdefault('auction_offer_id',self.offer.pk)
        return super().buy(**changes)

    def decision(self,action='RELEASE',amount='0',**changes):
        self.auction.refresh_from_db()
        evidence=review.submit(self.req(),self.offer.pk,uuid4(),'Please review the documented auction discrepancy.')
        values=dict(offer_id=self.offer.pk,action=action,expected_revision=self.auction.revision,
            client_reference=uuid4(),reason='The submitted evidence has been reviewed.',evidence_ids=[evidence['id']],
            verified=True,compensation_amount=amount)
        values.update(changes)
        return review.decide(self.req(self.admin),**values)


class AuctionCheckoutTests(AuctionCheckoutFixture,TestCase):
    def lifecycle(self,policy,held):
        self.auction.credit_policy=policy;self.auction.save(update_fields=['credit_policy'])
        Preparation.objects.filter(offer=self.offer).update(terms_digest=m.credit_terms_digest(self.auction,self.offer))
        set_hold(self.auction.pk,self.user.pk,held,uuid4())
        result=self.buy()
        self.assertEqual(result['status'],'CREATED')
        self.auction.refresh_from_db();self.offer.refresh_from_db();self.lease.refresh_from_db()
        self.assertEqual((self.auction.status,self.offer.status,self.lease.state),('ORDERED','ORDERED','CONVERTED'))
        self.assertEqual(self.balances(),(1000,100,200))
        self.delivered();self.complete()
        self.assertEqual(self.balances(),(900,0,295))
        self.assertEqual(AuctionPlatformCredit.objects.get().balance,5)
        self.assertEqual(AuctionPlatformFee.objects.get().amount,5)
        self.assertEqual(AuctionCreditHold.objects.get(auction=self.auction).amount,0)

    def test_participation_transfers_collateral_and_settles_frozen_fee_once(self):
        self.lifecycle('PARTICIPATION',20)

    def test_bid_total_transfers_collateral_and_settles_frozen_fee_once(self):
        self.lifecycle('BID_TOTAL',100)

    def test_prefunded_limit_transfers_only_total_and_releases_excess(self):
        self.lifecycle('PREFUNDED_LIMIT',300)

    def test_unknown_retains_credit_and_inventory_and_reconciles_without_second_create(self):
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        self.fail_after=True
        values=self.wallet_values(auction_offer_id=self.offer.pk)
        result=orders.place(self.req(),**values)
        self.assertEqual(result['status'],'UNKNOWN')
        self.assertEqual(self.balances(),(1000,300,200))
        self.assertEqual(AuctionCreditHold.objects.get().amount,200)
        self.offer.expires_at=timezone.now()-timedelta(seconds=1);self.offer.save(update_fields=['expires_at'])
        with transaction.atomic():
            self.auction.refresh_from_db();m.advance(self.auction)
        self.offer.refresh_from_db();self.assertIsNone(self.offer.review_required_at)
        self.assertEqual(orders.reconcile(self.req(),values['client_reference'])['status'],'CREATED')
        self.assertEqual(self.create_count,1)
        self.assertEqual(stock.observe(self.lease.pk,self.stock_proof).state,'CONVERTED')
        self.assertEqual(self.balances(),(1000,100,200))
        self.assertEqual(orders.place(self.req(),**values)['status'],'CREATED')
        self.assertEqual(self.create_count,1)

    def test_explicit_rejection_restores_collateral_before_allowing_another_intent(self):
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        self.business_error='INSUFFICIENT_STOCK'
        result=self.buy()
        self.assertEqual(result['status'],'REJECTED')
        self.assertEqual(self.balances(),(1000,300,200))
        self.assertEqual(AuctionCreditHold.objects.get().amount,300)
        self.assertFalse(Binding.objects.get().active)
        self.business_error=None
        self.assertEqual(self.buy()['status'],'CREATED')
        self.assertEqual(self.create_count,2)

    def test_no_match_is_not_rejection_and_operator_cannot_release_pending_intent(self):
        self.fail_before=True
        values=self.wallet_values(auction_offer_id=self.offer.pk)
        self.assertEqual(orders.place(self.req(),**values)['status'],'UNKNOWN')
        self.assertEqual(orders.reconcile(self.req(),values['client_reference'])['status'],'UNKNOWN')
        self.offer.review_required_at=timezone.now();self.offer.save(update_fields=['review_required_at'])
        self.error(ErrorCode.ORDER_OUTCOME_UNKNOWN,self.decision)
        self.assertEqual(self.balances(),(1000,100,200))
        self.assertEqual(self.create_count,1)

    def test_refund_after_proven_native_cancellation_preserves_fee_and_stock_history(self):
        self.buy();self.cancel();self.refund()
        self.assertEqual(self.balances(),(1000,0,200))
        self.assertFalse(AuctionPlatformFee.objects.exists())
        self.lease.refresh_from_db();self.assertEqual(self.lease.state,'CONVERTED')
        self.assertFalse(WalletEntry.objects.filter(reference__contains='wallet-order:').exists())

    def test_missing_or_disabled_native_inventory_fails_before_order_or_hold_transfer(self):
        self.stock_proof['reservationEnabled']=False
        self.error(ErrorCode.INTEGRATION_NOT_CONFIGURED,self.buy)
        self.assertEqual(self.create_count,0)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_other_buyer_cannot_read_or_prepare_offer_checkout(self):
        from apps.commerce import checkout
        self.error(ErrorCode.NOT_FOUND,checkout.bound,self.other,self.offer.pk)
        self.error(ErrorCode.NOT_FOUND,a.prepare,self.req(self.other),self.offer.pk,self.auction.revision,
                   uuid4(),m.credit_terms_digest(self.auction,self.offer),True)

    def test_compensation_is_evidenced_bounded_conserved_and_classified(self):
        self.offer.review_required_at=timezone.now();self.offer.save(update_fields=['review_required_at'])
        result=self.decision('COMPENSATE','10')
        self.assertEqual(result['status'],'SCO_READY')
        self.assertEqual(self.balances(),(990,0,210))
        decision=MarketplaceOfferDecision.objects.get()
        self.assertEqual((decision.debit_entry.amount,decision.credit_entry.amount),(-10,10))
        kinds={row['kind'] for row in snapshot(Wallet.objects.get(user=self.user))['transactions']}
        self.assertIn('AUCTION_COMPENSATION_DEBIT',kinds)
        self.assertFalse(AuctionPlatformFee.objects.exists())

    def test_evidence_scope_limit_ack_and_oversized_compensation_preserve_holds(self):
        self.offer.review_required_at=timezone.now();self.offer.save(update_fields=['review_required_at'])
        self.error(ErrorCode.VALIDATION_INVALID,self.decision,'COMPENSATE','11')
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.decision,verified=False)
        self.error(ErrorCode.NOT_FOUND,review.submit,self.req(self.other),self.offer.pk,uuid4(),'This statement is outside the caller scope.')
        self.assertEqual(self.balances(),(1000,100,200))
        self.assertFalse(MarketplaceOfferDecision.objects.exists())

    def test_resume_changes_consent_and_never_reuses_old_checkout_acceptance(self):
        self.offer.review_required_at=timezone.now();self.offer.payment_disputed_at=timezone.now()
        self.offer.payment_dispute_reason='ITEM_MISMATCH';self.offer.save()
        self.decision('RESUME')
        self.assertEqual(Preparation.objects.get().state,'NEEDS_CONSENT')
        self.error(ErrorCode.CHECKOUT_REQUIRED,a.link_for,self.user,self.offer.pk)
        self.error(ErrorCode.CONFLICT,a.reconcile,self.req(),self.offer.pk)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_existing_regular_cart_is_not_used_or_cleared_for_an_auction_order(self):
        self.link.checkout_id='separate-regular-cart';self.link.save(update_fields=['checkout_id'])
        self.assertEqual(self.buy()['status'],'CREATED')
        self.link.refresh_from_db();self.assertEqual(self.link.checkout_id,'separate-regular-cart')

    def test_dispute_during_unknown_native_order_remains_blocked_until_evidenced_review(self):
        self.fail_after=True
        values=self.wallet_values(auction_offer_id=self.offer.pk)
        self.assertEqual(orders.place(self.req(),**values)['status'],'UNKNOWN')
        m.command(self.req(),self.auction.pk,'DISPUTE_PAYMENT',self.auction.revision,uuid4(),False,
                  offer_id=self.offer.pk,reason='ITEM_MISMATCH')
        self.assertTrue(self.wallet_payment().release_review_required)
        self.assertEqual(orders.reconcile(self.req(),values['client_reference'])['status'],'CREATED')
        self.delivered()
        self.error(ErrorCode.SELLER_ORDER_HOLD,self.complete)
        self.decision('RESUME')
        self.complete()
        self.assertEqual(self.balances(),(900,0,295))

    def test_feature_off_preserves_existing_credit_dispute_and_recovery(self):
        policy=copy.deepcopy(settings.POLICY)
        policy['marketplace_auctions']['enabled']=False
        with self.settings(POLICY=policy):
            result=m.command(self.req(),self.auction.pk,'DISPUTE_PAYMENT',self.auction.revision,uuid4(),False,
                offer_id=self.offer.pk,reason='OTHER')
            self.assertTrue(result['myOffer']['paymentDisputed'])
            self.decision('RELEASE')
        self.assertEqual(self.balances(),(1000,0,200))

    def test_native_product_deletion_waits_for_auction_order_credit_resolution(self):
        from apps.catalog.management import ensure_auction_product_removable
        self.buy()
        self.error(ErrorCode.CONFLICT,ensure_auction_product_removable,self.product,True)
        self.cancel();self.refund()
        ensure_auction_product_removable(self.product,True)

    def test_price_mismatch_order_can_be_canceled_and_refunded_without_stranding_collateral(self):
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        original=self.native_order
        def changed(checkout_id):
            result=original(checkout_id)
            for part in ('net','gross'):
                result['total'][part]['amount']='101'
                result['shippingPrice'][part]['amount']='1'
            return result
        with patch.object(self,'native_order',side_effect=changed):
            result=self.buy()
        self.assertEqual(result['status'],'CREATED_REVIEW_REQUIRED')
        self.assertEqual(self.wallet_payment().status,'RESERVED')
        self.assertEqual(self.balances(),(1000,300,200))
        self.error(ErrorCode.WALLET_ORDER_STATE,self.complete)
        self.cancel();self.refund()
        self.assertEqual(self.balances(),(1000,0,200))
        self.auction.refresh_from_db();self.offer.refresh_from_db();self.lease.refresh_from_db()
        self.assertEqual((self.auction.status,self.offer.status,self.lease.state),('UNSOLD','FAILED','CONVERTED'))
        self.assertFalse(AuctionPlatformFee.objects.exists())

    def test_private_credit_exposes_only_this_buyers_contribution_and_order_recovery(self):
        set_hold(self.auction.pk,self.user.pk,300,uuid4())
        before=m.view(self.auction,self.user)['myCredit']
        self.assertEqual((before['auctionHeld'],before['orderHeld'],before['heldTotal']),('300','0','300'))
        self.fail_before=True
        result=self.buy()
        current=m.view(self.auction,self.user)['myCredit']
        self.assertEqual((current['auctionHeld'],current['orderHeld'],current['heldTotal']),('200','100','300'))
        self.assertEqual((current['orderId'],current['placementState'],current['paymentState']),(str(result['id']),'UNKNOWN','RESERVED'))
        from django.contrib.auth.models import AnonymousUser
        self.assertIsNone(m.view(self.auction,AnonymousUser())['myCredit'])
        self.assertIsNone(m.view(self.auction,self.other)['myCredit'])

    def test_native_price_preparation_does_not_duplicate_quantity_reservation(self):
        def native(operation,reference,**values):
            if operation=='PREPARE':
                # Pinned Saleor duplicates reservation input when quantity and
                # custom price are both updated for this same line.
                self.assertEqual(len(values['variables']['lines']),1)
                self.assertNotIn('quantity',values['variables']['lines'][0])
                self.assertEqual(values['offerReference'],str(self.offer.pk))
                self.assertEqual(Preparation.objects.get(offer=self.offer).state,'SUBMITTING')
                return {'native':{'checkoutLinesUpdate':{'errors':[],'checkout':{'id':self.checkout_id}}}}
            return self.stock_proof
        self.inventory.side_effect=native
        result=a.prepare(self.req(),self.offer.pk,self.auction.revision,uuid4(),m.credit_terms_digest(self.auction,self.offer),True)
        self.assertEqual(result['checkoutState'],'READY')
        self.assertEqual(self.balances(),(1000,100,200))


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections, connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor=='postgresql','PostgreSQL participant and wallet locks are required.')
class AuctionCheckoutConcurrencyTests(AuctionCheckoutFixture,TransactionTestCase):
    def race(self,functions):
        barrier=Barrier(len(functions),timeout=20)
        def run(function):
            close_old_connections()
            try:
                barrier.wait()
                return function()
            except DomainError as error:return error.code.value
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(functions)) as pool:
            return list(pool.map(run,functions))

    def test_two_order_intents_cannot_consume_the_same_auction_or_credit_twice(self):
        values=[self.wallet_values(auction_offer_id=self.offer.pk) for _ in range(2)]
        outcomes=self.race([lambda value=value:orders.place(self.req(),**value) for value in values])
        self.assertEqual(sum(isinstance(row,dict) and row['status']=='CREATED' for row in outcomes),1,outcomes)
        self.assertEqual(self.create_count,1)
        self.assertEqual(Binding.objects.filter(active=True).count(),1)
        self.assertEqual(self.balances(),(1000,100,200))

    def test_concurrent_compensation_decisions_debit_only_once(self):
        self.offer.review_required_at=timezone.now();self.offer.save(update_fields=['review_required_at'])
        evidence=review.submit(self.req(),self.offer.pk,uuid4(),'The submitted auction evidence needs a review.')
        values=dict(offer_id=self.offer.pk,action='COMPENSATE',expected_revision=self.auction.revision,
            reason='Verified evidence supports the published compensation.',evidence_ids=[evidence['id']],verified=True,compensation_amount='10')
        outcomes=self.race([lambda:review.decide(self.req(self.admin),client_reference=uuid4(),**values) for _ in range(2)])
        self.assertEqual(sum(isinstance(row,dict) for row in outcomes),1,outcomes)
        self.assertEqual(MarketplaceOfferDecision.objects.count(),1)
        self.assertEqual(self.balances(),(990,0,210))
