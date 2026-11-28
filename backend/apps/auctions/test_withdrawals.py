# SPDX-License-Identifier: AGPL-3.0-only
"""Authorization, immutable attempts, replay and atomic leader changes."""
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase
from apps.core.errors import ErrorCode
from . import withdrawals as w, simulation as s, test_simulation as fixture
from .models import DemoAuctionSession as Session, DemoAuctionBid as Bid, DemoAuctionParticipant as Member, DemoBidWithdrawalRequest as Request, DemoBidWithdrawalEvent as Event


class WithdrawalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.AuctionSimulationTests.setUpTestData.__func__(cls)
        cls.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename__in=['view_demo_bid_withdrawals','review_demo_bid_withdrawals']))
    setUp=fixture.AuctionSimulationTests.setUp
    info=fixture.AuctionSimulationTests.info
    config=fixture.AuctionSimulationTests.config
    create=fixture.AuctionSimulationTests.create
    change=fixture.AuctionSimulationTests.change
    approved=fixture.AuctionSimulationTests.approved
    publish=fixture.AuctionSimulationTests.publish
    error=fixture.AuctionSimulationTests.error
    session=fixture.AuctionSimulationTests.session
    clock=fixture.AuctionSimulationTests.clock
    stage=fixture.AuctionSimulationTests.stage
    register=fixture.AuctionSimulationTests.register
    grant=fixture.AuctionSimulationTests.grant
    bid=fixture.AuctionSimulationTests.bid
    ready=fixture.AuctionSimulationTests.ready

    def request(self,row,bid,user=None,**changes):
        values=dict(bid_id=bid['id'],client_reference=uuid.uuid4(),expected_session_revision=Session.objects.get(pk=row['id']).revision,reason='INPUT_MISTAKE',details='Entered an incorrect amount.',demo_accepted=True)
        values.update(changes)
        with self.clock(row):return w.request(self.info(user or self.buyer),**values)

    def review(self,row,case,user=None,**changes):
        values=dict(id=case['id'],client_reference=uuid.uuid4(),expected_revision=1,expected_session_revision=Session.objects.get(pk=row['id']).revision,decision='APPROVED',message='Manually checked the frozen demo withdrawal rules.',policy_checked=True,demo_accepted=True)
        values.update(changes)
        with self.clock(row):return w.decide(self.info(user or self.admin),**values)

    def setup_case(self):
        row,member=self.ready();bid,_=self.bid(row);case,_=self.request(row,bid);return row,member,bid,case

    def test_request_is_private_and_does_not_change_bid_or_guarantee(self):
        row,member,bid,case=self.setup_case()
        self.assertFalse(case['demo_bid_withdrawn']);self.assertEqual(case['status'],'PENDING')
        self.assertEqual(Session.objects.get().active_bid_count,1);self.assertIsNone(Bid.objects.get().withdrawn_at)
        self.assertEqual(Member.objects.get().guarantee_status,'CONFIRMED')
        self.assertEqual(w.listing(self.info(self.other),row['id']),[])
        own=w.listing(self.info(self.buyer),row['id'])[0]
        self.assertNotIn('requester_user_id',own);self.assertIsNone(own['events'][0]['actor_id'])
        self.assertEqual(w.listing(self.info(self.admin),row['id'],True)[0]['requester_user_id'],self.buyer.pk)

    def test_foreign_bid_and_case_are_not_found(self):
        row,member,bid,case=self.setup_case()
        self.error(ErrorCode.NOT_FOUND,self.request,row,bid,user=self.other)
        self.error(ErrorCode.NOT_FOUND,w.cancel,self.info(self.other),case['id'],uuid.uuid4(),1,True)

    def test_request_nonce_retry_and_payload_conflict(self):
        row,_=self.ready();bid,_=self.bid(row);nonce=uuid.uuid4();rev=Session.objects.get().revision
        first,_=self.request(row,bid,client_reference=nonce,expected_session_revision=rev)
        same,changed=self.request(row,bid,client_reference=nonce,expected_session_revision=rev)
        self.assertFalse(changed);self.assertEqual(first['id'],same['id'])
        self.error(ErrorCode.CONFLICT,self.request,row,bid,client_reference=nonce,details='Different')
        self.assertEqual(Request.objects.count(),1)

    def test_duplicate_pending_and_stale_request_rejected(self):
        row,member,bid,case=self.setup_case()
        self.error(ErrorCode.AUCTION_WITHDRAWAL_STATE,self.request,row,bid)
        self.error(ErrorCode.CONFLICT,self.request,row,bid,expected_session_revision=1)

    def test_invalid_reason_text_and_evidence(self):
        row,_=self.ready();bid,_=self.bid(row)
        for changes in [dict(reason='UNKNOWN'),dict(details=''),dict(details='x'*2001),dict(evidence_reference='url')]:
            self.error(ErrorCode.VALIDATION_INVALID,self.request,row,bid,**changes)
        evidence=uuid.uuid4();case,_=self.request(row,bid,evidence_reference=evidence)
        self.assertEqual(case['evidence_reference'],evidence)

    def test_demo_ack_and_environment_gate(self):
        row,_=self.ready();bid,_=self.bid(row)
        self.error(ErrorCode.AUCTION_PLAN_ACK_REQUIRED,self.request,row,bid,demo_accepted=False)
        for options in (dict(DEBUG=False),dict(FUZZY_PANCAKE_ENVIRONMENT='production')):
            with self.settings(**options):self.error(ErrorCode.FEATURE_DISABLED,self.request,row,bid)

    def test_request_cancellation_replay_and_quota_retained(self):
        row,member,bid,case=self.setup_case();nonce=uuid.uuid4()
        cancelled,changed=w.cancel(self.info(self.buyer),case['id'],nonce,1,True)
        self.assertTrue(changed);self.assertEqual(cancelled['status'],'WITHDRAWN')
        self.assertFalse(w.cancel(self.info(self.buyer),case['id'],nonce,1,True)[1])
        settings.POLICY['auction_simulation']['max_withdrawals_per_user']=1
        self.error(ErrorCode.AUCTION_WITHDRAWAL_LIMIT,self.request,row,bid)
        self.assertIsNone(Bid.objects.get().withdrawn_at)

    def test_permission_and_explicit_policy_check(self):
        row,member,bid,case=self.setup_case()
        self.error(ErrorCode.AUCTION_WITHDRAWAL_POLICY,self.review,row,case,policy_checked=False)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row,case,user=self.other)
        self.admin.user_permissions.remove(Permission.objects.get(content_type__app_label='auctions',codename='review_demo_bid_withdrawals'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row,case)

    def test_requester_cannot_review_own_case(self):
        row,_=self.ready();member,_=self.register(row,user=self.admin)
        # A different admin would be needed to grant the requester's guarantee.
        self.buyer.role='ADMIN';self.buyer.save()
        self.buyer.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename='review_demo_bid_withdrawals'))
        bid,_=self.bid(row);case,_=self.request(row,bid)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row,case,user=self.buyer)

    def test_competing_bid_requires_fresh_session_revision(self):
        row,member,bid,case=self.setup_case();old=Session.objects.get().revision
        self.grant(member,'20000');self.bid(row,amount='101000')
        self.error(ErrorCode.CONFLICT,self.review,row,case,expected_session_revision=old)
        self.assertIsNone(Bid.objects.get(pk=bid['id']).withdrawn_at)

    def test_withdraw_leader_restores_previous_active_bid(self):
        row,member=self.ready();first,_=self.bid(row)
        other,_=self.register(row,user=self.other);self.grant(other,'20000')
        second,_=self.bid(row,user=self.other,amount='101000');case,_=self.request(row,second,user=self.other)
        result,_=self.review(row,case);state=Session.objects.get()
        self.assertTrue(result['demo_bid_withdrawn']);self.assertEqual(state.leader_alias,member['id'])
        self.assertEqual(state.highest_amount,100000);self.assertEqual(state.active_bid_count,1);self.assertEqual(state.bid_count,2)
        self.assertEqual(Member.objects.get(pk=other['id']).bid_count,1)
        self.assertFalse(result['real_bid_withdrawn']);self.assertFalse(result['real_guarantee_released'])
        self.assertEqual(Bid.objects.count(),2)

    def test_last_bid_removed_new_bid_keeps_sequence_and_attempt_counts(self):
        row,member,bid,case=self.setup_case();self.review(row,case);state=Session.objects.get()
        self.assertIsNone(state.leader_alias);self.assertIsNone(state.highest_amount);self.assertEqual(state.active_bid_count,0)
        again,_=self.bid(row);self.assertEqual(again['sequence'],2)
        self.assertEqual(Session.objects.get().active_bid_count,1);self.assertEqual(Member.objects.get().bid_count,2)

    def test_withdrawal_does_not_replenish_bid_limit(self):
        row,member,bid,case=self.setup_case();self.review(row,case)
        session=Session.objects.get();session.limits['effective_bid_limit']=1;session.save()
        self.error(ErrorCode.AUCTION_SIMULATION_LIMIT,self.bid,row)

    def test_approved_review_retry_is_idempotent(self):
        row,member,bid,case=self.setup_case();nonce=uuid.uuid4();rev=Session.objects.get().revision
        self.review(row,case,client_reference=nonce,expected_session_revision=rev)
        self.assertFalse(self.review(row,case,client_reference=nonce,expected_session_revision=rev)[1])
        self.error(ErrorCode.CONFLICT,self.review,row,case,client_reference=nonce,expected_session_revision=rev,message='Changed')
        self.assertEqual(Event.objects.count(),2)

    def test_after_close_cannot_approve_but_can_reject(self):
        row,member,bid,case=self.setup_case();self.stage(row,'CLOSED')
        self.error(ErrorCode.AUCTION_WITHDRAWAL_STATE,self.review,row,case)
        result,_=self.review(row,case,decision='REJECTED',policy_checked=False)
        self.assertEqual(result['status'],'REJECTED');self.assertIsNone(Bid.objects.get().withdrawn_at)

    def test_audit_failure_rolls_back_bid_case_and_leader(self):
        row,member,bid,case=self.setup_case();revision=Session.objects.get().revision
        with patch('apps.auctions.withdrawals.event',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.review(row,case)
        self.assertIsNone(Bid.objects.get().withdrawn_at);self.assertEqual(Request.objects.get().status,'PENDING')
        self.assertEqual(Session.objects.get().revision,revision);self.assertEqual(Session.objects.get().active_bid_count,1)

    def test_graphql_contract_and_private_queries(self):
        from apps.core.schema import schema
        row,_=self.ready();bid,_=self.bid(row)
        mutation='mutation($bid:ID!,$nonce:UUID!,$revision:Int!){requestMySimulatedBidWithdrawal(bidId:$bid,clientReference:$nonce,expectedSessionRevision:$revision,reason:"OTHER",details:"Manual inquiry",demoAccepted:true){ok changed request{id status demoBidWithdrawn events{actorId}} errors{code}}}'
        with self.clock(row):
            result=schema.execute(mutation,variable_values=dict(bid=str(bid['id']),nonce=str(uuid.uuid4()),revision=Session.objects.get().revision),context_value=self.info(self.buyer).context)
        self.assertIsNone(result.errors);self.assertTrue(result.data['requestMySimulatedBidWithdrawal']['ok'])
        query='query($id:UUID!){mySimulatedBidWithdrawalRequests(sessionId:$id){id} demoAuctionSimulation(id:$id){activeBidCount bidCount}}'
        result=schema.execute(query,variable_values={'id':str(row['id'])},context_value=self.info(self.buyer).context)
        self.assertIsNone(result.errors);self.assertEqual(result.data['demoAuctionSimulation']['activeBidCount'],1)

    def test_nonleader_removal_preserves_highest_and_all_amounts(self):
        row,member,bid,case=self.setup_case();self.grant(member,'20000');second,_=self.bid(row,amount='101000')
        self.review(row,case);state=Session.objects.get()
        self.assertEqual(state.highest_amount,101000);self.assertEqual(state.leader_alias,member['id'])
        self.assertEqual(list(Bid.objects.order_by('sequence').values_list('amount',flat=True)),[100000,101000])

    def test_withdrawn_bid_retry_does_not_resurrect_bid(self):
        row,_=self.ready();nonce=uuid.uuid4();bid,_=self.bid(row,client_reference=nonce)
        case,_=self.request(row,bid);self.review(row,case)
        retried,changed=s.bid(self.info(self.buyer),row['id'],nonce,1,'100000',True)
        self.assertFalse(changed);self.assertTrue(retried['withdrawn']);self.assertEqual(Session.objects.get().active_bid_count,0)

    def test_source_owner_cannot_review(self):
        row,member,bid,case=self.setup_case();self.seller.role='ADMIN';self.seller.save()
        self.seller.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename='review_demo_bid_withdrawals'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row,case,user=self.seller)

    def test_closed_case_and_stale_case_revision_rejected(self):
        row,member,bid,case=self.setup_case();self.review(row,case,decision='REJECTED')
        self.error(ErrorCode.CONFLICT,self.review,row,case)
        self.error(ErrorCode.AUCTION_WITHDRAWAL_STATE,self.review,row,case,expected_revision=2)

    def test_expired_session_cannot_read_or_review_case(self):
        from django.utils import timezone
        row,member,bid,case=self.setup_case()
        with patch('apps.auctions.simulation.timezone.now',return_value=row['expires_at']):
            self.error(ErrorCode.AUCTION_SIMULATION_EXPIRED,w.listing,self.info(self.buyer),row['id'])

    def test_total_request_cap_includes_terminal_requests(self):
        row,member,bid,case=self.setup_case();self.review(row,case,decision='REJECTED')
        settings.POLICY['auction_simulation']['max_withdrawal_requests']=1
        self.error(ErrorCode.AUCTION_WITHDRAWAL_LIMIT,self.request,row,bid)

    def test_session_deletion_cascades_private_requests_and_events(self):
        self.setup_case();Session.objects.all().delete()
        self.assertEqual(Request.objects.count(),0);self.assertEqual(Event.objects.count(),0)
