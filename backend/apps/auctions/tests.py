# SPDX-License-Identifier: AGPL-3.0-only
"""Private auction proposals, frozen terms, native read guards and nonfinancial review."""
import copy
import io
import os
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.conversations import tests as fixture
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import plans as p
from .models import AuctionPlan as Plan, AuctionPlanEvent as Event


class AuctionPlanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.ProductCommentTests.setUpTestData.__func__(cls)
        cls.product.variant_id='variant-1';cls.product.save()
        cls.second.variant_id='variant-2';cls.second.save()
        cls.third=ManagedProduct.objects.create(store=cls.store,saleor_id='third-product',variant_id='variant-3',name='Third Card',slug='third',sku='THIRD',
            product_type_id='type',price=200,desired_published=True,sync_status='READY',created_by=cls.seller,updated_by=cls.seller)
        cls.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename__in=['view_auction_plans','review_auction_plans']))

    def setUp(self):
        policy=copy.deepcopy(settings.POLICY);policy['auction_plans']['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        variants={'saleor-product':'variant-1','other-product':'variant-2','third-product':'variant-3'}
        self.remote=self.enterContext(patch('apps.catalog.schema.saleor_query',side_effect=lambda query,v:{'product':{
            'id':v['id'],'name':'Public Card','slug':'public-card','variants':[{'id':variants[v['id']]}],'media':[]}}))

    def info(self,user=None):return SimpleNamespace(context=SimpleNamespace(user=user or self.seller))

    def config(self,**changes):
        start=timezone.now()+timedelta(days=1)
        result=dict(title='Example auction proposal',participation_terms='Adults accepting the published terms.',fee_notice='Only the stated buyer fee is proposed.',
            cancellation_rules='Configuration may be cancelled before a live auction is created.',withdrawal_rules='Withdrawal requires human review.',
            compensation_rules='No compensation is executed in this demonstration.',sco_rules='Second chance offers require explicit consent.',
            currency='VND',starting_price='100000',bid_increment='1000',buyer_fee='0',deposit_minimum='10000',deposit_percent='10',
            settlement_mode='POSTPAID_DEPOSIT',max_bids=0,payment_hours=24,starts_at=start,ends_at=start+timedelta(hours=1))
        result.update(changes);return result

    def create(self,**changes):
        values=dict(product_id=self.product.pk,client_reference=uuid.uuid4(),input=self.config(),demo_accepted=True)
        values.update(changes);return p.create(self.info(),**values)

    def change(self,row,action,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=row['revision'],action=action,demo_accepted=True)
        if action in ('APPROVED','NEEDS_INFO','REJECTED','ADMIN_CANCEL'):values['message']='Reviewed configuration only.'
        values.update(changes)
        return p.change(self.info(self.admin) if action in ('APPROVED','NEEDS_INFO','REJECTED','ADMIN_CANCEL') else self.info(),**values)

    def error(self,code,fn,*args,**kwargs):
        with self.assertRaises(DomainError) as caught:fn(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)

    def test_configuration_review_cycle_never_opens_bidding_or_writes_stock(self):
        before=ManagedProduct.objects.filter(pk=self.product.pk).values().get()
        with patch('apps.catalog.admin_client.admin_query',side_effect=AssertionError('No native writes permitted')):
            row,changed=self.create();self.assertTrue(changed);self.assertEqual(row['status'],'DRAFT')
            row,_=self.change(row,'EDIT',input=self.config(title='Revised proposal'))
            row,_=self.change(row,'SUBMIT');row,_=self.change(row,'NEEDS_INFO')
            row,_=self.change(row,'EDIT',input=self.config(title='Corrected proposal'))
            row,_=self.change(row,'SUBMIT');row,_=self.change(row,'APPROVED')
            self.assertEqual(row['status'],'APPROVED');self.assertEqual(row['approval_scope'],'CONFIGURATION_ONLY')
            for key in ('bidding_enabled','inventory_reserved','publicly_listed'):self.assertFalse(row[key])
            self.assertTrue(row['is_demo']);self.assertEqual(row['source'],'AUCTION_CONFIGURATION_DEMO')
            self.assertEqual(before,ManagedProduct.objects.filter(pk=self.product.pk).values().get())
            self.assertEqual(row['events'][0]['configuration']['title'],'Example auction proposal')
            self.assertEqual(row['events'][-1]['configuration']['title'],'Corrected proposal')
            self.assertEqual(row['revision'],7)

    def test_private_owner_scope_and_summary_redaction(self):
        row,_=self.create()
        self.error(ErrorCode.NOT_FOUND,p.detail,self.info(self.other).context,row['id'])
        self.assertEqual(p.listing(self.info(self.other).context)['items'],[])
        self.assertNotIn('owner_id',row);self.assertIsNone(row['events'][0]['actor_id'])
        for key in ('configuration','events','product_snapshot'):
            self.assertNotIn(key,p.listing(self.info().context)['items'][0])
        self.assertEqual(p.detail(self.info(self.admin).context,row['id'],staff=True)['owner_id'],self.seller.pk)
        self.error(ErrorCode.NOT_FOUND,p.change,self.info(self.other),row['id'],uuid.uuid4(),1,'CANCEL',True)

    def test_view_and_review_permissions_are_separate(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        self.admin.user_permissions.remove(Permission.objects.get(codename='review_auction_plans',content_type__app_label='auctions'))
        self.assertTrue(p.listing(self.info(self.admin).context,staff=True)['items'])
        self.error(ErrorCode.AUTH_FORBIDDEN,self.change,row,'APPROVED')
        self.admin.user_permissions.add(Permission.objects.get(codename='review_auction_plans',content_type__app_label='auctions'))
        self.admin.user_permissions.remove(Permission.objects.get(codename='view_auction_plans',content_type__app_label='auctions'))
        self.error(ErrorCode.AUTH_FORBIDDEN,p.listing,self.info(self.admin).context,staff=True)
        self.assertTrue(self.change(row,'APPROVED')[1])

    def test_role_staff_and_self_review_do_not_bypass_permissions(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        self.seller.role='ADMIN';self.seller.is_superuser=True;self.seller.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,p.change,self.info(),row['id'],uuid.uuid4(),row['revision'],'APPROVED',True,message='Self review')
        self.admin.role='CUSTOMER';self.admin.is_staff=True;self.admin.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,p.listing,self.info(self.admin).context,staff=True)

    def test_only_active_seller_own_product_can_be_selected(self):
        self.error(ErrorCode.NOT_FOUND,self.create,product_id=self.second.pk)
        self.error(ErrorCode.AUTH_FORBIDDEN,p.create,self.info(self.buyer),self.product.pk,uuid.uuid4(),self.config(),True)
        self.store.is_active=False;self.store.save()
        self.error(ErrorCode.NOT_FOUND,self.create)
        self.assertEqual(Plan.objects.count(),0)

    def test_missing_native_variant_or_unready_product_rejected(self):
        ManagedProduct.objects.filter(pk=self.product.pk).update(variant_id='')
        self.error(ErrorCode.AUCTION_PLAN_PRODUCT,self.create)
        ManagedProduct.objects.filter(pk=self.product.pk).update(variant_id='variant-1',sync_status='PENDING')
        self.error(ErrorCode.NOT_FOUND,self.create)

    def test_create_requires_ack_and_gate_but_cancel_works_when_disabled(self):
        self.error(ErrorCode.AUCTION_PLAN_ACK_REQUIRED,self.create,demo_accepted=False)
        row,_=self.create();settings.POLICY['auction_plans']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.create,product_id=self.third.pk)
        self.assertTrue(self.change(row,'CANCEL')[1])

    def test_auth_and_inactive_owner_gates(self):
        self.error(ErrorCode.AUTH_REQUIRED,p.listing,self.info(AnonymousUser()).context)
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        User.objects.filter(pk=self.seller.pk).update(is_active=False)
        self.error(ErrorCode.AUCTION_PLAN_PRODUCT,self.change,row,'APPROVED')
        self.error(ErrorCode.AUTH_REQUIRED,self.change,row,'CANCEL')

    def test_exact_money_scales_modes_and_zero_unlimited_count(self):
        row,_=self.create(input=self.config(currency='USD',starting_price='10.00',bid_increment='0.01',buyer_fee='1.25',deposit_minimum='0',deposit_percent='5'))
        self.assertEqual(row['configuration']['starting_price'],'10.00');self.assertEqual(row['configuration']['max_bids'],0)
        self.change(row,'CANCEL')
        row,_=self.create(input=self.config(settlement_mode='FULL_COVERAGE',deposit_percent='0',deposit_minimum='0'))
        self.assertEqual(row['configuration']['settlement_mode'],'FULL_COVERAGE')

    def test_bad_money_percent_modes_and_counts_are_rejected(self):
        for changes in (dict(starting_price='0'),dict(bid_increment='0'),dict(buyer_fee='NaN'),dict(starting_price='Infinity'),dict(starting_price='0.1'),
                        dict(deposit_percent='100.01'),dict(settlement_mode='FULL_COVERAGE'),dict(deposit_percent='0',deposit_minimum='0'),
                        dict(max_bids=-1),dict(max_bids=True),dict(payment_hours=0),dict(currency='BTC'),dict(starting_price='1000000000001')):
            self.error(ErrorCode.VALIDATION_INVALID,self.create,input=self.config(**changes))
        self.assertEqual(Plan.objects.count(),0)

    def test_terms_dates_keys_and_schedule_bounds(self):
        now=timezone.now()
        for changes in (dict(title=''),dict(sco_rules='X'*2001),dict(ends_at=now-timedelta(days=1)),dict(starts_at=now.replace(tzinfo=None)),
                        dict(starts_at=now-timedelta(days=1),ends_at=now),dict(starts_at=now+timedelta(days=100),ends_at=now+timedelta(days=101)),
                        dict(starts_at=now+timedelta(days=1),ends_at=now+timedelta(days=20))):
            self.error(ErrorCode.VALIDATION_INVALID,self.create,input=self.config(**changes))
        data=self.config();data['unknown']='value'
        self.error(ErrorCode.VALIDATION_INVALID,self.create,input=data)

    def test_create_replay_is_current_state_and_does_not_recheck_upstream(self):
        nonce=uuid.uuid4();data=self.config();row,_=self.create(client_reference=nonce,input=data)
        row,_=self.change(row,'CANCEL');self.remote.reset_mock()
        same,changed=self.create(client_reference=nonce,input=data)
        self.assertFalse(changed);self.assertEqual(same['status'],'CANCELLED');self.remote.assert_not_called()
        self.error(ErrorCode.CONFLICT,self.create,client_reference=nonce,input={**data,'title':'Changed'})
        self.assertEqual(Plan.objects.count(),1)

    def test_command_nonce_retry_conflict_and_cross_action(self):
        row,_=self.create();nonce=uuid.uuid4()
        first,_=self.change(row,'SUBMIT',client_reference=nonce)
        self.remote.reset_mock();same,changed=self.change(row,'SUBMIT',client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(first['revision'],same['revision']);self.remote.assert_not_called()
        self.error(ErrorCode.CONFLICT,self.change,row,'CANCEL',client_reference=nonce)
        self.error(ErrorCode.CONFLICT,self.create,product_id=self.third.pk,client_reference=nonce)
        self.assertEqual(Event.objects.count(),2)

    def test_stale_revision_and_locked_configuration(self):
        row,_=self.create();submitted,_=self.change(row,'SUBMIT')
        self.error(ErrorCode.CONFLICT,self.change,row,'EDIT',input=self.config())
        self.error(ErrorCode.AUCTION_PLAN_STATE,self.change,submitted,'EDIT',input=self.config())
        approved,_=self.change(submitted,'APPROVED')
        self.error(ErrorCode.AUCTION_PLAN_STATE,self.change,approved,'EDIT',input=self.config())
        self.assertTrue(self.change(approved,'CANCEL')[1])

    def test_product_revision_requires_owner_edit_before_resubmission(self):
        row,_=self.create();ManagedProduct.objects.filter(pk=self.product.pk).update(revision=2,name='Updated Card')
        self.error(ErrorCode.CONFLICT,self.change,row,'SUBMIT')
        row,_=self.change(row,'EDIT',input=self.config())
        self.assertEqual(row['product_snapshot']['revision'],2)
        self.assertEqual(self.change(row,'SUBMIT')[0]['status'],'SUBMITTED')

    def test_native_visibility_variant_binding_and_failure_do_not_submit(self):
        row,_=self.create()
        for response,code in [({'product':None},ErrorCode.AUCTION_PLAN_PRODUCT),({'product':{'id':'saleor-product','variants':[]}},ErrorCode.AUCTION_PLAN_PRODUCT),
                              ({'product':{'id':'wrong','variants':[]}},ErrorCode.PROVIDER_UNAVAILABLE),({'product':{'id':'saleor-product','variants':{}}},ErrorCode.PROVIDER_UNAVAILABLE)]:
            with patch('apps.catalog.schema.saleor_query',return_value=response):self.error(code,self.change,row,'SUBMIT')
        with patch('apps.catalog.schema.saleor_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,self.change,row,'SUBMIT')
        self.assertEqual(Plan.objects.get().status,'DRAFT');self.assertEqual(Event.objects.count(),1)

    def test_approval_rechecks_public_product_and_schedule(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):
            self.error(ErrorCode.AUCTION_PLAN_PRODUCT,self.change,row,'APPROVED')
        start=row['configuration']['starts_at']
        with patch('apps.auctions.plans.timezone.now',return_value=start+timedelta(seconds=1)):
            self.error(ErrorCode.VALIDATION_INVALID,self.change,row,'APPROVED')
        self.assertEqual(Plan.objects.get().status,'SUBMITTED')

    def test_rejection_needs_info_do_not_require_native_availability(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        self.remote.reset_mock();row,_=self.change(row,'REJECTED')
        self.remote.assert_not_called();self.assertIsNotNone(row['expires_at'])
        self.error(ErrorCode.AUCTION_PLAN_STATE,self.change,row,'APPROVED')
        self.assertTrue(self.create()[1])

    def test_owner_cancel_after_lost_seller_role_or_paused_store(self):
        row,_=self.create();self.seller.role='CUSTOMER';self.seller.save();self.store.is_suspended=True;self.store.save()
        self.assertTrue(self.change(row,'CANCEL')[1])
        self.assertEqual(Event.objects.count(),2)

    def test_duplicate_product_and_owner_quotas(self):
        row,_=self.create();self.error(ErrorCode.AUCTION_PLAN_STATE,self.create)
        settings.POLICY['auction_plans']['max_open']=1
        self.error(ErrorCode.AUCTION_PLAN_LIMIT,self.create,product_id=self.third.pk)
        self.change(row,'CANCEL');settings.POLICY['auction_plans']['max_retained']=1
        self.error(ErrorCode.AUCTION_PLAN_LIMIT,self.create)

    def test_event_cap_keeps_approval_and_cancel_available(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        settings.POLICY['auction_plans']['max_events']=2
        self.error(ErrorCode.AUCTION_PLAN_LIMIT,self.change,row,'NEEDS_INFO')
        row,_=self.change(row,'APPROVED');self.assertTrue(self.change(row,'CANCEL')[1])
        self.assertEqual(Event.objects.count(),4)

    def test_state_event_and_created_plan_rollback_together(self):
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertEqual(Plan.objects.count(),0)
        row,_=self.create()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.change(row,'SUBMIT')
        self.assertEqual(Plan.objects.get().status,'DRAFT');self.assertEqual(Event.objects.count(),1)

    def test_terminal_expiry_cleanup_and_snapshot_deadline(self):
        row,_=self.create();nonce=uuid.uuid4();row,_=self.change(row,'CANCEL',client_reference=nonce)
        deadline=row['expires_at'];settings.POLICY['auction_plans']['closed_retention_days']=1
        self.assertEqual(p.detail(self.info().context,row['id'])['expires_at'],deadline)
        Plan.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.error(ErrorCode.AUCTION_PLAN_EXPIRED,p.detail,self.info().context,row['id'])
        self.assertEqual(p.listing(self.info().context)['items'],[])
        self.error(ErrorCode.AUCTION_PLAN_EXPIRED,self.change,row,'CANCEL',client_reference=nonce,expected_revision=1)
        settings.POLICY['auction_plans']['enabled']=False
        out=io.StringIO();call_command('prune_closed_auction_plans',stdout=out)
        self.assertIn('removed: 1',out.getvalue());self.assertEqual(Event.objects.count(),0)
        self.assertTrue(ManagedProduct.objects.filter(pk=self.product.pk).exists())

    def test_cleanup_bounded_and_open_plans_keep_history(self):
        row,_=self.create();self.change(row,'CANCEL')
        row,_=self.create();self.change(row,'CANCEL')
        Plan.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.create();settings.POLICY['auction_plans']['cleanup_batch_size']=1
        self.assertEqual(p.prune(),1);self.assertEqual(p.prune(),1);self.assertEqual(p.prune(),0)
        self.assertEqual(Plan.objects.get().status,'DRAFT')

    def test_list_keyset_filters_and_queries_do_not_write(self):
        self.create();self.create(product_id=self.third.pk)
        settings.POLICY['auction_plans']['page_size']=1
        before=list(Plan.objects.values());page=p.listing(self.info().context,status='DRAFT')
        self.assertTrue(page['has_next_page']);self.assertFalse(p.listing(self.info().context,before_id=page['end_id'])['has_next_page'])
        p.detail(self.info().context,page['items'][0]['id']);self.assertEqual(before,list(Plan.objects.values()))
        self.error(ErrorCode.VALIDATION_INVALID,p.listing,self.info().context,status='OPEN')

    def test_database_unique_open_product_and_nonce(self):
        self.create();row=Plan.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            Plan.objects.create(owner=self.seller,product=self.product,configuration=row.configuration,product_snapshot=row.product_snapshot)
        event=Event.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            Event.objects.create(plan=row,actor=self.seller,client_reference=event.client_reference,digest='x'*64,action='EDIT',status='DRAFT',revision=2,configuration=row.configuration,product_snapshot=row.product_snapshot)

    def api(self,query,variables=None,user=None,csrf=False):
        client=Client(enforce_csrf_checks=csrf);client.force_login(user or self.seller)
        return client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json')

    def test_graphql_create_submit_review_and_private_summary(self):
        names={k:''.join([k.split('_')[0]]+[part.title() for part in k.split('_')[1:]]) for k in self.config()}
        data={names[k]:v.isoformat() if hasattr(v,'isoformat') else v for k,v in self.config().items()}
        query='mutation($p:UUID!,$r:UUID!,$v:AuctionConfigurationInput!){createMyDemoAuctionPlan(productId:$p,clientReference:$r,input:$v,demoAccepted:true){ok plan{id revision configuration{maxBids startingPrice} biddingEnabled publiclyListed inventoryReserved} errors{code}}}'
        result=self.api(query,dict(p=str(self.product.pk),r=str(uuid.uuid4()),v=data)).json()['data']['createMyDemoAuctionPlan']
        self.assertTrue(result['ok']);id=result['plan']['id']
        query='mutation($id:ID!,$r:UUID!){submitMyDemoAuctionPlan(id:$id,clientReference:$r,expectedRevision:1,demoAccepted:true){ok errors{code}}}'
        self.assertTrue(self.api(query,dict(id=id,r=str(uuid.uuid4()))).json()['data']['submitMyDemoAuctionPlan']['ok'])
        query='mutation($id:ID!,$r:UUID!){reviewDemoAuctionPlan(id:$id,clientReference:$r,expectedRevision:2,demoAccepted:true,decision:"APPROVED",message:"Configuration reviewed."){ok plan{status approvalScope biddingEnabled} errors{code}}}'
        result=self.api(query,dict(id=id,r=str(uuid.uuid4())),self.admin).json()['data']['reviewDemoAuctionPlan']
        self.assertTrue(result['ok']);self.assertFalse(result['plan']['biddingEnabled'])
        summary=self.api('{myAuctionPlans{items{configuration{title} events{action} ownerId}}}').json()['data']['myAuctionPlans']['items']
        self.assertEqual(summary,[dict(configuration=None,events=None,ownerId=None)])
        foreign=self.api('query($id:ID!){myAuctionPlan(id:$id){title}}',dict(id=id),self.other).json()
        self.assertEqual(foreign['errors'][0]['extensions']['code'],'NOT_FOUND')

    def test_graphql_csrf_no_owner_action_via_reviewer_and_policy_flags(self):
        row,_=self.create()
        query='mutation($id:ID!,$r:UUID!){reviewDemoAuctionPlan(id:$id,clientReference:$r,expectedRevision:1,demoAccepted:true,decision:"EDIT",message:"Invalid."){ok errors{code}}}'
        result=self.api(query,dict(id=str(row['id']),r=str(uuid.uuid4())),self.admin).json()['data']['reviewDemoAuctionPlan']
        self.assertEqual(result['errors'][0]['code'],'VALIDATION_INVALID')
        self.assertEqual(self.api('mutation{logout{ok}}',csrf=True).status_code,403)
        result=self.api('{publicConfig{auctionPlans{enabled biddingEnabled isDemo}}}').json()['data']['publicConfig']
        self.assertEqual(result['auctionPlans'],dict(enabled=True,biddingEnabled=False,isDemo=True));self.assertFalse(settings.POLICY['features']['auctions'])

    def test_policy_limits(self):
        for key,value in [('MAX_EVENTS','3'),('MAX_OPEN','101'),('MAX_RETAINED','1'),('MAX_DURATION_HOURS','721'),('PAGE_SIZE','0')]:
            with patch.dict(os.environ,{'POLICY_AUCTION_PLANS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_edit_and_cancel_keep_original_configuration_history(self):
        row,_=self.create();data=self.config(title='GraphQL revised plan')
        camel=lambda key:key.split('_')[0]+''.join(part.title() for part in key.split('_')[1:])
        values={camel(k):v.isoformat() if hasattr(v,'isoformat') else v for k,v in data.items()}
        query='mutation($id:ID!,$r:UUID!,$v:AuctionConfigurationInput!){editMyDemoAuctionPlan(id:$id,clientReference:$r,expectedRevision:1,input:$v,demoAccepted:true){ok plan{revision title events{configuration{title}}} errors{code}}}'
        result=self.api(query,dict(id=str(row['id']),r=str(uuid.uuid4()),v=values)).json()['data']['editMyDemoAuctionPlan']
        self.assertTrue(result['ok']);self.assertEqual(result['plan']['revision'],2)
        self.assertEqual(result['plan']['events'][0]['configuration']['title'],'Example auction proposal')
        query='mutation($id:ID!,$r:UUID!){cancelMyDemoAuctionPlan(id:$id,clientReference:$r,expectedRevision:2,demoAccepted:true){ok plan{status publiclyListed} errors{code}}}'
        result=self.api(query,dict(id=str(row['id']),r=str(uuid.uuid4()))).json()['data']['cancelMyDemoAuctionPlan']
        self.assertEqual(result['plan']['status'],'CANCELLED');self.assertFalse(result['plan']['publiclyListed'])
