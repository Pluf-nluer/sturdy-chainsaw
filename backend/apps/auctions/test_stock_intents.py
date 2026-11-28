# SPDX-License-Identifier: AGPL-3.0-only
"""Stock intents must survive missing responses without duplicate holds or publication."""
from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from django.contrib.auth.models import AnonymousUser
from apps.core.errors import DomainError,ErrorCode
from apps.commerce.tests.test_wallet_payments import WalletFixture
from apps.catalog.models import ManagedProduct
from apps.notifications.models import NotificationEvent
from . import stock,marketplace as m
from .models import MarketplaceAuction as Auction,MarketplaceAuctionEvent as Event,MarketplaceStockReservation as Lease


class StockIntentTests(WalletFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.product=ManagedProduct.objects.get(store=self.store)
        self.product.expected_currency='VND';self.product.save(update_fields=['expected_currency'])
        self.native_holds={};self.reserve_count=0;self.release_count=0;self.lose_response=False
        self.enterContext(patch('apps.auctions.marketplace.public_snapshot',return_value={'name':'Reserved edition'}))
        self.provider_stock=self.enterContext(patch('apps.auctions.stock_provider.call',side_effect=self.native_stock))
        now=timezone.now()
        self.input=dict(title='Reserved edition',terms='Frozen credit policy and terms.',currency='VND',starting_price='100',
            bid_increment='10',buyer_fee='5',guarantee_amount='20',starts_at=(now-timedelta(minutes=1)).isoformat(),
            ends_at=(now+timedelta(hours=1)).isoformat(),payment_hours=24)

    def native_stock(self,operation,reference,**values):
        key=str(reference)
        if operation=='RESERVE':
            self.assertTrue(Lease.objects.filter(reference=reference,state='SUBMITTING',published_at__isnull=True).exists())
            self.reserve_count+=1
            self.native_holds.setdefault(key,dict(state='HELD',checkoutId=stock.checkout_id(reference),
                channel=values['channel'],variantId=values['variantId'],currency='VND',inventoryReserved=True,
                reservationEnabled=True,stocks=[dict(quantity=1)]))
            if self.lose_response:raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        elif operation=='RELEASE':
            self.release_count+=1
            self.native_holds[key]=dict(state='RELEASED')
        return self.native_holds.get(key,dict(state='MISSING',reservationEnabled=True))

    def publish(self,reference=None,**changes):
        values=dict(request=self.req(self.seller),product_id=self.product.pk,input=self.input,credit_policy='BID_TOTAL',
            expected_revision=self.product.revision,client_reference=reference or uuid4(),accepted_terms=True)
        values.update(changes)
        return stock.publish(**values)

    def test_publish_freezes_each_policy_and_replay_never_reserves_twice(self):
        ref=uuid4();first=self.publish(ref,credit_policy='PREFUNDED_LIMIT',compensation_limit='10')
        self.assertEqual(first['state'],'HELD')
        self.assertEqual(self.publish(ref,credit_policy='PREFUNDED_LIMIT',compensation_limit='10')['auctionId'],first['auctionId'])
        self.assertEqual(self.reserve_count,1)
        auction=Auction.objects.get()
        self.assertEqual((auction.credit_policy,auction.compensation_limit,auction.policy_version),('PREFUNDED_LIMIT',10,'2.0.0'))
        self.assertEqual(m.listing(self.req())['items'][0]['id'],str(auction.pk))
        self.error(ErrorCode.CONFLICT,self.publish,ref,credit_policy='PARTICIPATION')

    def test_missing_response_stays_private_then_read_only_reconciliation_publishes_once(self):
        self.lose_response=True
        result=self.publish();auction=Auction.objects.get()
        self.assertEqual(result['state'],'UNKNOWN')
        self.assertEqual(m.listing(self.req())['items'],[])
        self.error(ErrorCode.NOT_FOUND,m.detail,self.req(),auction.pk)
        result=stock.reconcile(self.req(self.seller),auction.pk)
        self.assertEqual(result['state'],'HELD')
        stock.reconcile(self.req(self.seller),auction.pk)
        self.assertEqual(self.reserve_count,1)
        self.assertEqual(Event.objects.filter(action='PUBLISH_CREDIT').count(),1)

    def test_cancel_unknown_reservation_creates_terminal_proof_and_replays(self):
        self.lose_response=True
        self.publish();auction=Auction.objects.get()
        self.assertEqual(stock.reconcile(self.req(self.seller),auction.pk,cancel=True)['state'],'RELEASED')
        self.assertEqual(stock.reconcile(self.req(self.seller),auction.pk,cancel=True)['state'],'RELEASED')
        auction.refresh_from_db();self.assertEqual(auction.status,'UNSOLD')
        self.assertEqual(m.listing(self.req())['items'],[])
        self.lose_response=False
        self.assertEqual(self.publish()['state'],'HELD')
        self.assertEqual(self.reserve_count,2)

    def test_expired_unsold_releases_only_after_native_confirmation(self):
        self.publish();auction=Auction.objects.get()
        auction.ends_at=timezone.now()-timedelta(seconds=1);auction.save(update_fields=['ends_at'])
        from .credit_deadlines import advance_due
        self.assertEqual(advance_due(),1)
        lease=Lease.objects.get();self.assertTrue(lease.release_requested)
        self.assertEqual(self.release_count,0)
        stock.maintain();lease.refresh_from_db()
        self.assertEqual(lease.state,'RELEASED')
        self.assertEqual(self.release_count,1)
        stock.maintain();self.assertEqual(self.release_count,1)

    def test_wrong_owner_stale_revision_and_unaccepted_terms_never_call_native(self):
        self.error(ErrorCode.AUTH_FORBIDDEN,self.publish,request=self.req())
        self.error(ErrorCode.CONFLICT,self.publish,expected_revision=999)
        self.error(ErrorCode.VALIDATION_REQUIRED,self.publish,accepted_terms=False)
        self.error(ErrorCode.VALIDATION_INVALID,self.publish,compensation_limit='106')
        self.assertEqual(self.reserve_count,0)
        self.assertFalse(Lease.objects.exists())

    def test_malformed_or_wrong_quantity_native_proof_cannot_activate_auction(self):
        self.lose_response=True;self.publish();lease=Lease.objects.get()
        self.native_holds[str(lease.reference)]['stocks']=[{'quantity':2}]
        stock.reconcile(self.req(self.seller),lease.auction_id)
        lease.refresh_from_db();self.assertEqual(lease.state,'UNKNOWN')
        self.assertIsNone(lease.published_at)
        self.assertEqual(self.reserve_count,1)

    def test_catalog_edits_and_direct_order_preflight_cannot_bypass_active_obligation(self):
        self.publish()
        from apps.catalog.management import scoped_product
        self.error(ErrorCode.CONFLICT,scoped_product,self.seller,self.product.pk,True)
        lease=Lease.objects.get();self.native_holds[str(lease.reference)]['reservationEnabled']=False
        self.error(ErrorCode.ORDER_INTEGRATION_UNREADY,stock.ensure_reservation_settings)

    def test_management_counts_filters_and_private_native_reference_projection(self):
        from . import inventory
        self.publish();lease=Lease.objects.get()
        self.assertEqual(inventory.intents(self.req(self.seller),search='album')['totalCount'],1)
        self.assertEqual(inventory.intents(self.req(self.seller),search='absent')['totalCount'],0)
        self.assertEqual(inventory.intents(self.req(self.seller),needs_review=False)['totalCount'],1)
        self.error(ErrorCode.NOT_FOUND,inventory.intent_detail,self.req(),lease.auction_id)
        self.assertEqual(inventory.intent_detail(self.req(self.seller),lease.auction_id)['eventCount'],1)
        self.error(ErrorCode.VALIDATION_INVALID,inventory.intents,self.req(self.seller),created_from=timezone.now(),created_until=timezone.now()-timedelta(days=1))
        from django.conf import settings
        warehouse=str(uuid4())
        payload=dict(channel=settings.SALEOR_CHANNEL,currency='VND',trackInventory=True,preorder=False,
            observedAt=timezone.now().isoformat(),stocks=[dict(stockId='stock',warehouseId=warehouse,onHand=3,allocated=0,reserved=1,available=2)],
            sources=[dict(cursor='R:1',kind='AUCTION',state='HELD',sourceReference=str(lease.reference),warehouseId=warehouse,
                quantity=1,createdAt=timezone.now().isoformat(),expiresAt=None,unselectedPrivateContact='must not escape')],
            totalCount=1,hasNextPage=False,endCursor=None)
        self.provider_stock.side_effect=None;self.provider_stock.return_value=payload
        result=inventory.get(self.req(self.seller),self.product.pk)
        source=result['sources'][0]
        self.assertEqual(source['sourceId'],str(lease.auction_id))
        self.assertNotIn('sourceReference',source);self.assertNotIn('unselectedPrivateContact',source)
        self.assertIsNone(source['expiresAt']);self.assertIsNotNone(source['businessDeadline'])
        self.error(ErrorCode.AUTH_FORBIDDEN,inventory.get,self.req(),self.product.pk)

    def test_seller_without_a_profile_wallet_cannot_publish_a_credit_obligation(self):
        from apps.fuzcake.models import Persona
        Persona.objects.filter(user=self.seller).delete()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.publish)
        self.assertEqual(self.reserve_count,0)
        self.assertFalse(Lease.objects.exists())

    def test_lost_response_cannot_downgrade_a_reservation_already_proven_by_worker(self):
        def response(operation,reference,**values):
            result=self.native_stock(operation,reference,**values)
            if operation=='RESERVE':
                stock.observe(Lease.objects.get(reference=reference).pk,result)
                raise DomainError(ErrorCode.UPSTREAM_NETWORK)
            return result
        self.provider_stock.side_effect=response
        self.assertEqual(self.publish()['state'],'HELD')
        self.assertIsNotNone(Lease.objects.get().published_at)
        self.assertEqual(self.reserve_count,1)

    def test_late_held_snapshot_cannot_resurrect_a_released_reservation(self):
        self.publish();lease=Lease.objects.get();old=lease.snapshot
        auction=Auction.objects.get()
        m.command(self.req(self.seller),auction.pk,'CLOSE_UNSOLD',auction.revision,uuid4(),False)
        stock.reconcile(self.req(self.seller),auction.pk)
        self.assertEqual(stock.observe(lease.pk,old).state,'RELEASED')
        self.assertEqual(Lease.objects.get().snapshot['state'],'RELEASED')
