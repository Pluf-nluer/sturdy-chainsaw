# SPDX-License-Identifier: AGPL-3.0-only
"""Bidding, postpaid simulation and SCO must agree across sessions and retries."""
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError
from . import marketplace as api
from .models import MarketplaceAuction as Auction, MarketplaceOffer as Offer, MarketplaceBid as Bid


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MarketplaceTests(TestCase):
    def setUp(self):
        self.seller=User.objects.create_user(username='seller_test',email='seller@example.test',display_name='Seller',role='SELLER',password='Test-strong-pass-2026!')
        self.buyers=[User.objects.create_user(username=f'buyer_{i}',email=f'buyer{i}@example.test',display_name=f'Buyer {i}',password='Test-strong-pass-2026!') for i in range(3)]
        self.store=Store.objects.create(owner=self.seller,name='Test Shop',slug='test-shop',country='VN')
        self.product=ManagedProduct.objects.create(store=self.store,saleor_id='p1',name='Card',slug='card',sku='card',price=100,product_type_id='pt',created_by=self.seller,updated_by=self.seller,sync_status='READY',expected_currency='VND')
        self.now=timezone.now()
        self.input=dict(title='A card auction',terms='Published fees and SCO terms.',currency='VND',starting_price='100',bid_increment='10',buyer_fee='5',guarantee_amount='20',starts_at=(self.now-timedelta(minutes=1)).isoformat(),ends_at=(self.now+timedelta(hours=1)).isoformat(),payment_hours=1)
        self.catalog=patch.object(api.CatalogQuery,'resolve_product',return_value={'thumbnail_url':'/media/card.jpg','media':[{'url':'/media/card.jpg'}]})
        self.catalog.start();self.addCleanup(self.catalog.stop)
        self.create_nonce=uuid.uuid4()
        self.row=api.create(self.req(self.seller),self.product.pk,self.input,self.create_nonce,True)

    def req(self,user): return SimpleNamespace(user=user)

    def command(self,user,action,**extra):
        current=api.detail(self.req(user),self.row['id'])
        return api.command(self.req(user),self.row['id'],action,current['revision'],uuid.uuid4(),True,**extra)

    def bid(self,index,value): return self.command(self.buyers[index],'BID',value=value,terms_accepted=True,guarantee_accepted=True)

    def end(self):
        self.clock=self.enterContext(patch.object(api.timezone,'now',return_value=self.now+timedelta(hours=1,minutes=1)))
        return api.detail(self.req(self.seller),self.row['id'])

    def winner_expired(self):
        self.end()
        self.clock.return_value=self.now+timedelta(hours=3)

    def test_bids_close_with_correct_winner_and_fee(self):
        self.bid(0,'100');self.bid(1,'120')
        self.end()
        a=api.detail(self.req(self.buyers[1]),self.row['id'])
        self.assertEqual(a['myOffer']['total'],'125.00')
        self.assertEqual(a['myOffer']['status'],'PAYMENT_DUE')
        self.assertFalse(a['realFundsHeld']);self.assertFalse(a['inventoryReserved'])
        self.assertIsNone(api.detail(self.req(self.buyers[0]),self.row['id'])['myOffer'])

    def test_payment_requires_winner_and_is_replay_safe(self):
        self.bid(0,'100');self.end()
        a=api.detail(self.req(self.buyers[0]),self.row['id'])
        kwargs=dict(id=a['id'],action='PAY_SIMULATED',expected_revision=a['revision'],client_reference=uuid.uuid4(),simulation_accepted=True,offer_id=a['myOffer']['id'])
        with self.assertRaises(DomainError): api.command(self.req(self.buyers[1]),**kwargs)
        self.assertEqual(api.command(self.req(self.buyers[0]),**kwargs)['status'],'PAID_SIMULATED')
        self.assertEqual(api.command(self.req(self.buyers[0]),**kwargs)['status'],'PAID_SIMULATED')
        self.assertEqual(Offer.objects.filter(status='PAID_SIMULATED').count(),1)

    def test_sco_own_bid_decline_no_penalty_then_next_invitation(self):
        self.bid(0,'100');self.bid(1,'110');self.bid(0,'120');self.bid(2,'130')
        self.winner_expired()
        self.command(self.seller,'RESOLVE_FAILURE',reason='Nonpayment reviewed; no open dispute.')
        self.command(self.seller,'INVITE_SCO')
        a=api.detail(self.req(self.buyers[0]),self.row['id'])
        self.assertEqual(a['myOffer']['kind'],'SCO');self.assertEqual(a['myOffer']['amount'],'120.00')
        self.assertEqual(a['myOffer']['status'],'OFFERED')
        self.command(self.buyers[0],'DECLINE_SCO',offer_id=a['myOffer']['id'])
        self.command(self.seller,'INVITE_SCO')
        b=api.detail(self.req(self.buyers[1]),self.row['id'])
        self.assertEqual(b['myOffer']['amount'],'110.00')
        with self.assertRaises(DomainError): self.command(self.buyers[1],'ACCEPT_SCO',offer_id=b['myOffer']['id'])
        self.command(self.buyers[1],'ACCEPT_SCO',offer_id=b['myOffer']['id'],terms_accepted=True,guarantee_accepted=True)
        paid=self.command(self.buyers[1],'PAY_SIMULATED',offer_id=b['myOffer']['id'])
        self.assertEqual(paid['status'],'PAID_SIMULATED')
        self.assertEqual(Offer.objects.get(buyer=self.buyers[0]).status,'DECLINED')

    def test_no_early_sco_or_unreviewed_default(self):
        self.bid(0,'100');self.end()
        with self.assertRaises(DomainError): self.command(self.seller,'RESOLVE_FAILURE',reason='Reviewed')
        with self.assertRaises(DomainError): self.command(self.seller,'INVITE_SCO')
        self.clock.return_value=self.now+timedelta(hours=3)
        with self.assertRaises(DomainError): self.command(self.buyers[0],'RESOLVE_FAILURE',reason='Reviewed default')
        with self.assertRaises(DomainError): self.command(self.seller,'RESOLVE_FAILURE',reason='x')

    def test_expired_sco_does_not_auto_promote_anyone(self):
        self.bid(0,'100');self.bid(1,'110');self.winner_expired()
        self.command(self.seller,'RESOLVE_FAILURE',reason='Review complete; no unresolved dispute.')
        self.command(self.seller,'INVITE_SCO')
        self.clock.return_value=self.now+timedelta(hours=5)
        a=api.detail(self.req(self.buyers[0]),self.row['id'])
        self.assertEqual(a['myOffer']['status'],'EXPIRED');self.assertEqual(a['status'],'SCO_READY')
        self.assertEqual(self.command(self.seller,'INVITE_SCO')['status'],'UNSOLD')

    def test_owner_guests_missing_consent_and_invalid_amounts_rejected(self):
        for user in (self.seller,AnonymousUser()):
            with self.assertRaises(DomainError): self.command(user,'BID',value='100',terms_accepted=True,guarantee_accepted=True)
        for value in ('NaN','Infinity','-1','100.1','105','9e50'):
            with self.assertRaises(DomainError): self.bid(0,value)
        with self.assertRaises(DomainError): self.command(self.buyers[0],'BID',value='100')
        self.assertEqual(Bid.objects.count(),0)

    def test_stale_revision_and_nonce_mismatch_do_not_duplicate_bid(self):
        a=api.detail(self.req(self.buyers[0]),self.row['id'])
        kwargs=dict(id=a['id'],action='BID',expected_revision=a['revision'],client_reference=uuid.uuid4(),simulation_accepted=True,value='100',terms_accepted=True,guarantee_accepted=True)
        api.command(self.req(self.buyers[0]),**kwargs)
        api.command(self.req(self.buyers[0]),**kwargs)
        with self.assertRaises(DomainError): api.command(self.req(self.buyers[0]),**{**kwargs,'value':'110'})
        with self.assertRaises(DomainError): api.command(self.req(self.buyers[1]),**{**kwargs,'client_reference':uuid.uuid4(),'value':'110'})
        self.assertEqual(Bid.objects.count(),1)

    def test_owner_scope_duplicate_product_and_create_retry(self):
        nonce=uuid.uuid4()
        # Existing active product cannot be published in a second auction.
        with self.assertRaises(DomainError): api.create(self.req(self.seller),self.product.pk,self.input,nonce,True)
        with self.assertRaises(DomainError): api.create(self.req(self.buyers[0]),self.product.pk,self.input,nonce,True)
        self.assertEqual(Auction.objects.count(),1)

    def test_create_nonce_replays_exactly_and_rejects_changed_input(self):
        self.assertEqual(api.create(self.req(self.seller),self.product.pk,self.input,self.create_nonce,True)['id'], self.row['id'])
        with self.assertRaises(DomainError):
            api.create(self.req(self.seller),self.product.pk,{**self.input,'title':'Different title'},self.create_nonce,True)
        self.assertEqual(Auction.objects.count(),1)

    def test_deployment_gate_can_disable_auction_reads_and_mutations(self):
        from copy import deepcopy
        from django.conf import settings
        policy=deepcopy(settings.POLICY);policy['marketplace_auctions']['enabled']=False
        with self.settings(POLICY=policy):
            with self.assertRaises(DomainError): api.listing(self.req(AnonymousUser()))
            with self.assertRaises(DomainError): self.bid(0,'100')

    def test_no_bid_ends_unsold_and_late_bids_rejected(self):
        self.assertEqual(self.end()['status'],'UNSOLD')
        with self.assertRaises(DomainError): self.bid(0,'100')

    def test_private_offers_hidden_and_disabled_store_cannot_bid(self):
        self.bid(0,'100');self.end()
        a=api.detail(self.req(AnonymousUser()),self.row['id'])
        self.assertEqual(a['offers'],[]);self.assertIsNone(a['myOffer']);self.assertIsNone(a['myBid'])
        self.store.is_suspended=True;self.store.save()
        with self.assertRaises(DomainError): self.command(self.buyers[0],'PAY_SIMULATED',offer_id=Offer.objects.get().pk)

    def test_graphql_enum_and_contract(self):
        from apps.core.schema import schema
        result=schema.execute('mutation($id:UUID!,$ref:UUID!){actOnMarketplaceAuction(id:$id,action:BID,expectedRevision:1,clientReference:$ref,simulationAccepted:true,value:"100",termsAccepted:true,guaranteeAccepted:true){ok errors{code} auction}}',variable_values={'id':self.row['id'],'ref':str(uuid.uuid4())},context_value=self.req(self.buyers[0]))
        self.assertIsNone(result.errors)
        self.assertTrue(result.data['actOnMarketplaceAuction']['ok'])
