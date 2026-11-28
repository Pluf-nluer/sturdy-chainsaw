# SPDX-License-Identifier: AGPL-3.0-only
"""Per-purchase ratings, exact historical sellers and independently moderated replies."""
import copy
import importlib
import json
import os
import threading
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, connections, close_old_connections, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client
from django.utils import timezone
from graphql import parse, validate
from graphql.execution.values import get_variable_values

from apps.accounts.models import User
from apps.catalog import product_reviews as r
from apps.catalog.models import ManagedProduct
from apps.commerce import orders, delivery
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, OrderReceiptConfirmation
from apps.commerce.tests.test_orders import OrderFixture, schema as native_schema
from apps.core.errors import ErrorCode, DomainError
from apps.core.policy import load_policy
from apps.core.schema import schema
from apps.fuzcake.models import ProductReview as Review, ProductReviewReply as Reply, ProductReviewEvent as Event, Persona
from apps.moderation import services as reports
from apps.moderation.models import ViolationReport, ReportDecision
from apps.stores.models import Store


class ReviewFixture(OrderFixture):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('harper_stone','harper.stone@fuzcake.set',None,display_name='Harper Stone',role='SELLER')
        self.moderator=User.objects.create_user('jordan_reed','jordan.reed@fuzcake.set',None,display_name='Jordan Reed',role='ADMIN')
        self.moderator.user_permissions.add(Permission.objects.get(codename='moderate_product_reviews'))
        self.store=Store.objects.create(owner=self.seller,name='Orchard Editions',slug='orchard-editions')
        self.product=ManagedProduct.objects.create(store=self.store,saleor_id='p1',variant_id='v1',name='Collection album',slug='collection-album',sku='ALBUM-1',
            price=100,product_type_id='album',desired_published=True,sync_status='READY',created_by=self.seller,updated_by=self.seller)
        self.provider.side_effect=self.review_native
        self.order_id=self.place()['id'];native=self.native_orders[self.checkout_id]
        native.update(status='FULFILLED',updatedAt=timezone.now().isoformat())
        native['lines'][0].update(id='private-line',quantityFulfilled=2,isShippingRequired=True)
        native['fulfillments']=[dict(id='private-parcel',status='FULFILLED',trackingNumber='ORCHARD-21',created=timezone.now().isoformat(),lines=[dict(quantity=2,orderLine={'id':'private-line'})])]
        refreshed=delivery.refresh(self.req(),self.order_id)
        delivery.confirm(self.req(),self.order_id,uuid.uuid4(),refreshed['revision'],True)
        self.ent=OrderSellerEntitlement.objects.get(placement_id=self.order_id)
        self.receipt=OrderReceiptConfirmation.objects.get(placement_id=self.order_id)
        self.enterContext(patch('apps.catalog.product_reviews.CatalogQuery.resolve_product',return_value={'id':'p1'}))

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id);row['lines'][0]['variant']={'id':'v1','product':{'id':'p1'}};return row

    def review_native(self,document,variables):
        if document==delivery.READ:
            tree=parse(document);self.assertEqual(validate(native_schema(),tree),[])
            self.assertNotIsInstance(get_variable_values(native_schema(),tree.definitions[0].variable_definitions,variables),list)
            self.calls.append((document,copy.deepcopy(variables)))
            return {'order':copy.deepcopy(self.native_orders[self.checkout_id])}
        return self.native(document,variables)

    def values(self,reference=None,**changes):
        # Keep OrderFixture's native placement inputs separate from review inputs.
        return super().values(reference,**changes)

    def feedback_values(self,**changes):
        values=dict(order_id=self.order_id,product='p1',stars=5,body='Accurate description and careful packaging.',client_reference=uuid.uuid4())
        values.update(changes);return values

    def create(self,**changes):return r.create(self.req(),**self.feedback_values(**changes))

    def respond(self,row,**changes):
        values=dict(id=row['id'],expected_revision=row['revision'],body='Thank you for sharing your experience.',client_reference=uuid.uuid4())
        values.update(changes);return r.respond(self.req(self.seller),**values)

    def moderate(self,row,**changes):
        values=dict(id=row['id'],expected_revision=row['revision'],target='REVIEW',hidden=True,client_reference=uuid.uuid4())
        values.update(changes);return r.moderate(self.req(self.moderator),**values)

    def another_purchase(self):
        original=OrderPlacement.objects.get(pk=self.order_id);original.pk=None;original.client_reference=uuid.uuid4()
        original.checkout_id='checkout-'+uuid.uuid4().hex;original.checkout_token=uuid.uuid4();original.native_order_id='order-'+uuid.uuid4().hex;original.save()
        OrderSellerEntitlement.objects.create(placement=original,store=self.store,seller=self.seller,quantity=2,line_snapshot=self.ent.line_snapshot,line_snapshot_updated_at=self.ent.line_snapshot_updated_at)
        OrderReceiptConfirmation.objects.create(placement=original,confirmed_by=self.user,client_reference=uuid.uuid4(),delivery_revision=1,delivery_digest='0'*64,snapshot={})
        return original


