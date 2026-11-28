# SPDX-License-Identifier: AGPL-3.0-only
"""Native-bound seller entitlements, buyer receipt proof and reputation publication boundaries."""
import copy
import json
import os
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, Client
from django.utils import timezone
from graphql import parse, validate
from graphql.execution.values import get_variable_values
from apps.accounts.models import User
from apps.stores.models import Store
from apps.commerce.tests.test_orders import OrderFixture, schema
from apps.commerce import orders, delivery
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, OrderReceiptConfirmation
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from apps.catalog import reviews as r
from apps.catalog.models import ManagedProduct, SellerReview, SellerReviewReply, SellerReviewEvent


class SellerReviewTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('review_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        self.moderator=User.objects.create_user('review_moderator','moderator@example.test',None,display_name='Moderator',role='ADMIN')
        self.moderator.user_permissions.add(Permission.objects.get(content_type__app_label='catalog',codename='moderate_seller_reviews'))
        self.store=Store.objects.create(owner=self.seller,name='Review Store',slug='review-store')
        self.product=ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Card',slug='review-card',sku='REVIEW-1',
            price=100,product_type_id='type',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        self.provider.side_effect=self.review_native
        self.order_id=self.place()['id']
        self.value=self.native_orders[self.checkout_id]
        self.value['status']='FULFILLED';self.value['updatedAt']=timezone.now().isoformat()
        self.value['lines'][0].update(id='private-order-line',quantityFulfilled=2,isShippingRequired=True)
        self.value['fulfillments']=[dict(id='private-fulfillment',status='FULFILLED',trackingNumber='TEST-TRACK',created=timezone.now().isoformat(),
            lines=[dict(quantity=2,orderLine={'id':'private-order-line'})])]
        self.refresh=delivery.refresh(self.req(),self.order_id)
        delivery.confirm(self.req(),self.order_id,uuid.uuid4(),self.refresh['revision'],True)

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id)
        row['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}}
        return row

    def review_native(self,document,variables):
        if document==delivery.READ:
            tree=parse(document);self.assertEqual(validate(schema(),tree),[])
            self.assertNotIsInstance(get_variable_values(schema(),tree.definitions[0].variable_definitions,variables),list)
            self.calls.append((document,copy.deepcopy(variables)))
            return {'order':copy.deepcopy(self.native_orders[self.checkout_id])}
        return self.native(document,variables)

    def create(self,**changes):
        values=dict(order_id=self.order_id,store_id=self.store.pk,client_reference=uuid.uuid4(),stars=5,body='Accurate card description and careful packaging.')
        values.update(changes);return r.create(self.req(),**values)

    def moderate(self,row,target='REVIEW',status='PUBLISHED',reason='CONTENT_APPROVED',**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],target=target,status=status,reason=reason)
        values.update(changes);return r.moderate(self.req(self.moderator),**values)

    def respond(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],body='Thank you for your feedback.')
        values.update(changes);return r.reply(self.req(self.seller),**values)

    def withdraw(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision']);values.update(changes)
        return r.withdraw(self.req(),**values)

    def test_historical_mapping_captured_before_native_write_and_proven(self):
        order=OrderPlacement.objects.get(pk=self.order_id)
        self.assertEqual(order.seller_snapshot,[dict(store_id=self.store.pk,seller_id=self.seller.pk,product_id='p1',variant_id='v1',quantity=2)])
        entitlement=OrderSellerEntitlement.objects.get()
        self.assertEqual(entitlement.quantity,2);self.assertEqual(entitlement.seller,self.seller)
        self.assertEqual(r.reviewable(self.req(),self.order_id),[dict(store_id=self.store.pk,store_name='Review Store',already_reviewed=False)])
        self.assertNotIn('seller_snapshot',orders.project(order))
        self.assertEqual(self.create_count,1)

    def test_only_confirmed_receipt_can_create_and_demo_shipment_cannot_substitute(self):
        OrderReceiptConfirmation.objects.all().delete()
        self.error(ErrorCode.REVIEW_INELIGIBLE,self.create)
        self.assertEqual(r.reviewable(self.req(),self.order_id),[])
        self.assertFalse(SellerReview.objects.exists())

    def test_legacy_orders_and_mismatched_native_variants_do_not_gain_eligibility(self):
        OrderSellerEntitlement.objects.all().delete()
        self.value['lines'][0]['variant']['id']='foreign-variant'
        orders.finish(self.order_id,self.value,initial=False)
        self.assertFalse(OrderSellerEntitlement.objects.exists())
        self.error(ErrorCode.REVIEW_INELIGIBLE,self.create)
        order=OrderPlacement.objects.get();order.seller_snapshot=[];order.save()
        self.value['lines'][0]['variant']['id']='v1';orders.finish(self.order_id,self.value,initial=False)
        self.assertFalse(OrderSellerEntitlement.objects.exists())

    def test_changed_catalog_ownership_cannot_reattribute_a_historical_purchase(self):
        self.store.owner=self.other;self.store.save()
        self.error(ErrorCode.REVIEW_INELIGIBLE,self.create)
        self.assertEqual(OrderSellerEntitlement.objects.get().seller_id,self.seller.pk)

    def test_pending_review_is_private_until_moderated_and_public_is_anonymous(self):
        review,_=self.create();self.assertEqual(review['status'],'PENDING')
        self.assertEqual(r.listing(self.req(),self.store.slug)['items'],[])
        self.assertEqual(r.reputation(self.req(),self.store.slug)['review_count'],0)
        self.assertIsNone(r.reputation(self.req(),self.store.slug)['average_stars'])
        self.assertEqual(r.mine(self.req())['items'][0]['order_id'],self.order_id)
        review,_=self.moderate(review)
        public=r.listing(self.req(),self.store.slug)['items'][0]
        self.assertTrue(public['verified_purchase']);self.assertIsNone(public['order_id'])
        self.assertEqual(public['buyer_label'],'Verified buyer')
        for private in (self.checkout_id,self.value['id'],self.user.email,'private-order-line'):
            self.assertNotIn(private,str(public))
        stats=r.reputation(self.req(),self.store.slug)
        self.assertEqual(stats['review_count'],1);self.assertEqual(str(stats['average_stars']),'5.00')
        self.assertEqual(stats['distribution'][-1]['count'],1)

    def test_single_review_and_uuid_conflicts(self):
        ref=uuid.uuid4();first,_=self.create(client_reference=ref)
        again,changed=self.create(client_reference=ref);self.assertFalse(changed);self.assertEqual(first,again)
        self.error(ErrorCode.CONFLICT,self.create,client_reference=ref,stars=1)
        self.error(ErrorCode.CONFLICT,self.create)
        self.assertEqual(SellerReview.objects.count(),1);self.assertEqual(SellerReviewEvent.objects.count(),1)

    def test_foreign_order_and_self_review_are_rejected(self):
        self.error(ErrorCode.NOT_FOUND,r.create,self.req(self.other),self.order_id,self.store.pk,uuid.uuid4(),5)
        OrderSellerEntitlement.objects.update(seller=self.user)
        self.store.owner=self.user;self.store.save()
        self.error(ErrorCode.REVIEW_INELIGIBLE,self.create)

    def test_seller_response_needs_parent_publication_and_its_own_approval(self):
        row,_=self.create();self.error(ErrorCode.REVIEW_STATE,self.respond,row)
        row,_=self.moderate(row);row,_=self.respond(row)
        self.assertEqual(row['reply']['status'],'PENDING')
        self.assertIsNone(r.listing(self.req(),self.store.slug)['items'][0]['reply'])
        self.assertIsNone(r.mine(self.req())['items'][0]['reply'])
        self.assertEqual(r.queue(self.req(self.moderator))['items'][0]['reply']['status'],'PENDING')
        row,_=self.moderate(row,target='REPLY')
        self.assertEqual(r.listing(self.req(),self.store.slug)['items'][0]['reply']['body'],'Thank you for your feedback.')
        self.assertEqual(r.seller(self.req(self.seller))['items'][0]['reply']['status'],'PUBLISHED')

    def test_seller_scope_and_reply_retry_recheck_current_permissions(self):
        row,_=self.create();row,_=self.moderate(row);ref=uuid.uuid4()
        self.error(ErrorCode.AUTH_FORBIDDEN,r.reply,self.req(self.other),row['id'],ref,row['revision'],'Other store')
        response,_=self.respond(row,client_reference=ref)
        same,changed=self.respond(row,client_reference=ref);self.assertFalse(changed);self.assertEqual(response,same)
        self.error(ErrorCode.CONFLICT,self.respond,response)
        self.seller.role='CUSTOMER';self.seller.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.respond,row,client_reference=ref)

    def test_staff_permission_recheck_and_no_self_moderation(self):
        row,_=self.create()
        self.error(ErrorCode.AUTH_FORBIDDEN,r.queue,self.req(self.other))
        self.moderator.user_permissions.clear();self.error(ErrorCode.AUTH_FORBIDDEN,self.moderate,row)
        self.user.role='ADMIN';self.user.save();self.user.user_permissions.add(Permission.objects.get(content_type__app_label='catalog',codename='moderate_seller_reviews'))
        self.error(ErrorCode.AUTH_FORBIDDEN,r.moderate,self.req(),row['id'],uuid.uuid4(),1,'REVIEW','PUBLISHED','CONTENT_APPROVED')
        self.seller.role='ADMIN';self.seller.save();self.seller.user_permissions.add(Permission.objects.get(content_type__app_label='catalog',codename='moderate_seller_reviews'))
        self.error(ErrorCode.AUTH_FORBIDDEN,r.moderate,self.req(self.seller),row['id'],uuid.uuid4(),1,'REVIEW','PUBLISHED','CONTENT_APPROVED')

    def test_withdrawal_redacts_both_texts_and_no_retry_restores_content(self):
        nonce=uuid.uuid4();row,_=self.create(client_reference=nonce);row,_=self.moderate(row)
        row,_=self.respond(row);row,_=self.moderate(row,target='REPLY')
        withdrawn,_=self.withdraw(row)
        self.assertEqual(withdrawn['status'],'WITHDRAWN');self.assertEqual(withdrawn['body'],'');self.assertIsNone(withdrawn['stars'])
        self.assertEqual(SellerReviewReply.objects.get().body,'')
        replay,changed=self.create(client_reference=nonce);self.assertFalse(changed);self.assertEqual(replay['body'],'')
        self.assertEqual(r.reputation(self.req(),self.store.slug)['review_count'],0)
        self.error(ErrorCode.REVIEW_STATE,self.moderate,withdrawn)
        self.error(ErrorCode.NOT_FOUND,r.withdraw,self.req(self.other),row['id'],uuid.uuid4(),row['revision'])

    def test_hidden_review_paused_store_and_inactive_author_leave_public_statistics(self):
        row,_=self.create();row,_=self.moderate(row)
        row,_=self.moderate(row,status='HIDDEN',reason='PERSONAL_DATA')
        self.assertEqual(r.reputation(self.req(),self.store.slug)['review_count'],0)
        row,_=self.moderate(row)
        self.user.is_active=False;self.user.save()
        self.assertEqual(r.listing(self.req(),self.store.slug)['items'],[])
        self.store.is_active=False;self.store.save()
        self.error(ErrorCode.NOT_FOUND,r.reputation,self.req(),self.store.slug)

    def test_bounds_stale_revision_gates_and_inactive_identity(self):
        for stars in (0,6,True):self.error(ErrorCode.VALIDATION_INVALID,self.create,stars=stars)
        for content in (None,'x'*1001,'bad\x00body'):self.error(ErrorCode.VALIDATION_INVALID,self.create,body=content)
        row,_=self.create();self.error(ErrorCode.CONFLICT,self.moderate,row,expected_revision=2)
        p=copy.deepcopy(settings.POLICY);p['seller_reviews']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,r.mine,self.req())
        self.error(ErrorCode.AUTH_REQUIRED,r.mine,self.req(AnonymousUser()))
        self.user.is_active=False;self.user.save();self.error(ErrorCode.AUTH_REQUIRED,r.mine,self.req())

    def test_atomic_event_failure_preserves_review_and_revision(self):
        with patch.object(SellerReviewEvent.objects,'create',side_effect=RuntimeError('Database unavailable')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertFalse(SellerReview.objects.exists())
        row,_=self.create()
        with patch.object(SellerReviewEvent.objects,'create',side_effect=RuntimeError('Database unavailable')):
            with self.assertRaises(RuntimeError):self.moderate(row)
            with self.assertRaises(RuntimeError):self.withdraw(row)
        current=SellerReview.objects.get();self.assertEqual(current.status,'PENDING');self.assertEqual(current.revision,1)

    def test_update_quota_does_not_block_withdrawal(self):
        row,_=self.create();row,_=self.moderate(row)
        p=copy.deepcopy(settings.POLICY);p['seller_reviews']['max_updates']=2
        with self.settings(POLICY=p):
            self.error(ErrorCode.REVIEW_UPDATE_LIMIT,self.respond,row)
            withdrawn,_=self.withdraw(row);self.assertEqual(withdrawn['status'],'WITHDRAWN')

    def test_weighted_statistics_and_keyset_pages_include_only_published_reviews(self):
        row,_=self.create();row,_=self.moderate(row)
        original=OrderPlacement.objects.get(pk=self.order_id);original.pk=None;original.user=self.other
        original.client_reference=uuid.uuid4();original.checkout_id='second-checkout';original.checkout_token=uuid.uuid4();original.native_order_id='second-order'
        original.save(force_insert=True)
        entitlement=OrderSellerEntitlement.objects.create(placement=original,store=self.store,seller=self.seller,quantity=2)
        receipt=OrderReceiptConfirmation.objects.first();receipt.pk=None;receipt.placement=original;receipt.confirmed_by=self.other;receipt.client_reference=uuid.uuid4();receipt.save(force_insert=True)
        second,_=r.create(self.req(self.other),original.pk,self.store.pk,uuid.uuid4(),2,'Different transaction feedback.')
        self.assertEqual(r.reputation(self.req(),self.store.slug)['review_count'],1)
        second,_=self.moderate(second)
        stats=r.reputation(self.req(),self.store.slug)
        self.assertEqual(stats['review_count'],2);self.assertEqual(str(stats['average_stars']),'3.50')
        first_page=r.listing(self.req(),self.store.slug,first=1)
        self.assertTrue(first_page['has_next_page'])
        next_page=r.listing(self.req(),self.store.slug,first=1,before_id=first_page['end_id'])
        self.assertFalse(next_page['has_next_page']);self.assertNotEqual(first_page['items'][0]['id'],next_page['items'][0]['id'])

    def test_reputation_operations_do_not_call_native_or_create_financial_records(self):
        before=copy.deepcopy(self.calls)
        row,_=self.create();row,_=self.moderate(row);row,_=self.respond(row);row,_=self.moderate(row,target='REPLY');self.withdraw(row)
        self.assertEqual(self.calls,before)
        self.assertFalse(OrderPlacement.objects.get(pk=self.order_id).snapshot['is_paid'])

    def test_policy_rejects_unbounded_pages_and_invalid_update_limit(self):
        for env in ({'POLICY_SELLER_REVIEWS_PAGE_SIZE':'101'},{'POLICY_SELLER_REVIEWS_MAX_UPDATES':'1'}):
            with patch.dict(os.environ,env),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_review_moderation_public_stats_and_csrf(self):
        self.client.force_login(self.user)
        query='mutation($o:ID!,$s:ID!,$r:UUID!){createMySellerReview(orderId:$o,storeId:$s,clientReference:$r,stars:4){ok changed review{id status revision} errors{code}}}'
        values={'o':self.order_id,'s':self.store.pk,'r':str(uuid.uuid4())}
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':values}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['createMySellerReview']['ok'])
        row=SellerReview.objects.get();self.moderate(r.project(row))
        public=Client().post('/graphql/',json.dumps({'query':'{sellerReputation(storeSlug:"review-store"){reviewCount averageStars} sellerReviews(storeSlug:"review-store"){items{stars orderId verifiedPurchase}}}'}),content_type='application/json').json()
        self.assertNotIn('errors',public);self.assertEqual(public['data']['sellerReputation']['averageStars'],'4.00')
        self.assertIsNone(public['data']['sellerReviews']['items'][0]['orderId'])
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post('/graphql/',json.dumps({'query':query,'variables':values}),content_type='application/json').status_code,403)
