# SPDX-License-Identifier: AGPL-3.0-only
"""Privacy, categories, stable pagination, durable delivery and real domain integrations."""
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.test import TestCase,override_settings
from django.utils import timezone
from apps.accounts.models import User
from apps.stores.models import Store, SellerApplication, SellerApplicationEvent
from apps.catalog.models import Favorite,ManagedProduct
from apps.core.errors import DomainError,ErrorCode
from apps.auctions.models import MarketplaceAuction,MarketplaceBid,MarketplaceOffer
from .models import Notification,NotificationEvent as Event,Subscription,StoreNews,ProductObservation
from . import services as s,tasks


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NotificationTests(TestCase):
    def setUp(self):
        self.buyer=User.objects.create_user(username='notify_buyer',email='buyer@example.test',display_name='Buyer',password=None)
        self.other=User.objects.create_user(username='notify_other',email='other@example.test',display_name='Other',password=None)
        self.seller=User.objects.create_user(username='notify_seller',email='seller@example.test',display_name='Seller',role='SELLER',password=None)
        self.admin=User.objects.create_superuser(username='notify_admin',email='admin@example.test',display_name='Admin',password=None)
        self.store=Store.objects.create(owner=self.seller,name='Followed Shop',slug='followed-shop',country='VN')
        self.product=ManagedProduct.objects.create(store=self.store,saleor_id='product-1',name='Card',slug='card',sku='CARD',price=100,product_type_id='pt',created_by=self.seller,updated_by=self.seller,sync_status='READY',expected_currency='VND')
        self.public={'id':'product-1','name':'Card','price_from':{'amount':'100','currency':'VND'},'media':[],'variants':[]}

    def req(self,user=None):return SimpleNamespace(user=user or self.buyer)

    def event(self,key='one',category='ORDERS',users=None):
        return s.emit(key,category,'TEST_EVENT','Safe update','Open the record for details.','/account',{'users':users if users is not None else [self.buyer.pk]})

    def auction(self):
        now=timezone.now()
        return MarketplaceAuction.objects.create(owner=self.seller,product=self.product,title='Card auction',terms='Published terms',currency='VND',starting_price=100,bid_increment=10,
            buyer_fee=5,guarantee_amount=0,starts_at=now-timedelta(hours=2),ends_at=now-timedelta(hours=1),payment_hours=1,product_snapshot={'name':'Card'})

    def test_outbox_is_atomic_deduplicated_and_checkpointed(self):
        self.event(users=[self.buyer.pk,self.other.pk,self.seller.pk])
        self.event(users=[self.buyer.pk,self.other.pk,self.seller.pk])
        self.assertEqual(Event.objects.count(),1)
        s.dispatch(limit=1,batch_size=1)
        self.assertEqual(Notification.objects.count(),1)
        s.dispatch(limit=10,batch_size=1);s.dispatch()
        self.assertEqual(Notification.objects.count(),3)
        self.assertIsNotNone(Event.objects.get().delivered_at)
        try:
            with transaction.atomic():
                self.event('rolled-back');raise ValueError()
        except ValueError:pass
        self.assertFalse(Event.objects.filter(key='rolled-back').exists())

    def test_inbox_and_read_commands_are_owner_scoped(self):
        self.event();s.dispatch();n=Notification.objects.get()
        self.assertEqual(s.inbox(self.req(self.other))['items'],[])
        with self.assertRaises(DomainError):s.mark_read(self.req(self.other),n.pk)
        with self.assertRaises(DomainError):s.summary(self.req(AnonymousUser()))
        s.mark_read(self.req(),n.pk);n.refresh_from_db();stamp=n.read_at
        s.mark_read(self.req(),n.pk);n.refresh_from_db();self.assertEqual(n.read_at,stamp)
        s.mark_read(self.req(),n.pk,False);self.assertEqual(s.summary(self.req())['unread_count'],1)

    def test_category_catalog_counts_preferences_and_validation(self):
        self.event();self.event('auction','AUCTIONS');s.dispatch()
        cats={c['id']:c for c in s.categories(self.req())}
        self.assertEqual(set(cats),s.CATEGORY_IDS);self.assertEqual(cats['AUCTIONS']['unread_count'],1)
        s.preference(self.req(),'AUCTIONS',False);self.event('muted','AUCTIONS');s.dispatch()
        self.assertEqual(Notification.objects.count(),2)
        self.assertEqual(len(s.inbox(self.req(),category='ORDERS')['items']),1)
        with self.assertRaises(DomainError):s.preference(self.req(),'made-up',True)
        with self.assertRaises(DomainError):s.inbox(self.req(),category='made-up')
        with self.assertRaises(DomainError):s.inbox(self.req(),first=51)

    def test_mark_all_respects_category_and_snapshot_cutoff(self):
        self.event();self.event('auction','AUCTIONS');s.dispatch()
        cutoff=s.summary(self.req())['latest_id'];self.event('later');s.dispatch()
        s.mark_all(self.req(),cutoff,'ORDERS')
        self.assertEqual(Notification.objects.filter(read_at__isnull=True).count(),2)
        self.assertIsNotNone(Notification.objects.get(event__key='one').read_at)

    def test_cursor_binds_owner_filters_and_sort_and_uses_occurrence_time(self):
        oldest=self.event('old');newest=self.event('new');s.dispatch()
        # IDs and source timestamps can diverge after an outbox backlog; sort by occurrence time.
        Event.objects.filter(pk=newest.pk).update(created_at=oldest.created_at-timedelta(days=1))
        first=s.inbox(self.req(),first=1);self.assertEqual(first['items'][0].event_id,oldest.pk)
        cursor=first['end_cursor'];second=s.inbox(self.req(),first=1,after=cursor)
        self.assertEqual(second['items'][0].event_id,newest.pk)
        with self.assertRaises(DomainError):s.inbox(self.req(self.other),after=cursor)
        with self.assertRaises(DomainError):s.inbox(self.req(),after=cursor,sort='OLDEST')
        with self.assertRaises(DomainError):s.inbox(self.req(),after='bad-cursor')
        s.mark_read(self.req(),first['items'][0].pk)
        unread=s.inbox(self.req(),sort='UNREAD_FIRST',first=1)
        self.assertEqual(unread['items'][0].event_id,newest.pk)
        self.assertEqual(s.inbox(self.req(),sort='UNREAD_FIRST',after=unread['end_cursor'])['items'][0].event_id,oldest.pk)

    def test_shop_follow_and_news_replay_and_no_retroactive_delivery(self):
        req=self.req();s.set_subscription(req,'STORE',str(self.store.pk),True)
        nonce=uuid.uuid4();s.publish_news(self.req(self.seller),'Shop launch','A public update.',nonce)
        s.publish_news(self.req(self.seller),'Shop launch','A public update.',nonce)
        self.assertEqual(StoreNews.objects.count(),1)
        # Following after publication cannot receive the historical update.
        s.set_subscription(self.req(self.other),'STORE',str(self.store.pk),True)
        s.dispatch();self.assertEqual(Notification.objects.filter(user=self.buyer).count(),1)
        self.assertEqual(Notification.objects.filter(user=self.other).count(),0)
        with self.assertRaises(DomainError):s.publish_news(self.req(self.buyer),'Unauthorized','Text',uuid.uuid4())
        with self.assertRaises(DomainError):s.publish_news(self.req(self.seller),'Changed title','A public update.',nonce)
        row=StoreNews.objects.get()
        with self.assertRaises(DomainError):s.withdraw_news(self.req(self.other),row.pk)
        s.withdraw_news(self.req(self.seller),row.pk)
        self.assertEqual(s.news(self.req(AnonymousUser()),self.store.pk)['items'],[])

    def test_unfollow_before_delivery_suppresses_pending_shop_news(self):
        s.set_subscription(self.req(),'STORE',str(self.store.pk),True)
        s.publish_news(self.req(self.seller),'News','Body',uuid.uuid4())
        s.set_subscription(self.req(),'STORE',str(self.store.pk),False);s.dispatch()
        self.assertEqual(Notification.objects.count(),0)
        with self.assertRaises(DomainError):s.set_subscription(self.req(),'STORE','9999999999999999999999999',True)

    def test_favorite_and_explicit_product_follow_deliver_once_and_provider_failure_is_not_unavailability(self):
        with patch('apps.catalog.schema.CatalogQuery.resolve_product',return_value=self.public):
            s.set_subscription(self.req(),'PRODUCT','product-1',True)
        Favorite.objects.create(user=self.buyer,product_id='product-1')
        changed={**self.public,'price_from':{'amount':'90','currency':'VND'}}
        with patch('apps.catalog.schema.CatalogQuery.resolve_product',return_value=changed):tasks.observe_notification_products()
        s.dispatch();self.assertEqual(Notification.objects.count(),1)
        before=Event.objects.count()
        with patch('apps.catalog.schema.CatalogQuery.resolve_product',side_effect=DomainError(ErrorCode.PROVIDER_UNAVAILABLE)):tasks.observe_notification_products()
        self.assertEqual(Event.objects.count(),before)
        s.observe_product('product-1',None);s.dispatch();self.assertEqual(Notification.objects.count(),2)
        # A second subscriber cannot reset the shared baseline or erase a later change.
        s.observe_product('product-1',self.public,baseline=True)
        self.assertFalse(ProductObservation.objects.get().available)

    def test_auction_clock_notifies_winner_owner_and_participants_and_is_idempotent(self):
        a=self.auction();MarketplaceBid.objects.create(auction=a,bidder=self.buyer,amount=100,guarantee_accepted=True)
        s.set_subscription(self.req(self.other),'AUCTION',str(a.pk),True)
        tasks.advance_notification_auctions();tasks.advance_notification_auctions();s.dispatch()
        a.refresh_from_db();self.assertEqual(a.status,'AWAITING_PAYMENT')
        winner=Notification.objects.filter(user=self.buyer,event__kind='AUCTION_OFFER_PAYMENT_DUE')
        self.assertEqual(winner.count(),1)
        self.assertTrue(Notification.objects.filter(user=self.other,event__kind='AUCTION_CLOSED').exists())
        self.assertFalse(Notification.objects.filter(user=self.other,event__kind__startswith='AUCTION_OFFER_').exists())
        self.assertEqual(Notification.objects.filter(user=self.seller,event__kind='AUCTION_OFFER_PAYMENT_DUE').count(),1)

    def test_seller_application_notifies_applicant_and_authorized_admin_only(self):
        app=SellerApplication.objects.create(user=self.buyer,store_name='Proposed Shop',legal_name='Private Legal Name')
        SellerApplicationEvent.objects.create(application=app,actor=self.buyer,action='SUBMITTED',status='PENDING',revision=1,submission_version=1)
        s.dispatch()
        self.assertEqual(set(Notification.objects.values_list('user_id',flat=True)),{self.buyer.pk,self.admin.pk})
        self.assertNotIn('Private Legal Name',Event.objects.get().body)
        self.assertEqual(Notification.objects.get(user=self.buyer).target,'/seller')
        self.assertEqual(Notification.objects.get(user=self.admin).target,'/admin')

    def test_retention_preserves_pending_outbox(self):
        delivered=self.event();pending=self.event('pending')
        Event.objects.filter(pk=delivered.pk).update(delivered_at=timezone.now())
        Event.objects.update(created_at=timezone.now()-timedelta(days=91))
        s.prune();self.assertFalse(Event.objects.filter(pk=delivered.pk).exists());self.assertTrue(Event.objects.filter(pk=pending.pk).exists())

    def test_graphql_contract_defaults_and_ownership_errors(self):
        from apps.core.schema import schema
        self.event();s.dispatch();n=Notification.objects.get()
        query='{notificationCategories{id unreadCount} myNotifications{items{id category title readAt} hasNextPage} myNotificationSummary{unreadCount}}'
        result=schema.execute(query,context_value=self.req());self.assertIsNone(result.errors);self.assertEqual(result.data['myNotificationSummary']['unreadCount'],1)
        self.assertNotIn('owner',str(result.data))
        mutation='mutation($id:ID!){markNotificationRead(id:$id){ok errors{code}}}'
        response=schema.execute(mutation,variable_values={'id':str(n.pk)},context_value=self.req(self.other))
        self.assertIsNone(response.errors);self.assertFalse(response.data['markNotificationRead']['ok'])

    def test_signed_media_url_rotation_is_not_a_product_update(self):
        first={**self.public,'thumbnail_url':'https://cdn.example.test/media/card.jpg?signature=one'}
        second={**self.public,'thumbnail_url':'https://cdn.example.test/media/card.jpg?signature=two'}
        s.observe_product('product-1',first,baseline=True)
        s.observe_product('product-1',second)
        self.assertEqual(Event.objects.filter(category='PRODUCTS').count(),0)

    def test_news_graphql_replay_reports_existing_withdrawn_record_without_republishing(self):
        from apps.core.schema import schema
        nonce=str(uuid.uuid4())
        query='mutation($ref:UUID!){publishMyStoreNews(title:"News",body:"Public body",clientReference:$ref){ok changed news{id published} errors{code}}}'
        first=schema.execute(query,variable_values={'ref':nonce},context_value=self.req(self.seller))
        self.assertIsNone(first.errors)
        result=first.data['publishMyStoreNews'];self.assertTrue(result['changed'])
        s.withdraw_news(self.req(self.seller),result['news']['id'])
        replay=schema.execute(query,variable_values={'ref':nonce},context_value=self.req(self.seller))
        self.assertFalse(replay.data['publishMyStoreNews']['changed'])
        self.assertFalse(replay.data['publishMyStoreNews']['news']['published'])
        self.assertEqual(StoreNews.objects.count(),1)

    def test_disabled_feature_has_no_new_outbox_and_rejects_api(self):
        from copy import deepcopy
        from django.conf import settings
        policy=deepcopy(settings.POLICY);policy['notifications']['enabled']=False
        with self.settings(POLICY=policy):
            self.assertIsNone(self.event())
            with self.assertRaises(DomainError):s.summary(self.req())
            self.assertEqual(tasks.deliver_notifications(),0)