class ProductReviewTests(ReviewFixture,TestCase):
    def test_owned_receipt_proof_and_one_rating_per_product_per_purchase(self):
        before=len(self.calls);row,recorded=self.create()
        self.assertTrue(recorded);self.assertEqual(row['order_id'],self.order_id);self.assertEqual(row['revision'],1)
        self.assertEqual(Review.objects.get().entitlement_id,self.ent.pk);self.assertEqual(Event.objects.get().kind,'CREATED')
        self.assertTrue(r.eligibility(self.req(),self.order_id)['items'][0]['reviewed'])
        self.error(ErrorCode.CONFLICT,self.create)
        self.create(order_id=self.another_purchase().pk,stars=3)
        self.assertEqual(Review.objects.count(),2);self.assertEqual(len(self.calls),before);self.assertEqual(self.create_count,1)

    def test_foreign_missing_receipt_expiry_self_and_invalid_historical_bindings(self):
        self.error(ErrorCode.NOT_FOUND,r.create,self.req(self.other),**self.feedback_values())
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create,product='different-product')
        OrderPlacement.objects.filter(pk=self.order_id).update(seller_snapshot=[])
        self.assertEqual(r.eligibility(self.req(),self.order_id)['items'],[])
        self.error(ErrorCode.AUTH_FORBIDDEN,self.create)
        self.receipt.delete();self.assertTrue(r.eligibility(self.req(),self.order_id)['receipt_required'])
        self.error(ErrorCode.REVIEW_INELIGIBLE,self.create)

    def test_receipt_deadline_is_frozen_and_later_policy_does_not_extend_it(self):
        OrderReceiptConfirmation.objects.filter(pk=self.receipt.pk).update(confirmed_at=timezone.now()-timedelta(days=15))
        experience={**settings.EXPERIENCE,'PRODUCT_REVIEW_WINDOW_DAYS':30}
        with self.settings(EXPERIENCE=experience):
            self.assertTrue(r.eligibility(self.req(),self.order_id)['expired'])
            self.error(ErrorCode.REVIEW_STATE,self.create)

    def test_self_purchase_and_missing_variant_or_quantity_are_ineligible(self):
        order=OrderPlacement.objects.get(pk=self.order_id);saved=copy.deepcopy(order.seller_snapshot)
        for mutation in ('variant','quantity','self'):
            lines=copy.deepcopy(saved)
            if mutation=='variant':lines[0].pop('variant_id')
            elif mutation=='quantity':lines[0]['quantity']+=1
            else:Store.objects.filter(pk=self.store.pk).update(owner=self.user)
            OrderPlacement.objects.filter(pk=self.order_id).update(seller_snapshot=lines)
            self.error(ErrorCode.AUTH_FORBIDDEN,self.create)
        self.assertFalse(Review.objects.exists())

    def test_current_catalog_labels_cannot_reassign_the_purchase_or_review(self):
        store=Store.objects.create(owner=self.other,name='New Editions',slug='new-editions')
        ManagedProduct.objects.filter(pk=self.product.pk).update(store=store,name='Renamed album',variant_id='replacement')
        self.assertEqual(r.eligibility(self.req(),self.order_id)['items'][0]['product_name'],'Renamed album')
        row,_=self.create();self.assertEqual(Review.objects.get().entitlement_id,self.ent.pk)
        self.assertEqual(self.respond(row)[0]['reply']['display_name'],'Harper Stone')

    def test_response_is_immutable_and_bound_to_original_seller_with_current_shop(self):
        row,_=self.create();row,recorded=self.respond(row)
        self.assertTrue(recorded);self.assertEqual(row['reply']['display_name'],'Harper Stone')
        self.error(ErrorCode.CONFLICT,self.respond,row)
        self.error(ErrorCode.AUTH_FORBIDDEN,r.respond,self.req(),row['id'],row['revision'],'Other text',uuid.uuid4())
        Store.objects.filter(pk=self.store.pk).update(owner=self.other)
        self.error(ErrorCode.NOT_FOUND,self.respond,row)
        User.objects.filter(pk=self.other.pk).update(role='SELLER');self.other.refresh_from_db()
        self.error(ErrorCode.NOT_FOUND,r.respond,self.req(self.other),row['id'],row['revision'],'Other text',uuid.uuid4())
        self.assertEqual(Reply.objects.count(),1)

    def test_parent_child_visibility_queue_audit_and_statistics(self):
        row,_=self.create();row,_=self.respond(row)
        row,_=self.moderate(row,target='REPLY')
        self.assertIsNone(r.listing(self.req(AnonymousUser()),'p1')['items'][0]['reply'])
        self.assertEqual(r.private_page(self.req(self.moderator),'admin',status='HIDDEN')['total_count'],1)
        row,_=self.moderate(row)
        summary=r.reputation(self.req(),'p1');self.assertEqual(summary['review_count'],0);self.assertIsNone(summary['average_stars'])
        row,_=self.moderate(row,hidden=False)
        self.assertEqual(r.reputation(self.req(),'p1')['average_stars'],5)
        row,_=self.moderate(row,target='REPLY',hidden=False)
        self.assertEqual(r.listing(self.req(),'p1')['items'][0]['reply']['body'],'Thank you for sharing your experience.')
        self.assertEqual([e['kind'] for e in r.history(self.req(self.moderator),row['id'])],['CREATED','REPLIED','REPLY_HIDDEN','REVIEW_HIDDEN','REVIEW_RESTORED','REPLY_RESTORED'])
        self.assertEqual(Review.objects.get().body,'Accurate description and careful packaging.')

    def test_dedicated_moderator_permissions_and_owner_privacy(self):
        row,_=self.create()
        self.error(ErrorCode.AUTH_REQUIRED,r.detail,self.req(AnonymousUser()),row['id'])
        self.error(ErrorCode.NOT_FOUND,r.detail,self.req(self.other),row['id'])
        self.error(ErrorCode.AUTH_FORBIDDEN,r.private_page,self.req(self.seller),'admin')
        self.moderator.user_permissions.clear();self.moderator.user_permissions.add(Permission.objects.get(codename='view_product_reviews'))
        self.assertEqual(r.private_page(self.req(self.moderator),'admin')['total_count'],1)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.moderate,row)
        public=r.listing(self.req(),'p1')['items'][0];seller=r.private_page(self.req(self.seller),'seller')['items'][0]
        for value in (public,seller):
            for secret in ('order_id','receipt_id','author_id','seller_id','email','checkout_id'):self.assertNotIn(secret,value)
        self.assertEqual(r.detail(self.req(),row['id'])['order_id'],self.order_id)

    def test_nonce_replay_hidden_state_payload_conflicts_and_stale_revisions(self):
        values=self.feedback_values();row,_=r.create(self.req(),**values)
        self.assertFalse(r.create(self.req(),**values)[1])
        self.error(ErrorCode.CONFLICT,r.create,self.req(),**{**values,'stars':4})
        reference=uuid.uuid4();reply_revision=row['revision'];row,_=self.respond(row,client_reference=reference)
        self.assertFalse(self.respond(row,expected_revision=reply_revision,client_reference=reference)[1])
        self.error(ErrorCode.CONFLICT,self.respond,row,client_reference=reference,body='Changed')
        row,_=self.moderate(row)
        replay,recorded=r.create(self.req(),**values);self.assertFalse(recorded);self.assertEqual(replay['status'],'HIDDEN')
        self.assertEqual(Reply.objects.count(),1);self.assertEqual(Event.objects.count(),3)
        self.error(ErrorCode.CONFLICT,self.moderate,row,expected_revision=1,hidden=False)

    def test_feature_off_preserves_private_reads_replay_and_moderation(self):
        values=self.feedback_values();row,_=r.create(self.req(),**values)
        policy=copy.deepcopy(settings.POLICY);policy['product_reviews']['enabled']=False
        with self.settings(POLICY=policy):
            self.assertFalse(r.create(self.req(),**values)[1]);self.assertEqual(r.detail(self.req(),row['id'])['stars'],5)
            self.error(ErrorCode.FEATURE_DISABLED,self.create)
            self.error(ErrorCode.FEATURE_DISABLED,self.respond,row)
            self.error(ErrorCode.FEATURE_DISABLED,r.listing,self.req(),'p1')
            self.assertEqual(self.moderate(row)[0]['status'],'HIDDEN')

    def test_profile_session_password_and_active_author_guards(self):
        row,_=self.create();Persona.objects.create(index=1,user=self.user)
        with self.settings(FUZCAKE_ENABLED=False):
            self.error(ErrorCode.AUTH_REQUIRED,r.detail,self.req(),row['id'])
            self.assertEqual(r.reputation(self.req(self.other),'p1')['review_count'],0)
        with self.settings(FUZCAKE_ENABLED=True):self.assertEqual(r.reputation(self.req(self.other),'p1')['review_count'],1)
        User.objects.filter(pk=self.seller.pk).update(session_version=1)
        self.error(ErrorCode.AUTH_REQUIRED,self.respond,row)
        User.objects.filter(pk=self.moderator.pk).update(password='revoked')
        self.error(ErrorCode.AUTH_REQUIRED,self.moderate,row)

    def test_body_normalization_validation_and_configured_limits(self):
        for values in ({'body':None},{'body':'bad\x00text'},{'body':'bad\ud800text'},{'stars':True},{'stars':0},{'client_reference':'wrong'}):
            with self.subTest(values=values),self.assertRaises(DomainError):self.create(**values)
        row,_=self.create(body='  Cafe\u0301\r\nArrived well.  ')
        self.assertEqual(row['body'],'Café\nArrived well.')
        policy=copy.deepcopy(settings.POLICY);policy['product_reviews']['reply_max_length']=10
        with self.settings(POLICY=policy):self.error(ErrorCode.VALIDATION_INVALID,self.respond,row)
        self.error(ErrorCode.VALIDATION_INVALID,self.respond,row,expected_revision=True)
        self.error(ErrorCode.VALIDATION_INVALID,self.moderate,row,target='OTHER')

    def test_filters_sort_pages_and_exact_decimal_distribution(self):
        self.create(stars=5,body='Careful packaging');self.create(order_id=self.another_purchase().pk,stars=2,body='Arrived late')
        policy=copy.deepcopy(settings.POLICY);policy['product_reviews']['page_size']=1
        with self.settings(POLICY=policy):
            page=r.listing(self.req(),'p1',sort='LOWEST');self.assertTrue(page['has_next_page']);self.assertEqual(page['items'][0]['stars'],2)
            self.assertEqual(r.listing(self.req(),'p1',sort='LOWEST',page=2)['items'][0]['stars'],5)
            self.assertEqual(r.listing(self.req(),'p1',stars=5,search='packaging')['total_count'],1)
            first=r.private_page(self.req(),'owner');self.assertTrue(first['has_next_page'])
            self.assertEqual(len(r.private_page(self.req(),'owner',before_id=first['end_id'])['items']),1)
        stats=r.reputation(self.req(),'p1');self.assertEqual(str(stats['average_stars']),'3.50');self.assertEqual(len(stats['distribution']),5)
        self.error(ErrorCode.VALIDATION_INVALID,r.listing,self.req(),'p1',sort='UNKNOWN')

    def test_catalog_visibility_remains_anonymous_and_no_local_activity_is_recorded(self):
        self.create()
        with patch('apps.catalog.product_reviews.CatalogQuery.resolve_product',return_value=None):
            self.error(ErrorCode.NOT_FOUND,r.listing,self.req(),'p1')
            self.error(ErrorCode.NOT_FOUND,r.reputation,self.req(),'p1')
        with patch('apps.catalog.product_reviews.CatalogQuery.resolve_product',return_value={'id':'foreign'}):
            self.error(ErrorCode.PROVIDER_UNAVAILABLE,r.listing,self.req(),'p1')
        before=len(self.calls);r.private_page(self.req(),'owner');r.eligibility(self.req(),self.order_id)
        self.assertEqual(len(self.calls),before)

    def test_transaction_failure_rolls_back_rating_reply_moderation_and_nonce(self):
        values=self.feedback_values()
        with patch('apps.catalog.product_reviews.append',side_effect=RuntimeError('Isolated audit failure')):
            with self.assertRaises(RuntimeError):r.create(self.req(),**values)
        self.assertFalse(Review.objects.exists());row,_=r.create(self.req(),**values)
        for action in (lambda:self.respond(row),lambda:self.moderate(row)):
            with patch('apps.catalog.product_reviews.append',side_effect=RuntimeError('Isolated audit failure')):
                with self.assertRaises(RuntimeError):action()
        self.assertFalse(Reply.objects.exists());self.assertFalse(Review.objects.get().hidden);self.assertEqual(Event.objects.count(),1)

    def test_event_quota_keeps_hiding_available_without_mutating_feedback(self):
        row,_=self.create();row,_=self.respond(row)
        policy=copy.deepcopy(settings.POLICY);policy['product_reviews']['max_events']=5
        with self.settings(POLICY=policy):
            row,_=self.moderate(row);row,_=self.moderate(row,hidden=False);row,_=self.moderate(row,target='REPLY')
            row,_=self.moderate(row)
            self.error(ErrorCode.REVIEW_UPDATE_LIMIT,self.moderate,row,hidden=False)
            self.assertEqual(row['stars'],5);self.assertEqual(row['status'],'HIDDEN')

    def test_reports_use_public_review_or_reply_without_copying_order_or_body(self):
        row,_=self.create();row,_=self.respond(row);info=SimpleNamespace(context=self.req(self.other))
        policy=copy.deepcopy(settings.POLICY);policy['moderation']['enabled']=True
        with self.settings(POLICY=policy):
            for kind,id in [('PRODUCT_REVIEW',row['id']),('PRODUCT_REPLY',row['reply']['id'])]:
                report,created=reports.submit(info,kind,str(id),'SPAM','Please review this content.',uuid.uuid4())
                self.assertTrue(created);self.assertEqual(report.source_context,{})
                self.assertNotIn('order',json.dumps(report.source_context))
            row,_=self.moderate(row)
            self.error(ErrorCode.NOT_FOUND,reports.submit,info,'PRODUCT_REVIEW',str(row['id']),'SPAM','Please review this content.',uuid.uuid4())
        self.assertEqual(ViolationReport.objects.count(),2);self.assertFalse(ReportDecision.objects.exists())
        self.assertTrue(Review.objects.get().hidden)

    def test_report_decision_does_not_automatically_hide_feedback(self):
        row,_=self.create();info=SimpleNamespace(context=self.req(self.other))
        policy=copy.deepcopy(settings.POLICY);policy['moderation']['enabled']=True
        self.moderator.user_permissions.add(Permission.objects.get(codename='review_violation_reports'))
        with self.settings(POLICY=policy):
            report,_=reports.submit(info,'PRODUCT_REVIEW',str(row['id']),'MISLEADING','Please investigate the published claim.',uuid.uuid4())
            reports.decide(self.req(self.moderator),report.pk,1,'IN_REVIEW','TRIAGE')
            reports.decide(self.req(self.moderator),report.pk,2,'CONFIRMED','VERIFIED')
        self.assertFalse(Review.objects.get().hidden)

    def test_report_rechecks_session_after_public_catalog_read(self):
        row,_=self.create();info=SimpleNamespace(context=self.req(self.other))
        policy=copy.deepcopy(settings.POLICY);policy['moderation']['enabled']=True
        def revoke(*args,**kwargs):
            User.objects.filter(pk=self.other.pk).update(session_version=1)
            return {'id':'p1'}
        with self.settings(POLICY=policy),patch('apps.catalog.product_reviews.CatalogQuery.resolve_product',side_effect=revoke):
            self.error(ErrorCode.AUTH_REQUIRED,reports.submit,info,'PRODUCT_REVIEW',str(row['id']),'SPAM','Please review this content.',uuid.uuid4())
        self.assertFalse(ViolationReport.objects.exists())

    def test_notifications_are_private_preference_aware_and_atomic(self):
        from apps.notifications.models import NotificationEvent, Notification, NotificationPreference
        from apps.notifications.services import dispatch
        policy=copy.deepcopy(settings.POLICY);policy['notifications']['enabled']=True
        with self.settings(POLICY=policy):
            row,_=self.create();event=NotificationEvent.objects.get(kind='PRODUCT_REVIEW_CREATED');dispatch()
            self.assertNotIn(row['body'],event.body)
            self.assertEqual(list(Notification.objects.filter(event=event).values_list('user_id',flat=True)),[self.seller.pk])
            NotificationPreference.objects.create(user=self.user,category='ORDERS',enabled=False)
            self.respond(row);dispatch();event=NotificationEvent.objects.get(kind='PRODUCT_REVIEW_REPLIED')
            self.assertFalse(Notification.objects.filter(event=event).exists())
        other=self.another_purchase()
        with self.settings(POLICY=policy),patch('apps.notifications.signals.emit',side_effect=RuntimeError('Isolated outbox failure')):
            with self.assertRaises(RuntimeError):self.create(order_id=other.pk)
        self.assertFalse(Review.objects.filter(placement=other).exists())

    def test_graphql_owner_type_privacy_immutable_api_and_csrf(self):
        query='mutation($o:ID!,$r:UUID!){createMyProductReview(orderId:$o,product:"p1",stars:5,body:"Arrived in good condition.",clientReference:$r){ok recorded review{id orderId revision} errors{code}}}'
        result=schema.execute(query,variable_values={'o':str(self.order_id),'r':str(uuid.uuid4())},context_value=self.req())
        self.assertIsNone(result.errors);self.assertTrue(result.data['createMyProductReview']['ok'])
        for field in ('orderId','receiptId','authorId','email'):
            invalid=schema.execute('query{productReviews(product:"p1"){items{'+field+'}}}',context_value=self.req(AnonymousUser()))
            self.assertTrue(invalid.errors)
        self.assertNotIn('editProductReview',str(schema))
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        self.assertEqual(client.post('/graphql/',json.dumps({'query':query,'variables':{'o':str(self.order_id),'r':str(uuid.uuid4())}}),content_type='application/json').status_code,403)
        self.assertEqual(client.post('/api/product-reviews/',json.dumps({'orderId':self.order_id,'productId':'p1','stars':5,'clientReference':str(uuid.uuid4())}),content_type='application/json').status_code,403)

    def test_legacy_http_contract_and_unbound_history_replay_do_not_fabricate_proof(self):
        legacy=Review.objects.create(placement_id=self.order_id,receipt=self.receipt,author=self.user,product_id='p1',client_reference=uuid.uuid4(),stars=5,body='Earlier feedback.')
        row,recorded=self.create(body=legacy.body,client_reference=legacy.client_reference)
        self.assertFalse(recorded);self.assertEqual(row['id'],legacy.pk);self.assertIsNone(Review.objects.get().entitlement_id)
        self.assertEqual(r.private_page(self.req(self.seller),'seller')['total_count'],0)
        self.client.force_login(self.user);response=self.client.get('/api/product-reviews/?productId=p1')
        self.assertEqual(response.status_code,200);self.assertEqual(response.json()['items'][0]['displayName'],'Buyer')
        self.assertEqual(self.client.patch('/api/product-reviews/').status_code,405)
        self.assertFalse(Event.objects.exists())

    def test_database_constraints_and_reverse_guards_preserve_records(self):
        row,_=self.create()
        with self.assertRaises(IntegrityError),transaction.atomic():Review.objects.filter(pk=row['id']).update(stars=0)
        migration=importlib.import_module('apps.fuzcake.migrations.0008_product_review_management')
        with self.assertRaisesRegex(RuntimeError,'do not discard review records'):
            migration.preserve_review_history(apps,type('Editor',(),{'connection':connection})())


