# SPDX-License-Identifier: AGPL-3.0-only
"""Seed retry, namespace protection and wallet privacy regressions."""
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.core.management.base import CommandError
from apps.accounts.models import User
from .accounts import seed_accounts
from .models import Persona, Wallet, WalletEntry


@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FuzcakeAccountsTests(TestCase):
    passwords = {'CUSTOMER':'Customer-password-537!','SELLER':'Seller-password-629!','ADMIN':'Admin-password-918!'}

    def test_repeatable_seed_preserves_balance_customizations_and_roles(self):
        self.assertEqual(seed_accounts(self.passwords), 200)
        self.assertEqual(Persona.objects.count(), 200)
        self.assertEqual(User.objects.filter(role='ADMIN').count(), 1)
        self.assertEqual(WalletEntry.objects.count(), 200)
        self.assertEqual(User.objects.filter(store__isnull=False).count(), 40)
        self.assertFalse(Wallet.objects.filter(balance__lt=10000000).exists())
        self.assertFalse(Wallet.objects.filter(balance__gt=50000000).exists())
        user = User.objects.get(username='fuzcake_001')
        row = Wallet.objects.get(user=user);row.balance=1234567;row.held_balance=200000;row.save()
        user.display_name='Updated name';user.save()
        seed_accounts(self.passwords)
        row.refresh_from_db();user.refresh_from_db()
        self.assertEqual(row.balance, 1234567)
        self.assertEqual(row.held_balance, 200000)
        self.assertEqual(user.display_name, 'Updated name')
        self.assertEqual(WalletEntry.objects.count(), 200)
        self.client.force_login(user)
        response = self.client.get('/api/fuzcake/wallet/')
        self.assertEqual(response.json()['balance'], '1234567')
        self.assertNotIn('user', response.json())
        self.assertEqual(self.client.get('/api/fuzcake/wallet/?user=200').json()['balance'], '1234567')
        with override_settings(FUZCAKE_ENABLED=False):
            self.assertEqual(self.client.get('/api/fuzcake/wallet/').status_code,404)
            from apps.accounts.backends import LocalAwareBackend
            self.assertFalse(LocalAwareBackend().user_can_authenticate(user))

    def test_public_fixtures_are_repeatable_and_preserve_later_edits(self):
        from .content import seed_content
        from .models import CommunityPost, CommunityComment
        from apps.commerce.models import StoreDeliveryOption
        seed_accounts(self.passwords)
        self.assertEqual(seed_content(),12)
        self.assertEqual(CommunityPost.objects.count(),12)
        self.assertEqual(CommunityComment.objects.count(),30)
        self.assertEqual(StoreDeliveryOption.objects.filter(carrier_code='FUZCAKE_DELIVERY').count(),40)

        self.assertEqual(StoreDeliveryOption.objects.filter(carrier_code='SWEETLEMON_DELIVERY').count(),40)
        self.assertEqual(StoreDeliveryOption.objects.filter(carrier_code='ULTRAFAZT_DELIVERY').count(),40)
        import copy
        from types import SimpleNamespace
        from django.conf import settings
        from apps.commerce import seller_delivery
        policy=copy.deepcopy(settings.POLICY);policy['seller_delivery']['enabled']=True
        with override_settings(POLICY=policy):
            seller=Persona.objects.select_related('user').get(index=161).user
            published=seller_delivery.mine(SimpleNamespace(user=seller))
            self.assertEqual(len(published['items']),3)
            self.assertEqual({item['carrier']['code'] for item in published['items']},set(seller_delivery.FUZCAKE_CARRIERS))

        post=CommunityPost.objects.first();post.title='My later edit';post.save()
        option=StoreDeliveryOption.objects.first();option.active=False;option.save()
        seed_content()
        post.refresh_from_db();option.refresh_from_db()
        self.assertEqual(post.title,'My later edit');self.assertFalse(option.active)
        self.assertEqual(CommunityPost.objects.count(),12)
        self.assertEqual(CommunityComment.objects.count(),30)

    def test_content_setup_rolls_back_when_a_shop_cannot_fit_required_options(self):
        from apps.commerce.models import StoreDeliveryOption
        from .content import seed_content
        from .models import CommunityPost, CommunityComment

        seed_accounts(self.passwords)
        first_store = Persona.objects.get(index=161).user.store
        full_store = Persona.objects.get(index=162).user.store
        for index in range(20):
            StoreDeliveryOption.objects.create(
                store=full_store, code=f'custom-delivery-{index}',
                name=f'Collection delivery {index}', carrier_code='FUZCAKE_DELIVERY',
                fee_payer='RECIPIENT', instructions='Arrange delivery before dispatch.',
            )
        original_options = list(full_store.delivery_options.order_by('pk').values())

        with self.assertRaisesMessage(CommandError, 'no room'):
            seed_content()

        self.assertEqual(list(full_store.delivery_options.order_by('pk').values()), original_options)
        self.assertEqual(first_store.delivery_options.count(), 0)
        self.assertEqual(StoreDeliveryOption.objects.count(), 20)
        self.assertEqual(CommunityPost.objects.count(), 0)
        self.assertEqual(CommunityComment.objects.count(), 0)

    def test_seed_never_takes_over_existing_accounts(self):
        User.objects.create_user(username='fuzcake_200',email='someone@example.test',display_name='Existing person',password='existing-password')
        with self.assertRaises(CommandError): seed_accounts(self.passwords)
        self.assertEqual(Persona.objects.count(), 0)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(FUZCAKE_ENABLED=False)
    def test_production_does_not_seed_or_expose_wallet(self):
        with self.assertRaises(CommandError): seed_accounts(self.passwords)
        self.assertEqual(self.client.get('/api/fuzcake/wallet/').status_code,404)
        self.assertEqual(Wallet.objects.count(), 0)

    def test_wallet_requires_a_session(self):
        self.assertEqual(self.client.get('/api/fuzcake/wallet/').status_code,401)