from apps.commerce.tests.test_orders import OrderFixture
from apps.commerce import orders
from apps.commerce.models import OrderSellerEntitlement, SellerOrderWork, SellerOrderWorkEvent


class NotificationOrderIntegrationTests(OrderFixture,TestCase):
    def test_native_refresh_emits_only_semantic_changes_and_background_reads_do_not_create_orders(self):
        placement=self.place();key=f"order:{placement['id']}:"
        self.assertEqual(Event.objects.filter(key__startswith=key).count(),1)
        orders.refresh(self.req(),placement['id'])
        self.assertEqual(Event.objects.filter(key__startswith=key).count(),1)
        self.native_orders[self.checkout_id].update(status='FULFILLED',updatedAt=timezone.now().isoformat())
        tasks.observe_notification_orders();s.dispatch()
        self.assertEqual(Event.objects.filter(key__startswith=key).count(),2)
        self.assertEqual(Notification.objects.filter(user=self.other).count(),0)
        self.assertEqual(self.create_count,1)

    def test_preparation_notice_never_leaks_another_seller_slice_or_internal_note(self):
        placement=self.place()
        sellers=[User.objects.create_user(username=f'work_seller{i}',email=f's{i}@example.test',display_name='Seller',role='SELLER',password=None) for i in range(2)]
        stores=[Store.objects.create(owner=u,name=f'Shop {i}',slug=f'work-shop-{i}') for i,u in enumerate(sellers)]
        ents=[OrderSellerEntitlement.objects.create(placement_id=placement['id'],store=store,seller=store.owner,quantity=1) for store in stores]
        work=SellerOrderWork.objects.create(entitlement=ents[0],mode='MANUAL',status='ACCEPTED',snapshot_digest='a'*64,snapshot={},observed_at=timezone.now())
        event=SellerOrderWorkEvent.objects.create(work=work,actor=sellers[0],client_reference=uuid.uuid4(),digest='b'*64,revision=1,snapshot_revision=1,snapshot={},status='ACCEPTED',internal_note='A PRIVATE STAFF NOTE')
        s.dispatch()
        notices=Notification.objects.filter(event__key=f'seller-work:{event.pk}')
        self.assertEqual(set(notices.values_list('user_id',flat=True)),{self.user.pk,sellers[0].pk})
        self.assertNotIn('PRIVATE STAFF NOTE',Event.objects.get(key=f'seller-work:{event.pk}').body)