class ProductReviewConcurrencyTests(ReviewFixture,TransactionTestCase):
    def race(self,actions):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL row locks required')
        barrier=threading.Barrier(2);results=[]
        def run(action):
            close_old_connections()
            try:barrier.wait(timeout=10);results.append(('OK',action()[1]))
            except DomainError as error:results.append(('ERROR',error.code))
            except Exception as error:results.append(('UNEXPECTED',repr(error)))
            finally:connections.close_all()
        threads=[threading.Thread(target=run,args=(action,)) for action in actions]
        for thread in threads:thread.start()
        for thread in threads:thread.join(30)
        self.assertFalse(any(t.is_alive() for t in threads));self.assertFalse(any(r[0]=='UNEXPECTED' for r in results),results)
        return results

    def test_two_ratings_same_purchase_have_one_winner(self):
        results=self.race([lambda:self.create(),lambda:self.create()]);self.assertEqual(sum(r[0]=='OK' for r in results),1,results)
        self.assertEqual(Review.objects.count(),1);self.assertEqual(Event.objects.count(),1)

    def test_same_nonce_concurrent_retry_records_one_event(self):
        values=self.feedback_values();results=self.race([lambda:r.create(self.req(),**values)]*2)
        self.assertEqual(sorted(results),[('OK',False),('OK',True)]);self.assertEqual(Event.objects.count(),1)

    def test_two_seller_responses_share_revision_and_unique_reply(self):
        row,_=self.create();results=self.race([lambda:self.respond(row),lambda:self.respond(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(Reply.objects.count(),1)

    def test_reply_and_admin_hide_cannot_commit_same_revision(self):
        row,_=self.create();results=self.race([lambda:self.respond(row),lambda:self.moderate(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(Event.objects.count(),2)

    def test_two_moderators_do_not_duplicate_visibility_events(self):
        row,_=self.create();results=self.race([lambda:self.moderate(row),lambda:self.moderate(row)])
        self.assertEqual(sum(r[0]=='OK' for r in results),1,results);self.assertEqual(Event.objects.count(),2)

    def test_real_upgrade_preserves_legacy_and_guarded_reverse(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL migration required')
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes();before=[('fuzcake','0007_wallet_topups')]
        try:
            executor.migrate(before);state=MigrationExecutor(connection).loader.project_state(before).apps
            legacy=state.get_model('fuzcake','ProductReview').objects.create(placement_id=self.order_id,receipt_id=self.receipt.pk,author_id=self.user.pk,product_id='p1',client_reference=uuid.uuid4(),stars=4,body='Earlier purchase feedback.')
            MigrationExecutor(connection).migrate(latest)
            row=Review.objects.get(pk=legacy.pk);self.assertEqual(row.body,'Earlier purchase feedback.');self.assertIsNone(row.entitlement_id);self.assertEqual(row.revision,1)
            self.assertFalse(Event.objects.exists());row,_=self.moderate(r.project(row,self.user))
            with self.assertRaisesRegex(RuntimeError,'do not discard review records'):MigrationExecutor(connection).migrate(before)
            self.assertEqual(Review.objects.get(pk=legacy.pk).revision,2)
        finally:MigrationExecutor(connection).migrate(latest)

    def test_report_migration_keeps_existing_kinds_and_blocks_unsafe_downgrade(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL migration required')
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes();before=[('moderation','0003_alter_violationreport_options_and_more')]
        try:
            executor.migrate(before);state=MigrationExecutor(connection).loader.project_state(before).apps
            legacy=state.get_model('moderation','ViolationReport').objects.create(reporter_id=self.other.pk,client_reference=uuid.uuid4(),target_kind='PRODUCT',target_reference='p1',reason='OTHER',details='Please investigate this product.')
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(ViolationReport.objects.get(pk=legacy.pk).target_kind,'PRODUCT')
            row,_=self.create();policy=copy.deepcopy(settings.POLICY);policy['moderation']['enabled']=True
            with self.settings(POLICY=policy):reports.submit(SimpleNamespace(context=self.req(self.other)),'PRODUCT_REVIEW',str(row['id']),'SPAM','Please review this content.',uuid.uuid4())
            with self.assertRaisesRegex(RuntimeError,'do not discard reports'):MigrationExecutor(connection).migrate(before)
            self.assertEqual(ViolationReport.objects.count(),2)
        finally:MigrationExecutor(connection).migrate(latest)


class ProductReviewPolicyTests(SimpleTestCase):
    def test_strict_switch_and_bounds(self):
        for key,value in [('ENABLED','invalid'),('PAGE_SIZE','0'),('BODY_MAX_LENGTH','10001'),('REPLY_MAX_LENGTH','0'),('MAX_EVENTS','4')]:
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_PRODUCT_REVIEWS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
