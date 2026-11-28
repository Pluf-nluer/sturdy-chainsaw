# SPDX-License-Identifier: AGPL-3.0-only
"""Local-only demo bids, guarantee coverage, frozen rules and transactional leader updates."""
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
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from . import test_previews as fixture, simulation as s, previews, plans
from .models import DemoAuctionSession as Session, DemoAuctionParticipant as Participant, DemoAuctionBid as Bid, DemoAuctionEvent as Event, DemoGuaranteeEvent as GuaranteeEvent, AuctionPlan, AuctionPreview


class AuctionSimulationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.AuctionPreviewTests.setUpTestData.__func__(cls)
        cls.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename__in=[
            'manage_auction_simulations','record_demo_auction_guarantees','view_auction_simulations']))

    info=fixture.AuctionPreviewTests.info
    config=fixture.AuctionPreviewTests.config
    create=fixture.AuctionPreviewTests.create
    change=fixture.AuctionPreviewTests.change
    approved=fixture.AuctionPreviewTests.approved
    publish=fixture.AuctionPreviewTests.publish
    error=fixture.AuctionPreviewTests.error

    def setUp(self):
        fixture.AuctionPreviewTests.setUp(self)
        settings.POLICY['auction_simulation']['enabled']=True
        self.enterContext(self.settings(DEBUG=True,FUZZY_PANCAKE_ENVIRONMENT='local'))

    def session(self,product_id=None,**values):
        self.plan=self.approved(product_id=product_id or self.product.pk,input=self.config(**values))
        self.preview,_=self.publish(self.plan)
        return s.create(self.info(),self.preview['id'],uuid.uuid4(),True)[0]

    def clock(self,row,after=False):
        return patch('apps.auctions.simulation.timezone.now',return_value=(row['ends_at'] if after else row['starts_at'])+timedelta(seconds=1))

    def stage(self,row,status,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=Session.objects.get(pk=row['id']).revision,status=status,demo_accepted=True)
        values.update(changes)
        if status in ('OPEN','CLOSED'):
            with self.clock(row,after=status=='CLOSED'):return s.stage(self.info(self.admin),**values)
        return s.stage(self.info(self.admin),**values)

    def register(self,row,user=None,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),terms_digest=row['terms_digest'],terms_accepted=True,demo_accepted=True)
        values.update(changes);return s.register(self.info(user or self.buyer),**values)

    def grant(self,member,amount='10000',**changes):
        values=dict(participant_id=member['id'],client_reference=uuid.uuid4(),expected_revision=Participant.objects.get(pk=member['id']).revision,
                    status='CONFIRMED',amount=amount,demo_accepted=True)
        values.update(changes);return s.guarantee(self.info(self.admin),**values)

    def bid(self,row,user=None,amount='100000',**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=Session.objects.get(pk=row['id']).revision,amount=amount,demo_accepted=True)
        values.update(changes)
        with self.clock(row):return s.bid(self.info(user or self.buyer),**values)

    def ready(self,**values):
        row=self.session(**values);member,_=self.register(row);self.grant(member);row,_=self.stage(row,'OPEN');return row,member

    def test_end_to_end_demo_registration_guarantee_bid_close_and_release(self):
        before=ManagedProduct.objects.filter(pk=self.product.pk).values().get()
        row,member=self.ready();bid,changed=self.bid(row)
        self.assertTrue(changed);self.assertEqual(bid['sequence'],1)
        with self.clock(row):
            state=s.detail(self.info(self.buyer),row['id'])
            self.assertEqual(state['current_demo_amount'],'100000');self.assertEqual(state['next_minimum'],'101000')
            self.assertEqual(state['demo_leader_alias'],member['id'])
        state,_=self.stage(row,'CLOSED');self.assertEqual(state['status'],'CLOSED')
        self.assertFalse(state['real_winner_selected']);self.assertFalse(state['order_created'])
        for key in ('psp_verified','real_funds_held','inventory_reserved','real_bidding_enabled'):self.assertFalse(state[key])
        released,_=self.grant(member,'0',status='RELEASED')
        self.assertEqual(released['guarantee_status'],'RELEASED');self.assertFalse(released['real_funds_held'])
        self.assertEqual(before,ManagedProduct.objects.filter(pk=self.product.pk).values().get())

    def test_local_debug_and_policy_gates_cannot_be_bypassed(self):
        row=self.session()
        for options in (dict(DEBUG=False),dict(FUZZY_PANCAKE_ENVIRONMENT='production')):
            with self.settings(**options):self.error(ErrorCode.FEATURE_DISABLED,s.detail,self.info(),row['id'])
        settings.POLICY['auction_simulation']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,s.detail,self.info(),row['id'])

    def test_source_owner_and_registered_member_privacy_after_preview_withdrawal(self):
        row=self.session();self.register(row)
        previews.remove(self.info().context,self.preview['id'],uuid.uuid4(),1,True)
        self.assertEqual(s.detail(self.info(self.buyer),row['id'])['id'],row['id'])
        self.assertEqual(s.detail(self.info(),row['id'])['id'],row['id'])
        self.error(ErrorCode.NOT_FOUND,s.detail,self.info(self.other),row['id'])
        self.assertEqual(s.my_bids(self.info(self.other),row['id']),[])
        self.assertIsNone(s.mine(self.info(self.other),row['id']))

    def test_source_owner_cannot_participate_and_acceptance_digest_is_required(self):
        row=self.session()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.register,row,user=self.seller)
        self.error(ErrorCode.AUCTION_SIMULATION_TERMS,self.register,row,terms_digest='wrong')
        self.error(ErrorCode.AUCTION_SIMULATION_TERMS,self.register,row,terms_accepted=False)
        self.error(ErrorCode.AUCTION_PLAN_ACK_REQUIRED,self.register,row,demo_accepted=False)
        self.assertEqual(Participant.objects.count(),0)

    def test_registration_nonce_and_duplicate_member_do_not_create_guarantee(self):
        row=self.session();nonce=uuid.uuid4();member,_=self.register(row,client_reference=nonce)
        same,changed=self.register(row,client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(member['id'],same['id'])
        self.assertEqual(member['guarantee_status'],'NONE');self.assertFalse(member['psp_verified'])
        self.error(ErrorCode.CONFLICT,self.register,row)
        self.assertEqual(Participant.objects.count(),1)

    def test_admin_guarantee_and_management_permissions_are_separate(self):
        row=self.session();member,_=self.register(row)
        self.admin.user_permissions.remove(Permission.objects.get(codename='record_demo_auction_guarantees',content_type__app_label='auctions'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.grant,member)
        self.assertTrue(self.stage(row,'OPEN')[1])
        self.admin.user_permissions.remove(Permission.objects.get(codename='view_auction_simulations',content_type__app_label='auctions'))
        self.error(ErrorCode.AUTH_FORBIDDEN,s.participants,self.info(self.admin),row['id'])

    def test_self_grant_and_role_staff_permission_bypass_rejected(self):
        row=self.session();member,_=self.register(row,user=self.admin)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.grant,member)
        self.admin.role='CUSTOMER';self.admin.is_staff=True;self.admin.save()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.stage,row,'OPEN')

    def test_bid_without_sufficient_demo_guarantee_cannot_change_leader(self):
        row=self.session();member,_=self.register(row);self.stage(row,'OPEN')
        self.error(ErrorCode.AUCTION_DEMO_GUARANTEE,self.bid,row)
        self.grant(member,'9999')
        self.error(ErrorCode.AUCTION_DEMO_GUARANTEE,self.bid,row)
        self.assertEqual(Session.objects.get().bid_count,0);self.assertEqual(Bid.objects.count(),0)

    def test_full_coverage_includes_fixed_fee_and_exact_decimal(self):
        row=self.session(currency='USD',starting_price='10.00',bid_increment='0.01',buyer_fee='1.25',settlement_mode='FULL_COVERAGE',deposit_percent='0',deposit_minimum='0')
        member,_=self.register(row);self.grant(member,'11.24');self.stage(row,'OPEN')
        self.error(ErrorCode.AUCTION_DEMO_GUARANTEE,self.bid,row,amount='10.00')
        self.grant(member,'11.25');self.assertTrue(self.bid(row,amount='10.00')[1])
        self.error(ErrorCode.AUCTION_DEMO_GUARANTEE,self.bid,row,amount='10.01')
        self.grant(member,'11.26');self.assertTrue(self.bid(row,amount='10.01')[1])

    def test_postpaid_deposit_rounds_up_to_currency_unit(self):
        row=self.session(starting_price='101',bid_increment='1',deposit_percent='1',deposit_minimum='0')
        member,_=self.register(row)
        self.assertEqual(member['required_for_next_bid'],'2')
        self.grant(member,'2');self.stage(row,'OPEN');self.assertTrue(self.bid(row,amount='101')[1])

    def test_price_increment_lattice_minimum_and_scale(self):
        row,_=self.ready()
        for amount in ('99999','100001','100000.1','NaN','-1'):
            self.error(ErrorCode.AUCTION_BID_INVALID if amount in ('99999','100001') else ErrorCode.VALIDATION_INVALID,self.bid,row,amount=amount)
        self.bid(row);self.error(ErrorCode.AUCTION_BID_INVALID,self.bid,row,amount='100000')
        self.assertTrue(self.bid(row,amount='102000')[1])

    def test_stale_competing_bid_cannot_overwrite_leader(self):
        row,first=self.ready();second,_=self.register(row,user=self.other);self.grant(second)
        old_revision=Session.objects.get().revision;self.bid(row)
        self.error(ErrorCode.CONFLICT,self.bid,row,user=self.other,amount='101000',expected_revision=old_revision)
        self.assertTrue(self.bid(row,user=self.other,amount='101000')[1])
        self.assertEqual(Session.objects.get().leader_alias,second['id']);self.assertEqual(Bid.objects.count(),2)

    def test_bid_nonce_replay_after_closure_never_creates_another_bid(self):
        row,_=self.ready();nonce=uuid.uuid4();first,_=self.bid(row,client_reference=nonce)
        self.stage(row,'CLOSED')
        same,changed=s.bid(self.info(self.buyer),row['id'],nonce,1,'100000',True)
        self.assertFalse(changed);self.assertEqual(first['id'],same['id'])
        self.error(ErrorCode.CONFLICT,s.bid,self.info(self.buyer),row['id'],nonce,1,'101000',True)
        self.assertEqual(Bid.objects.count(),1)

    def test_bid_window_closed_cancelled_and_not_open_are_rejected(self):
        row=self.session();member,_=self.register(row);self.grant(member)
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,self.bid,row)
        self.stage(row,'OPEN')
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,s.bid,self.info(self.buyer),row['id'],uuid.uuid4(),2,'100000',True)
        self.stage(row,'CANCELLED');self.error(ErrorCode.AUCTION_SIMULATION_STATE,self.bid,row)

    def test_no_source_visibility_no_new_bid_or_registration(self):
        row,_=self.ready()
        with patch('apps.catalog.schema.saleor_query',return_value={'product':None}):
            self.error(ErrorCode.NOT_FOUND,self.bid,row)
            self.error(ErrorCode.NOT_FOUND,self.register,row,user=self.other)
        self.assertEqual(Bid.objects.count(),0)

    def test_native_failure_does_not_accept_bid(self):
        row,_=self.ready()
        with patch('apps.catalog.schema.saleor_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,self.bid,row)
        self.assertEqual(Session.objects.get().bid_count,0)

    def test_live_plan_cancel_prevents_new_bids_but_session_can_cancel_offline(self):
        row,_=self.ready();self.change(self.plan,'CANCEL')
        self.error(ErrorCode.NOT_FOUND,self.bid,row)
        self.assertEqual(self.stage(row,'CANCELLED')[0]['status'],'CANCELLED')

    def test_guarantee_cannot_decrease_or_release_during_open_window(self):
        row,member=self.ready();self.bid(row)
        self.error(ErrorCode.AUCTION_DEMO_GUARANTEE,self.grant,member,'9999')
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,self.grant,member,'0',status='RELEASED')
        self.assertEqual(Participant.objects.get().guarantee_status,'CONFIRMED')

    def test_guarantee_retry_conflict_caps_and_terminal_release(self):
        row=self.session();member,_=self.register(row);nonce=uuid.uuid4()
        first,_=self.grant(member,client_reference=nonce,expected_revision=1)
        same,changed=self.grant(member,client_reference=nonce,expected_revision=1);self.assertFalse(changed)
        self.error(ErrorCode.CONFLICT,self.grant,member,'11000',client_reference=nonce,expected_revision=1)
        Session.objects.update(limits={**Session.objects.get().limits,'max_guarantee_updates':1})
        self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.grant,member,'11000')
        self.stage(row,'CANCELLED');self.assertTrue(self.grant(member,'0',status='RELEASED')[1])
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,self.grant,member,'0',status='RELEASED')

    def test_rule_limits_are_frozen_and_bind_accepted_digest(self):
        settings.POLICY['auction_simulation'].update(max_bids_per_session=2,max_bids_per_participant=2,max_participants=1)
        row=self.session(max_bids=1);member,_=self.register(row);self.grant(member);self.stage(row,'OPEN')
        settings.POLICY['auction_simulation']['max_bids_per_participant']=100
        self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.register,row,user=self.other)
        self.bid(row);self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.bid,row,amount='101000')
        self.assertEqual(Session.objects.get().limits['effective_bid_limit'],1)

    def test_per_session_operational_cap(self):
        settings.POLICY['auction_simulation']['max_bids_per_session']=1
        row,_=self.ready();self.bid(row)
        self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.bid,row,amount='101000')

    def test_stage_time_checks_close_and_nonce_replay(self):
        row=self.session();nonce=uuid.uuid4()
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,s.stage,self.info(self.admin),row['id'],uuid.uuid4(),1,'OPEN',True)
        opened,_=self.stage(row,'OPEN',client_reference=nonce,expected_revision=1)
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,s.stage,self.info(self.admin),row['id'],uuid.uuid4(),2,'CLOSED',True)
        self.stage(row,'CLOSED')
        same,changed=s.stage(self.info(self.admin),row['id'],nonce,1,'OPEN',True)
        self.assertFalse(changed);self.assertEqual(same['status'],'CLOSED')

    def test_create_nonce_and_one_session_per_preview(self):
        self.plan=self.approved();self.preview,_=self.publish(self.plan);nonce=uuid.uuid4()
        row,_=s.create(self.info(),self.preview['id'],nonce,True)
        self.assertFalse(s.create(self.info(),self.preview['id'],nonce,True)[1])
        self.error(ErrorCode.AUCTION_SIMULATION_STATE,s.create,self.info(),self.preview['id'],uuid.uuid4(),True)
        self.error(ErrorCode.NOT_FOUND,s.create,self.info(self.other),self.preview['id'],uuid.uuid4(),True)

    def test_atomic_bid_failure_rolls_back_leader_and_counts(self):
        row,_=self.ready()
        with patch.object(Bid.objects,'create',side_effect=RuntimeError('Simulated bid storage failure')):
            with self.assertRaises(RuntimeError):self.bid(row)
        session=Session.objects.get();self.assertEqual(session.bid_count,0);self.assertIsNone(session.leader_alias)
        self.assertEqual(Participant.objects.get().bid_count,0)

    def test_atomic_guarantee_and_lifecycle_failure(self):
        row=self.session();member,_=self.register(row)
        with patch.object(GuaranteeEvent.objects,'create',side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.grant(member)
        self.assertEqual(Participant.objects.get().guarantee_status,'NONE')
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.stage(row,'OPEN')
        self.assertEqual(Session.objects.get().status,'SCHEDULED')

    def test_my_history_is_owned_and_alias_has_no_user_identity(self):
        row,_=self.ready();self.bid(row)
        self.assertEqual(len(s.my_bids(self.info(self.buyer),row['id'])),1)
        self.assertEqual(s.my_bids(self.info(self.other),row['id']),[])
        mine=s.mine(self.info(self.buyer),row['id']);self.assertNotIn('user_id',mine)
        self.assertFalse(mine['psp_verified']);self.assertEqual(mine['source'],'ADMIN_DEMO')
        self.assertEqual(s.participants(self.info(self.admin),row['id'])[0]['user_id'],self.buyer.pk)

    def test_expiry_retention_is_independent_of_source_plan_cleanup(self):
        row,_=self.ready();self.bid(row);self.change(self.plan,'CANCEL')
        AuctionPlan.objects.update(expires_at=timezone.now()-timedelta(seconds=1));self.assertEqual(plans.prune(),1)
        self.assertFalse(AuctionPreview.objects.exists());self.assertTrue(Session.objects.exists())
        self.assertEqual(s.detail(self.info(self.buyer),row['id'])['bid_count'],1)
        Session.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.error(ErrorCode.AUCTION_SIMULATION_EXPIRED,s.mine,self.info(self.buyer),row['id'])
        settings.POLICY['auction_simulation']['enabled']=False
        output=io.StringIO();call_command('prune_demo_auction_sessions',stdout=output)
        self.assertIn('removed: 1',output.getvalue())
        self.assertEqual((Participant.objects.count(),Bid.objects.count(),Event.objects.count(),GuaranteeEvent.objects.count()),(0,0,0,0))
        self.assertTrue(User.objects.filter(pk=self.buyer.pk).exists())

    def test_expiry_and_reads_do_not_extend_session_or_collect_activity(self):
        row,_=self.ready();before=list(Session.objects.values());members=list(Participant.objects.values())
        s.detail(self.info(self.buyer),row['id']);s.mine(self.info(self.buyer),row['id']);s.my_bids(self.info(self.buyer),row['id'])
        self.assertEqual(before,list(Session.objects.values()));self.assertEqual(members,list(Participant.objects.values()))
        self.assertEqual(row['expires_at'],row['ends_at']+timedelta(days=30))

    def test_database_constraints_prevent_duplicate_sequence_and_inconsistent_guarantee(self):
        row,_=self.ready();self.bid(row);bid=Bid.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            Bid.objects.create(session=bid.session,participant=bid.participant,user=self.buyer,client_reference=uuid.uuid4(),amount=101000,sequence=1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            Participant.objects.update(guarantee_status='RELEASED')
        with self.assertRaises(IntegrityError),transaction.atomic():
            Session.objects.update(highest_amount=None)

    def test_auth_active_participant_and_lookup_by_preview(self):
        row=self.session();self.assertEqual(s.for_preview(self.info(self.buyer),self.preview['id'])['id'],row['id'])
        self.error(ErrorCode.AUTH_REQUIRED,s.detail,self.info(AnonymousUser()),row['id'])
        member,_=self.register(row);User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.grant,member)
        self.error(ErrorCode.AUTH_REQUIRED,s.mine,self.info(self.buyer),row['id'])

    def api(self,query,variables=None,user=None,csrf=False):
        client=Client(enforce_csrf_checks=csrf);client.force_login(user or self.buyer)
        return client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json')

    def test_graphql_full_bid_path_and_no_private_user_fields(self):
        row=self.session()
        query='mutation($s:UUID!,$r:UUID!,$d:String!){registerMyLocalAuctionParticipation(id:$s,clientReference:$r,termsDigest:$d,termsAccepted:true,demoAccepted:true){ok participant{id guaranteeRevision pspVerified} errors{code}}}'
        result=self.api(query,dict(s=str(row['id']),r=str(uuid.uuid4()),d=row['terms_digest'])).json()['data']['registerMyLocalAuctionParticipation'];self.assertTrue(result['ok'])
        member=result['participant']
        query='mutation($p:UUID!,$r:UUID!){recordDemoAuctionGuarantee(participantId:$p,clientReference:$r,expectedRevision:1,status:"CONFIRMED",amount:"10000",demoAccepted:true){ok participant{guaranteeStatus realFundsHeld} errors{code}}}'
        result=self.api(query,dict(p=member['id'],r=str(uuid.uuid4())),self.admin).json()['data']['recordDemoAuctionGuarantee'];self.assertTrue(result['ok']);self.assertFalse(result['participant']['realFundsHeld'])
        self.stage(row,'OPEN')
        query='mutation($s:UUID!,$r:UUID!){placeMySimulatedAuctionBid(id:$s,clientReference:$r,expectedRevision:2,amount:"100000",demoAccepted:true){ok bid{sequence amount sessionRevision isDemo} errors{code}}}'
        with self.clock(row):result=self.api(query,dict(s=str(row['id']),r=str(uuid.uuid4()))).json()['data']['placeMySimulatedAuctionBid']
        self.assertTrue(result['ok']);self.assertEqual(result['bid']['amount'],'100000')
        self.assertIn('errors',self.api('query($s:UUID!){myDemoAuctionParticipation(id:$s){userId}}',dict(s=str(row['id']))).json())

    def test_graphql_csrf_and_effective_policy_gate(self):
        self.assertEqual(self.api('mutation{logout{ok}}',csrf=True).status_code,403)
        query='{publicConfig{auctionSimulation{enabled isDemo realBiddingEnabled}}}'
        self.assertEqual(self.api(query).json()['data']['publicConfig']['auctionSimulation'],dict(enabled=True,isDemo=True,realBiddingEnabled=False))
        with self.settings(FUZZY_PANCAKE_ENVIRONMENT='production'):
            self.assertFalse(self.api(query).json()['data']['publicConfig']['auctionSimulation']['enabled'])

    def test_policy_bounds(self):
        for key,value in [('MAX_PARTICIPANTS','201'),('MAX_BIDS_PER_SESSION','0'),('MAX_GUARANTEE_UPDATES','101'),('RETENTION_DAYS','366')]:
            with patch.dict(os.environ,{'POLICY_AUCTION_SIMULATION_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_create_activate_and_lookup_by_preview(self):
        self.plan=self.approved();self.preview,_=self.publish(self.plan)
        query='mutation($p:UUID!,$r:UUID!){createMyLocalAuctionSimulation(previewId:$p,clientReference:$r,demoAccepted:true){ok session{id status termsDigest realBiddingEnabled} errors{code}}}'
        result=self.api(query,dict(p=str(self.preview['id']),r=str(uuid.uuid4())),self.seller).json()['data']['createMyLocalAuctionSimulation']
        self.assertTrue(result['ok']);self.assertFalse(result['session']['realBiddingEnabled'])
        id=result['session']['id'];row=s.detail(self.info(),id)
        query='mutation($s:UUID!,$r:UUID!){changeLocalAuctionSimulation(id:$s,clientReference:$r,expectedRevision:1,status:"OPEN",demoAccepted:true){ok session{status revision realWinnerSelected} errors{code}}}'
        with self.clock(row):result=self.api(query,dict(s=id,r=str(uuid.uuid4())),self.admin).json()['data']['changeLocalAuctionSimulation']
        self.assertTrue(result['ok']);self.assertEqual(result['session']['status'],'OPEN');self.assertFalse(result['session']['realWinnerSelected'])
        query='query($p:UUID!){demoAuctionSimulationForPreview(id:$p){id source realFundsHeld}}'
        value=self.api(query,dict(p=str(self.preview['id']))).json()['data']['demoAuctionSimulationForPreview']
        self.assertEqual(value['id'],id);self.assertFalse(value['realFundsHeld'])

    def test_retained_session_quota_is_owner_bound(self):
        settings.POLICY['auction_simulation']['max_sessions_per_owner']=1
        row=self.session();self.stage(row,'CANCELLED')
        self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.session,product_id=self.third.pk)
        self.assertEqual(Session.objects.count(),1)
        self.assertEqual(Session.objects.get().status,'CANCELLED')