class CatalogSourceTests(TestCase):
    def test_source_is_data_and_price_is_not_array_position(self):
        import json, tempfile
        from pathlib import Path
        from .catalog import load_cards
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cards.json'
            row={'card_idx':56345,'card_name':'Wizard Cookie','card_image':'https://cookierunbraverse.com/data/card.webp','card_enable':1,'card_is_hidden':0,'card_skill_text':'<Discard 1 card.>'}
            path.write_text(json.dumps({'cardList':[row]}))
            result=load_cards(path)[0]
            self.assertEqual(result['price'],563450)
            self.assertIn('<Discard 1 card.>',result['description'])
            self.assertEqual(result['sku'],'FUZCAKE-CARD-56345')
            path.write_text(json.dumps({'cardList':[row,row]}))
            with self.assertRaises(CommandError):load_cards(path)
            row['card_image']='https://cookierunbraverse.com.evil.test/card.png'
            path.write_text(json.dumps({'cardList':[row]}))
            with self.assertRaises(CommandError):load_cards(path)

    def test_source_labels_allow_outer_whitespace_but_reject_embedded_controls(self):
        import json, tempfile
        from pathlib import Path
        from .catalog import load_cards
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cards.json'
            row={'card_idx':56380,'card_name':' Wizard Cookie\r\n','card_product_title':'\r\nTimeline of Fate',
                 'card_artist_title':'\tSource Artist\n','card_image':'https://cookierunbraverse.com/data/card.webp',
                 'card_enable':1,'card_is_hidden':0}
            path.write_text(json.dumps({'cardList':[row]}))
            result=load_cards(path)[0]
            self.assertEqual(result['name'],'Wizard Cookie')
            self.assertEqual(result['category'],'Timeline of Fate')
            self.assertEqual(result['attribution'],'Source Artist')
            self.assertEqual(result['source_record']['card_product_title'],'\r\nTimeline of Fate')
            for value in ('Timeline\x00of Fate','Timeline\nof Fate'):
                row['card_product_title']=value
                path.write_text(json.dumps({'cardList':[row]}))
                with self.assertRaises(CommandError):load_cards(path)

