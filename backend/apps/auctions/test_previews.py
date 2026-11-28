# SPDX-License-Identifier: AGPL-3.0-only
"""Public approved-demo projection, native visibility, private follows and terminal withdrawal."""
import copy
import io
import os
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.catalog.models import ManagedProduct
from apps.core.errors import ErrorCode, DomainError
from apps.core.policy import load_policy
from . import tests as fixture, plans, previews as v
from .models import AuctionPlan as Plan, AuctionPreview as Preview, AuctionPreviewEvent as Event, AuctionPreviewFollow as Follow


class AuctionPreviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.AuctionPlanTests.setUpTestData.__func__(cls)
        cls.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename__in=['view_auction_previews','moderate_auction_previews']))

    info=fixture.AuctionPlanTests.info
    config=fixture.AuctionPlanTests.config
    create=fixture.AuctionPlanTests.create
    change=fixture.AuctionPlanTests.change
    error=fixture.AuctionPlanTests.error

    def setUp(self):
        fixture.AuctionPlanTests.setUp(self)
        settings.POLICY['auction_previews']['enabled']=True

    def approved(self,**changes):
        row,_=self.create(**changes);row,_=self.change(row,'SUBMIT');return self.change(row,'APPROVED')[0]

    def publish(self,row,**changes):
        values=dict(plan_id=row['id'],expected_plan_revision=row['revision'],client_reference=uuid.uuid4(),demo_accepted=True,public_accepted=True)
        values.update(changes);return v.publish(self.info(),**values)

    def remove(self,row,staff=False,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],demo_accepted=True,staff=staff)
        if staff:values['reason']='MISLEADING'
        values.update(changes);return v.remove(self.info(self.admin if staff else self.seller).context,**values)

    def follow(self,row,user=None,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),demo_accepted=True);values.update(changes)
        return v.follow(self.info(user or self.buyer),**values)

    def test_explicit_publication_is_frozen_demo_projection_without_native_write(self):
        plan=self.approved();before=Plan.objects.values().get();product=ManagedProduct.objects.filter(pk=self.product.pk).values().get()
        with patch('apps.catalog.admin_client.admin_query',side_effect=AssertionError('Native write forbidden')):
            row,changed=self.publish(plan);self.assertTrue(changed)
            public=v.detail(self.info(AnonymousUser()),row['id'])
        self.assertEqual(public['configuration']['title'],plan['title']);self.assertEqual(public['product']['id'],self.product.saleor_id)
        for key in ('bidding_enabled','inventory_reserved','guarantee_verified'):self.assertFalse(public[key])
        self.assertEqual(public['source'],'AUCTION_PREVIEW_DEMO')
        for key in ('plan_id','owner_id','product_snapshot','events','revision'):self.assertNotIn(key,public)
        self.assertEqual(before,Plan.objects.values().get());self.assertEqual(product,ManagedProduct.objects.filter(pk=self.product.pk).values().get())
        self.assertEqual(plans.detail(self.info().context,plan['id'])['preview_reference'],row['id'])

    def test_only_approved_owner_can_publish_with_both_acknowledgments(self):
        draft,_=self.create()
        self.error(ErrorCode.AUCTION_PREVIEW_STATE,self.publish,draft)
        draft,_=self.change(draft,'SUBMIT');plan,_=self.change(draft,'APPROVED')
        self.error(ErrorCode.AUCTION_PREVIEW_ACK_REQUIRED,self.publish,plan,public_accepted=False)
        self.error(ErrorCode.AUCTION_PREVIEW_ACK_REQUIRED,self.publish,plan,demo_accepted=False)
        self.error(ErrorCode.NOT_FOUND,v.publish,self.info(self.other),plan['id'],plan['revision'],uuid.uuid4(),True,True)
        self.error(ErrorCode.CONFLICT,self.publish,plan,expected_plan_revision=1)
        self.assertEqual(Preview.objects.count(),0)

    def test_publication_rechecks_schedule_and_native_visibility(self):
        plan=self.approved()
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):self.error(ErrorCode.AUCTION_PLAN_PRODUCT,self.publish,plan)
        with patch('apps.auctions.previews.timezone.now',return_value=plan['starts_at']+timedelta(seconds=1)):
            self.error(ErrorCode.VALIDATION_INVALID,self.publish,plan)
        self.assertEqual(Preview.objects.count(),0)

    def test_publication_nonce_terminal_replay_never_republishes(self):
        plan=self.approved();nonce=uuid.uuid4();row,_=self.publish(plan,client_reference=nonce)
        self.remove(row);self.remote.reset_mock()
        same,changed=self.publish(plan,client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(same['status'],'WITHDRAWN');self.remote.assert_not_called()
        self.error(ErrorCode.AUCTION_PREVIEW_STATE,self.publish,plan)
        self.error(ErrorCode.CONFLICT,self.publish,plan,client_reference=nonce,expected_plan_revision=1)
        self.assertEqual(Event.objects.count(),2)

    def test_public_list_detail_search_and_currency_are_anonymous(self):
        row,_=self.publish(self.approved())
        page=v.listing(self.info(AnonymousUser()),search='Example',currency='VND')
        self.assertEqual(len(page['items']),1);self.assertFalse(page['has_next_page'])
        self.assertNotIn('configuration',page['items'][0]);self.assertEqual(page['end_id'],row['id'])
        self.assertEqual(v.listing(self.info(),search='Missing')['items'],[])
        self.error(ErrorCode.VALIDATION_INVALID,v.listing,self.info(),search='X'*101)
        self.error(ErrorCode.VALIDATION_INVALID,v.listing,self.info(),currency='BTC')

    def test_unpublished_native_product_is_removed_from_reads_and_new_follows(self):
        row,_=self.publish(self.approved())
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):
            self.assertEqual(v.listing(self.info())['items'],[])
            self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])
            self.error(ErrorCode.NOT_FOUND,self.follow,row)
        self.assertEqual(Follow.objects.count(),0)

    def test_provider_error_is_not_an_empty_page_or_false_availability(self):
        row,_=self.publish(self.approved());self.follow(row)
        with patch('apps.catalog.schema.saleor_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,v.listing,self.info())
            self.error(ErrorCode.UPSTREAM_NETWORK,v.follows,self.info(self.buyer))
        self.assertTrue(Follow.objects.get().active)

    def test_changed_local_product_and_store_owner_guards_hide_preview(self):
        row,_=self.publish(self.approved())
        ManagedProduct.objects.filter(pk=self.product.pk).update(revision=2)
        self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])
        ManagedProduct.objects.filter(pk=self.product.pk).update(revision=1)
        self.store.is_suspended=True;self.store.save()
        self.assertEqual(v.listing(self.info())['items'],[])
        self.store.is_suspended=False;self.store.save();User.objects.filter(pk=self.seller.pk).update(role='CUSTOMER')
        self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])

    def test_end_time_and_source_plan_cancellation_hide_content_without_synthetic_events(self):
        plan=self.approved();row,_=self.publish(plan)
        with patch('apps.auctions.previews.timezone.now',return_value=plan['ends_at']+timedelta(seconds=1)):
            self.assertEqual(v.listing(self.info())['items'],[])
            self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])
        self.change(plan,'CANCEL')
        self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])
        self.assertEqual(Event.objects.count(),1)
        self.assertEqual(v.private_detail(self.info().context,row['id'])['status'],'PUBLISHED')

    def test_public_pagination_searches_visible_items_before_declaring_more(self):
        first,_=self.publish(self.approved());second,_=self.publish(self.approved(product_id=self.third.pk))
        settings.POLICY['auction_previews']['page_size']=1
        page=v.listing(self.info());self.assertTrue(page['has_next_page'])
        next_page=v.listing(self.info(),before_id=page['end_id']);self.assertFalse(next_page['has_next_page'])
        self.assertNotEqual(page['items'][0]['id'],next_page['items'][0]['id'])
        hidden=Preview.objects.get(pk=page['items'][0]['id']);ManagedProduct.objects.filter(pk=hidden.plan.product_id).update(revision=2)
        page=v.listing(self.info());self.assertFalse(page['has_next_page']);self.assertEqual(len(page['items']),1)

    def test_scan_limit_errors_instead_of_truncating_unavailable_cohort(self):
        self.publish(self.approved());self.publish(self.approved(product_id=self.third.pk))
        settings.POLICY['auction_previews'].update(page_size=1,scan_limit=1)
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):
            self.error(ErrorCode.AUCTION_PREVIEW_SCAN_LIMIT,v.listing,self.info())

    def test_private_history_and_moderation_permissions_are_separate(self):
        row,_=self.publish(self.approved())
        self.error(ErrorCode.NOT_FOUND,v.private_detail,self.info(self.buyer).context,row['id'])
        self.admin.user_permissions.remove(Permission.objects.get(codename='moderate_auction_previews',content_type__app_label='auctions'))
        self.assertTrue(v.private_detail(self.info(self.admin).context,row['id'],staff=True)['events'])
        self.error(ErrorCode.AUTH_FORBIDDEN,self.remove,row,staff=True)
        self.admin.user_permissions.add(Permission.objects.get(codename='moderate_auction_previews',content_type__app_label='auctions'))
        self.admin.user_permissions.remove(Permission.objects.get(codename='view_auction_previews',content_type__app_label='auctions'))
        self.error(ErrorCode.AUTH_FORBIDDEN,v.private_detail,self.info(self.admin).context,row['id'],staff=True)
        self.assertTrue(self.remove(row,staff=True)[1])

    def test_admin_cannot_self_hide_and_role_staff_do_not_grant_access(self):
        row,_=self.publish(self.approved());self.seller.role='ADMIN';self.seller.is_superuser=True;self.seller.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,v.remove,self.info().context,row['id'],uuid.uuid4(),1,True,staff=True,reason='OTHER')
        self.admin.role='CUSTOMER';self.admin.is_staff=True;self.admin.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.remove,row,staff=True)

    def test_moderation_and_owner_withdraw_are_terminal_retry_safe(self):
        row,_=self.publish(self.approved());nonce=uuid.uuid4()
        hidden,_=self.remove(row,staff=True,client_reference=nonce)
        self.assertEqual(hidden['status'],'HIDDEN');self.assertFalse(self.remove(row,staff=True,client_reference=nonce)[1])
        self.error(ErrorCode.CONFLICT,self.remove,row,staff=True,client_reference=nonce,reason='OTHER')
        self.error(ErrorCode.AUCTION_PREVIEW_STATE,self.remove,hidden)
        self.error(ErrorCode.NOT_FOUND,v.detail,self.info(),row['id'])

    def test_owner_withdraw_and_private_read_work_when_public_module_disabled(self):
        row,_=self.publish(self.approved());settings.POLICY['auction_previews']['enabled']=False
        self.assertEqual(v.private_detail(self.info().context,row['id'])['status'],'PUBLISHED')
        self.assertTrue(self.remove(row)[1])
        self.error(ErrorCode.FEATURE_DISABLED,v.listing,self.info())

    def test_follow_is_private_and_no_participation_or_public_counts_created(self):
        row,_=self.publish(self.approved());value,changed=self.follow(row)
        self.assertTrue(changed);self.assertTrue(value['active']);self.assertTrue(value['available'])
        self.assertEqual(value['preview']['id'],row['id'])
        self.assertEqual(v.follows(self.info(self.other))['items'],[])
        self.assertEqual(v.follows(self.info(self.admin))['items'],[])
        self.assertEqual(v.follows(self.info(self.buyer))['items'][0]['preview_id'],row['id'])
        self.assertEqual(Plan.objects.get().status,'APPROVED');self.assertEqual(Event.objects.count(),1)

    def test_follow_replay_conflict_and_unfollow_do_not_resurrect_interest(self):
        row,_=self.publish(self.approved());nonce=uuid.uuid4();value,_=self.follow(row,client_reference=nonce)
        self.assertFalse(self.follow(row,client_reference=nonce)[1])
        self.error(ErrorCode.CONFLICT,self.follow,row)
        withdrawn,changed=v.unfollow(self.info(self.buyer).context,value['id']);self.assertTrue(changed)
        self.assertFalse(withdrawn['active']);self.assertIsNone(withdrawn['available'])
        self.assertFalse(self.follow(row,client_reference=nonce)[0]['active'])
        fresh,_=self.follow(row);self.assertNotEqual(fresh['id'],value['id'])
        self.assertFalse(v.unfollow(self.info(self.buyer).context,value['id'])[1]);self.assertEqual(Follow.objects.filter(active=True).count(),1)

    def test_hidden_preview_follow_becomes_tombstone_without_copied_terms(self):
        row,_=self.publish(self.approved());value,_=self.follow(row);self.remove(row,staff=True)
        item=v.follows(self.info(self.buyer))['items'][0]
        self.assertFalse(item['available']);self.assertIsNone(item['preview']);self.assertTrue(item['active'])
        self.assertNotIn('configuration',item)
        self.error(ErrorCode.NOT_FOUND,v.detail,self.info(self.buyer),row['id'])
        self.assertTrue(v.unfollow(self.info(self.buyer).context,value['id'])[1])

    def test_unfollow_is_owned_and_works_offline_or_with_gate_disabled(self):
        row,_=self.publish(self.approved());value,_=self.follow(row)
        self.error(ErrorCode.NOT_FOUND,v.unfollow,self.info(self.admin).context,value['id'])
        settings.POLICY['auction_previews']['enabled']=False;self.remote.reset_mock()
        self.assertIsNone(v.follows(self.info(self.buyer))['items'][0]['preview'])
        self.assertTrue(v.unfollow(self.info(self.buyer).context,value['id'])[1]);self.remote.assert_not_called()

    def test_follow_caps_and_fixed_window_count_only_committed_new_preferences(self):
        row,_=self.publish(self.approved());other,_=self.publish(self.approved(product_id=self.third.pk))
        settings.POLICY['auction_previews']['follows_per_window']=1
        nonce=uuid.uuid4();value,_=self.follow(row,client_reference=nonce);self.follow(row,client_reference=nonce)
        self.error(ErrorCode.RATE_LIMITED,self.follow,other)
        self.assertEqual(RateBucket.objects.get().count,1)
        RateBucket.objects.update(resets_at=timezone.now()-timedelta(seconds=1))
        settings.POLICY['auction_previews']['max_follows']=1
        self.error(ErrorCode.AUCTION_FOLLOW_LIMIT,self.follow,other)
        self.assertTrue(v.unfollow(self.info(self.buyer).context,value['id'])[1])
        settings.POLICY['auction_previews']['max_retained_follows']=1
        self.error(ErrorCode.AUCTION_FOLLOW_LIMIT,self.follow,other)

    def test_unfollowed_expiry_is_fixed_logical_and_cleanup_bounded(self):
        row,_=self.publish(self.approved());nonce=uuid.uuid4();value,_=self.follow(row,client_reference=nonce)
        value,_=v.unfollow(self.info(self.buyer).context,value['id']);deadline=value['expires_at']
        settings.POLICY['auction_previews']['unfollowed_retention_days']=1
        self.assertEqual(v.unfollow(self.info(self.buyer).context,value['id'])[0]['expires_at'],deadline)
        Follow.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.error(ErrorCode.AUCTION_FOLLOW_EXPIRED,self.follow,row,client_reference=nonce)
        self.assertEqual(v.follows(self.info(self.buyer),include_unfollowed=True)['items'],[])
        self.assertEqual(v.prune_follows(),1);self.assertEqual(v.prune_follows(),0)
        self.assertTrue(Preview.objects.exists())

    def test_source_plan_cleanup_cascades_preview_events_and_preferences(self):
        plan=self.approved();row,_=self.publish(plan);self.follow(row);self.change(plan,'CANCEL')
        Plan.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(plans.prune(),1)
        self.assertEqual((Preview.objects.count(),Event.objects.count(),Follow.objects.count()),(0,0,0))
        self.assertTrue(ManagedProduct.objects.filter(pk=self.product.pk).exists())

    def test_publication_and_moderation_audit_rollback_together(self):
        plan=self.approved()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Simulated event failure')):
            with self.assertRaises(RuntimeError):self.publish(plan)
        self.assertEqual(Preview.objects.count(),0)
        row,_=self.publish(plan)
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Simulated event failure')):
            with self.assertRaises(RuntimeError):self.remove(row)
        self.assertEqual(Preview.objects.get().status,'PUBLISHED');self.assertEqual(Event.objects.count(),1)

    def test_follow_failure_rolls_back_rate_budget(self):
        row,_=self.publish(self.approved())
        with patch.object(Follow.objects,'create',side_effect=RuntimeError('Simulated preference failure')):
            with self.assertRaises(RuntimeError):self.follow(row)
        self.assertEqual(Follow.objects.count(),0);self.assertEqual(RateBucket.objects.count(),0)

    def test_database_unique_publication_and_active_follow(self):
        row,_=self.publish(self.approved());self.follow(row);source=Preview.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            Preview.objects.create(plan=source.plan,owner=self.seller,plan_revision=3,configuration=source.configuration,product_snapshot=source.product_snapshot,
                title=source.title,currency=source.currency,starts_at=source.starts_at,ends_at=source.ends_at)
        with self.assertRaises(IntegrityError),transaction.atomic():
            Follow.objects.create(owner=self.buyer,preview=source,client_reference=uuid.uuid4())

    def test_auth_and_follow_demo_gates(self):
        row,_=self.publish(self.approved())
        self.error(ErrorCode.AUTH_REQUIRED,v.follow,self.info(AnonymousUser()),row['id'],uuid.uuid4(),True)
        self.error(ErrorCode.AUCTION_PREVIEW_ACK_REQUIRED,self.follow,row,demo_accepted=False)
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.follow,row)

    def test_queries_do_not_write_or_collect_activity(self):
        row,_=self.publish(self.approved());self.follow(row)
        before=(list(Preview.objects.values()),list(Event.objects.values()),list(Follow.objects.values()),list(RateBucket.objects.values()))
        v.listing(self.info());v.detail(self.info(),row['id']);v.follows(self.info(self.buyer));v.private_detail(self.info().context,row['id'])
        self.assertEqual(before,(list(Preview.objects.values()),list(Event.objects.values()),list(Follow.objects.values()),list(RateBucket.objects.values())))

    def api(self,query,variables=None,user=None,anonymous=False,csrf=False):
        client=Client(enforce_csrf_checks=csrf)
        if not anonymous:client.force_login(user or self.seller)
        return client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json')

    def test_graphql_publication_public_details_private_types_and_follow_controls(self):
        plan=self.approved()
        query='mutation($p:ID!,$r:UUID!){publishMyDemoAuctionPreview(planId:$p,expectedPlanRevision:3,clientReference:$r,demoAccepted:true,publicAccepted:true){ok publication{id status} errors{code}}}'
        out=self.api(query,dict(p=str(plan['id']),r=str(uuid.uuid4()))).json()['data']['publishMyDemoAuctionPreview']
        self.assertTrue(out['ok']);id=out['publication']['id']
        query='query($id:UUID!){demoAuctionPreview(id:$id){title configuration{startingPrice} isDemo biddingEnabled store{id} product{id}}}'
        out=self.api(query,dict(id=id),anonymous=True).json()['data']['demoAuctionPreview'];self.assertFalse(out['biddingEnabled'])
        self.assertIn('errors',self.api('query($id:UUID!){demoAuctionPreview(id:$id){planId ownerId events{reason}}}',dict(id=id),anonymous=True).json())
        query='mutation($id:UUID!,$r:UUID!){followDemoAuctionPreview(id:$id,clientReference:$r,demoAccepted:true){ok follow{id active available preview{title}} errors{code}}}'
        follow=self.api(query,dict(id=id,r=str(uuid.uuid4())),self.buyer).json()['data']['followDemoAuctionPreview']
        self.assertTrue(follow['ok']);self.assertTrue(follow['follow']['available'])
        query='mutation($id:ID!){unfollowMyDemoAuctionPreview(id:$id){ok follow{active available} errors{code}}}'
        out=self.api(query,dict(id=follow['follow']['id']),self.buyer).json()['data']['unfollowMyDemoAuctionPreview']
        self.assertTrue(out['ok']);self.assertFalse(out['follow']['active']);self.assertIsNone(out['follow']['available'])

    def test_graphql_moderation_csrf_and_public_policy(self):
        row,_=self.publish(self.approved())
        query='mutation($id:UUID!,$r:UUID!){hideDemoAuctionPreview(id:$id,clientReference:$r,expectedRevision:1,demoAccepted:true,reason:"MISLEADING"){ok publication{status events{reason}} errors{code}}}'
        values=dict(id=str(row['id']),r=str(uuid.uuid4()))
        self.assertEqual(self.api(query,values,self.admin,csrf=True).status_code,403)
        result=self.api(query,values,self.admin).json()['data']['hideDemoAuctionPreview'];self.assertTrue(result['ok'])
        out=self.api('{publicConfig{auctionPreviews{enabled biddingEnabled isDemo}}}',anonymous=True).json()['data']['publicConfig']['auctionPreviews']
        self.assertEqual(out,dict(enabled=True,biddingEnabled=False,isDemo=True))

    def test_policy_and_cleanup_command(self):
        for key,value in [('SCAN_LIMIT','20'),('PAGE_SIZE','0'),('MAX_FOLLOWS','1001'),('MAX_RETAINED_FOLLOWS','1')]:
            with patch.dict(os.environ,{'POLICY_AUCTION_PREVIEWS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()
        row,_=self.publish(self.approved());follow,_=self.follow(row);v.unfollow(self.info(self.buyer).context,follow['id'])
        Follow.objects.update(expires_at=timezone.now()-timedelta(seconds=1));settings.POLICY['auction_previews']['enabled']=False
        out=io.StringIO();call_command('prune_inactive_auction_follows',stdout=out);self.assertIn('removed: 1',out.getvalue())

    def test_malformed_native_variant_contract_fails_closed(self):
        row,_=self.publish(self.approved())
        for native in ({'id':'wrong','name':'Card','slug':'card','variants':[]},
                       {'id':self.product.saleor_id,'name':'Card','slug':'card','variants':{}},
                       {'id':self.product.saleor_id,'name':'Card','slug':'card','variants':[{}]}):
            with patch('apps.catalog.schema.saleor_query',return_value={'product':native}):
                self.error(ErrorCode.PROVIDER_UNAVAILABLE,v.detail,self.info(),row['id'])
        self.assertEqual(Preview.objects.get().status,'PUBLISHED')

    def test_follows_keyset_and_inactive_retention_do_not_expose_other_owner(self):
        first,_=self.publish(self.approved());second,_=self.publish(self.approved(product_id=self.third.pk))
        one,_=self.follow(first);self.follow(second);self.follow(first,user=self.other)
        settings.POLICY['auction_previews']['page_size']=1
        page=v.follows(self.info(self.buyer));self.assertTrue(page['has_next_page'])
        next_page=v.follows(self.info(self.buyer),before_id=page['end_id']);self.assertFalse(next_page['has_next_page'])
        self.assertNotEqual(page['items'][0]['id'],next_page['items'][0]['id'])
        v.unfollow(self.info(self.buyer).context,one['id'])
        self.assertFalse(v.follows(self.info(self.buyer))['has_next_page'])
        self.error(ErrorCode.VALIDATION_INVALID,v.follows,self.info(self.buyer),include_unfollowed=None)
        self.assertEqual(Follow.objects.filter(owner=self.other).count(),1)
