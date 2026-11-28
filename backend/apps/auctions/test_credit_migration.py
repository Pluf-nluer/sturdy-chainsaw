# SPDX-License-Identifier: AGPL-3.0-only
"""Upgrade preserves old credit obligations and never invents native reservations."""
from datetime import timedelta
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class CreditAuctionMigrationTests(TransactionTestCase):
    def test_upgrade_keeps_legacy_credit_and_blocks_reverse_after_native_intent(self):
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        old=[('auctions','0012_credit_offer_review_permission'),
             ('commerce','0026_wallet_order_payments')]
        try:
            executor.migrate(old)
            apps=MigrationExecutor(connection).loader.project_state(old).apps
            User=apps.get_model('accounts','User');Store=apps.get_model('stores','Store')
            Product=apps.get_model('catalog','ManagedProduct');Auction=apps.get_model('auctions','MarketplaceAuction')
            Wallet=apps.get_model('fuzcake','Wallet');Hold=apps.get_model('auctions','AuctionCreditHold')
            seller=User.objects.create(username='migration_seller',email='migration-seller@example.test',password='!',display_name='Seller',role='SELLER')
            buyer=User.objects.create(username='migration_buyer',email='migration-buyer@example.test',password='!',display_name='Buyer')
            store=Store.objects.create(owner=seller,name='Migration shop',slug='migration-auction-shop')
            product=Product.objects.create(store=store,name='Preserved lot',slug='preserved-lot',sku='PRESERVED-LOT',price=100,
                product_type_id='type',created_by=seller,updated_by=seller)
            now=timezone.now()
            auction=Auction.objects.create(owner=seller,product=product,title='Legacy credit obligation',terms='Preserved legacy credit terms.',
                credit_policy='BID_TOTAL',currency='VND',starting_price=100,bid_increment=10,starts_at=now,ends_at=now+timedelta(hours=1))
            wallet=Wallet.objects.create(user=buyer,balance=1000,held_balance=130)
            hold=Hold.objects.create(auction=auction,wallet=wallet,amount=100)
            MigrationExecutor(connection).migrate(latest)
            from .models import MarketplaceAuction,MarketplaceStockReservation,AuctionCreditHold
            from apps.fuzcake.models import Wallet as CurrentWallet
            upgraded=MarketplaceAuction.objects.get(pk=auction.pk)
            self.assertEqual((upgraded.policy_version,upgraded.compensation_limit),('1.0.0',0))
            self.assertEqual((CurrentWallet.objects.get(pk=wallet.pk).balance,CurrentWallet.objects.get(pk=wallet.pk).held_balance),(1000,130))
            self.assertEqual(AuctionCreditHold.objects.get(pk=hold.pk).amount,100)
            self.assertFalse(MarketplaceStockReservation.objects.exists())
            MarketplaceStockReservation.objects.create(auction=upgraded,channel_slug='preserved',variant_id='preserved',state='UNKNOWN')
            with self.assertRaisesMessage(RuntimeError,'Auction obligations exist'):
                MigrationExecutor(connection).migrate([('auctions','0012_credit_offer_review_permission')])
        finally:
            MigrationExecutor(connection).migrate(latest)