class CommunityTests(TestCase):
    def setUp(self):
        from copy import deepcopy
        from django.conf import settings
        self.policy=deepcopy(settings.POLICY)
        self.policy['buying_requests']['enabled']=True
        self.override=override_settings(POLICY=self.policy)
        self.override.enable();self.addCleanup(self.override.disable)
        self.author=User.objects.create_user(username='writer',email='writer@fuzcake.set',display_name='Writer',password='safe-password')
        self.other=User.objects.create_user(username='reader',email='reader@fuzcake.set',display_name='Reader',password='safe-password')

    def write(self,path,values,method='post'):
        import json
        return getattr(self.client,method)(path,data=json.dumps(values),content_type='application/json')

    def test_write_quota_keeps_idempotent_replay_and_csrf_protection(self):
        import uuid
        from django.conf import settings
        from django.test import Client
        values={'title':'A collection question','body':'Looking for recommendations.','clientReference':str(uuid.uuid4())}
        self.client.force_login(self.author)
        with override_settings(EXPERIENCE={**settings.EXPERIENCE,'COMMUNITY_POSTS_PER_HOUR':1}):
            self.assertEqual(self.write('/api/community/',values).status_code,201)
            self.assertEqual(self.write('/api/community/',values).status_code,200)
            values['clientReference']=str(uuid.uuid4())
            self.assertEqual(self.write('/api/community/',values).status_code,429)
        secured=Client(enforce_csrf_checks=True);secured.force_login(self.author)
        self.assertEqual(secured.post('/api/community/',data=values,content_type='application/json').status_code,403)
        self.assertIn('no-store',self.client.get('/api/community/')['Cache-Control'])

    def test_guest_reads_public_content_but_cannot_write(self):
        import uuid
        from .models import CommunityPost
        self.assertEqual(self.client.get('/api/community/').status_code,200)
        self.assertEqual(self.write('/api/community/',{'title':'A','body':'B','clientReference':str(uuid.uuid4())}).status_code,401)
        self.assertEqual(CommunityPost.objects.count(),0)

    def test_nonce_owner_revision_history_and_terminal_close(self):
        import uuid
        from .models import CommunityPost
        self.client.force_login(self.author)
        values={'title':'Looking for a card','body':'English edition, please.','clientReference':str(uuid.uuid4())}
        response=self.write('/api/community/',values);self.assertEqual(response.status_code,201)
        post_id=response.json()['post']['id'];url=f'/api/community/{post_id}/'
        self.assertEqual(self.write('/api/community/',values).status_code,200)
        self.assertEqual(CommunityPost.objects.count(),1)
        self.assertEqual(self.write('/api/community/',{**values,'body':'Changed'}).status_code,409)
        self.client.force_login(self.other)
        self.assertEqual(self.write(url,{'revision':1,'title':'Takeover','body':'Changed'},'patch').status_code,403)
        self.client.force_login(self.author)
        self.assertEqual(self.write(url,{'revision':1,'title':'Updated title','body':'New description'},'patch').status_code,200)
        self.assertEqual(self.write(url,{'revision':1,'action':'close'},'patch').status_code,409)
        self.assertEqual(self.write(url,{'revision':2,'action':'close'},'patch').status_code,200)
        self.assertEqual(self.write(url,{'revision':3,'title':'Reopen','body':'No'},'patch').status_code,409)
        self.client.logout()
        versions=self.client.get(url+'history/').json()['items']
        self.assertEqual(len(versions),3)
        self.assertEqual(versions[-1]['body'],'English edition, please.')
        self.assertNotIn('email',str(self.client.get(url).json()))
        CommunityPost.objects.filter(pk=post_id).update(hidden=True)
        self.assertEqual(self.client.get(url+'history/').status_code,404)

    def test_comments_cannot_reply_into_another_thread(self):
        import uuid
        from .models import CommunityPost,CommunityComment
        one=CommunityPost.objects.create(author=self.author,title='One',body='First')
        two=CommunityPost.objects.create(author=self.author,title='Two',body='Second')
        comment=CommunityComment.objects.create(post=one,author=self.author,body='Root')
        self.client.force_login(self.other)
        result=self.write(f'/api/community/{two.pk}/comments/',{'body':'Wrong thread','parentId':comment.pk,'clientReference':str(uuid.uuid4())})
        self.assertEqual(result.status_code,404)
        self.assertEqual(CommunityComment.objects.count(),1)

    def test_public_page_size_is_ten_and_hidden_content_stays_private(self):
        from .models import CommunityPost
        CommunityPost.objects.bulk_create([CommunityPost(author=self.author,title=f'Post {i}',body='Body') for i in range(13)])
        result=self.client.get('/api/community/').json()
        self.assertEqual(len(result['items']),10)
        self.assertEqual(result['total'],13)
        self.assertEqual(len(self.client.get('/api/community/?page=2').json()['items']),3)
        self.assertEqual(self.client.get('/api/community/?sort=anything').status_code,400)

    def test_comment_edit_history_is_public_but_edit_remains_owner_only(self):
        from .models import CommunityPost,CommunityComment,CommentVersion
        post=CommunityPost.objects.create(author=self.author,title='One',body='Body')
        comment=CommunityComment.objects.create(post=post,author=self.author,body='Original')
        CommentVersion.objects.create(comment=comment,revision=1,body=comment.body)
        url=f'/api/community/{post.pk}/comments/{comment.pk}/'
        self.client.force_login(self.other)
        self.assertEqual(self.write(url,{'revision':1,'body':'Takeover'},'patch').status_code,403)
        self.client.force_login(self.author)
        self.assertEqual(self.write(url,{'revision':1,'body':'Updated'},'patch').status_code,200)
        self.client.logout()
        self.assertEqual(len(self.client.get(url+'history/').json()['items']),2)
        CommunityComment.objects.filter(pk=comment.pk).update(hidden=True)
        self.assertEqual(self.client.get(url+'history/').status_code,404)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ProductReviewTests(TestCase):
    def setUp(self):
        import uuid
        from apps.commerce.models import OrderPlacement,OrderSellerEntitlement,OrderReceiptConfirmation
        from apps.stores.models import Store
        self.uuid=uuid
        self.buyer=User.objects.create_user(username='purchase_buyer',email='buyer@fuzcake.set',display_name='Buyer',password='safe-password')
        self.other=User.objects.create_user(username='other_buyer',email='other@fuzcake.set',display_name='Other',password='safe-password')
        self.seller=User.objects.create_user(username='review_seller',email='seller@fuzcake.set',display_name='Seller',role='SELLER',password='safe-password')
        store=Store.objects.create(owner=self.seller,name='Store',slug='review-store')
        self.order=OrderPlacement.objects.create(user=self.buyer,client_reference=uuid.uuid4(),digest='0'*64,checkout_id='checkout-private',checkout_token=uuid.uuid4(),channel_slug='channel',state='CREATED',expected_total=100,currency='VND',terms_snapshot={},seller_snapshot=[{'store_id':store.id,'seller_id':self.seller.id,'product_id':'native-p1','variant_id':'native-v1','quantity':1}])
        OrderSellerEntitlement.objects.create(placement=self.order,store=store,seller=self.seller,quantity=1)
        self.receipt=OrderReceiptConfirmation.objects.create(placement=self.order,confirmed_by=self.buyer,client_reference=uuid.uuid4(),delivery_revision=1,delivery_digest='0'*64,snapshot={})
        self.values={'orderId':self.order.pk,'productId':'native-p1','stars':5,'body':'A good purchase.','clientReference':str(uuid.uuid4())}

    def write(self,values):
        import json
        return self.client.post('/api/product-reviews/',json.dumps(values),content_type='application/json')

    def test_immutable_once_per_product_per_purchase_and_retry_is_safe(self):
        from .models import ProductReview
        self.client.force_login(self.buyer)
        self.assertEqual(self.write(self.values).status_code,201)
        self.assertEqual(self.write(self.values).status_code,200)
        self.assertEqual(ProductReview.objects.count(),1)
        self.assertEqual(self.write({**self.values,'body':'Changed'}).status_code,409)
        self.assertEqual(self.write({**self.values,'clientReference':str(self.uuid.uuid4())}).status_code,409)
        self.assertEqual(self.client.patch('/api/product-reviews/').status_code,405)
        with patch('apps.fuzcake.reviews.CatalogQuery.resolve_product',return_value={'id':'native-p1'}):
            self.client.logout()
            result=self.client.get('/api/product-reviews/?productId=native-p1').json()
            self.assertEqual(result['items'][0]['displayName'],'Buyer')
            self.assertNotIn('orderId',result['items'][0])
            self.assertNotIn('email',result['items'][0])

    def test_receipt_owner_product_proof_and_deadline_are_enforced(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.commerce.models import OrderReceiptConfirmation
        self.client.force_login(self.other)
        self.assertEqual(self.write(self.values).status_code,404)
        self.client.force_login(self.buyer)
        self.assertEqual(self.write({**self.values,'productId':'not-purchased'}).status_code,403)
        OrderReceiptConfirmation.objects.filter(pk=self.receipt.pk).update(confirmed_at=timezone.now()-timedelta(days=15))
        self.assertEqual(self.write(self.values).status_code,409)
        self.assertTrue(self.client.get(f'/api/purchases/{self.order.pk}/review-eligibility/').json()['expired'])

    def test_later_configuration_changes_do_not_rewrite_receipt_window(self):
        from django.conf import settings
        configured={**settings.EXPERIENCE,'PRODUCT_REVIEW_WINDOW_DAYS':30}
        self.assertEqual(self.receipt.review_window_days,14)
        with override_settings(EXPERIENCE=configured):
            self.receipt.refresh_from_db()
            self.assertEqual(self.receipt.review_window_days,14)
