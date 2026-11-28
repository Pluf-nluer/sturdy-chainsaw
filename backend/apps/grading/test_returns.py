# SPDX-License-Identifier: AGPL-3.0-only
"""Whole-submission demo returns, private address snapshots and terminal redaction."""
import copy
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
from apps.accounts.models import Address, User
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from . import returns as flow, results, test_results as fixture
from .models import Submission, GradingResult, GradingResultDecision, GradingReturnRequest as Request, GradingReturnEvent as Event


class GradingReturnTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.GradingResultTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading', codename='manage_grading_returns'))

    req = fixture.GradingResultTests.req
    raw = fixture.GradingResultTests.raw
    confirm_intake = fixture.GradingResultTests.confirm_intake
    proof = fixture.GradingResultTests.proof
    dispatch_values = fixture.GradingResultTests.dispatch_values
    dispatch = fixture.GradingResultTests.dispatch
    error = fixture.GradingResultTests.error
    input = fixture.GradingResultTests.input
    record = fixture.GradingResultTests.record
    decide = fixture.GradingResultTests.decide

    def setUp(self):
        fixture.GradingResultTests.setUp(self)
        policy = copy.deepcopy(settings.POLICY)
        policy['grading_returns']['enabled'] = True
        self.enterContext(self.settings(POLICY=policy))
        self.address = Address.objects.create(user=self.owner, recipient='Example Recipient', phone_number='+84901234567',
            street_line1='12 Example Street', city='Example City', country='VN', delivery_note='Private address instructions')
        self.other_address = Address.objects.create(user=self.other, recipient='Other Recipient', phone_number='+84907654321',
            street_line1='99 Other Street', city='Other City', country='VN')

    def ready(self, action='RETURN_DOMESTIC'):
        result, _ = self.record()
        self.decide(result, requested_action=action)
        return result

    def create(self, **changes):
        values = dict(submission_id=self.id, address_id=self.address.pk, client_reference=uuid.uuid4(),
            expected_submission_revision=Submission.objects.get(pk=self.id).revision, demo_accepted=True, confirm_address=True)
        values.update(changes)
        return flow.create(self.req(self.owner), **values)

    def progress(self, row, status, **changes):
        values = dict(id=row['id'], client_reference=uuid.uuid4(), expected_revision=row['revision'], status=status,
            demo_accepted=True, observed_at=timezone.now(), location='Demo sorting location', message='Simulated parcel update.', staff=True)
        if row['status'] == 'PACKED' and status == 'IN_TRANSIT':
            values.update(carrier='Demo Carrier', tracking_number='DEMO-GRADING-RETURN-1')
        values.update(changes)
        return flow.update(self.req(), **values)

    def owner_action(self, row, status, **changes):
        values = dict(id=row['id'], client_reference=uuid.uuid4(), expected_revision=row['revision'], status=status, demo_accepted=True)
        values.update(changes)
        return flow.update(self.req(self.owner), **values)

    def shipped(self):
        self.ready()
        row, _ = self.create()
        row, _ = self.progress(row, 'PACKED')
        return self.progress(row, 'IN_TRANSIT')[0]

    def test_whole_demo_journey_keeps_grading_and_money_unchanged(self):
        self.ready()
        before = Submission.objects.filter(pk=self.id).values().get()
        row, changed = self.create()
        self.assertTrue(changed)
        self.assertEqual(row['card_references'], ['actual-1'])
        for stage in ('PACKED', 'IN_TRANSIT', 'DELAYED', 'IN_TRANSIT', 'DELIVERED'):
            row, _ = self.progress(row, stage)
        self.assertEqual(row['status'], 'DELIVERED')
        self.assertFalse(row['owner_confirmed_demo'])
        row, _ = self.owner_action(row, 'OWNER_CONFIRMED')
        self.assertTrue(row['owner_confirmed_demo'])
        self.assertTrue(row['is_demo'])
        self.assertEqual(row['source'], 'GRADING_RETURN_DEMO')
        self.assertFalse(row['real_shipment_created'])
        self.assertFalse(row['physical_receipt_confirmed'])
        self.assertEqual(before, Submission.objects.filter(pk=self.id).values().get())
        self.assertFalse(results.history(self.req(self.owner), self.id)[0]['owner_decision']['action_executed'])
        self.assertIsNotNone(row['private_expires_at'])
        self.assertEqual(len(row['events']), 7)

    def test_owner_privacy_and_admin_list_redaction(self):
        self.ready();row, _ = self.create()
        owner = flow.detail(self.req(self.owner), row['id'])
        self.assertIsNone(owner['events'][0]['actor_id'])
        self.assertNotIn('owner_id', owner)
        self.assertEqual(owner['address']['recipient'], 'Example Recipient')
        self.error(ErrorCode.NOT_FOUND, flow.detail, self.req(self.other), row['id'])
        self.assertEqual(flow.listing(self.req(self.other))['items'], [])
        admin = flow.detail(self.req(), row['id'], staff=True)
        self.assertEqual(admin['owner_id'], self.owner.pk)
        self.assertEqual(admin['events'][0]['actor_id'], self.owner.pk)
        for staff in (False, True):
            page = flow.listing(self.req() if staff else self.req(self.owner), staff=staff)
            for key in ('address', 'events', 'card_references', 'carrier', 'tracking_number'):
                self.assertNotIn(key, page['items'][0])

    def test_own_address_only_and_missing_contact_rejected(self):
        self.ready()
        self.error(ErrorCode.NOT_FOUND, self.create, address_id=self.other_address.pk)
        Address.objects.filter(pk=self.address.pk).update(phone_number='')
        self.error(ErrorCode.VALIDATION_INVALID, self.create)
        self.assertEqual(Request.objects.count(), 0)

    def test_address_snapshot_survives_address_edit_delete_and_retry(self):
        self.ready();nonce = uuid.uuid4();row, _ = self.create(client_reference=nonce)
        original_id = self.address.pk
        Address.objects.filter(pk=original_id).update(recipient='Changed Recipient', street_line1='Changed Street')
        self.address.delete()
        same, changed = self.create(client_reference=nonce, address_id=original_id)
        self.assertFalse(changed)
        self.assertEqual(row['address'], same['address'])
        self.assertEqual(same['address']['recipient'], 'Example Recipient')
        self.assertEqual(Event.objects.count(), 1)

    def test_bad_legacy_address_rows_are_bounded_and_validated(self):
        self.ready()
        for changes in (dict(recipient=''), dict(country='vn'), dict(phone_number='invalid')):
            old = Address.objects.get(pk=self.address.pk)
            Address.objects.filter(pk=self.address.pk).update(**changes)
            self.error(ErrorCode.VALIDATION_INVALID, self.create)
            old.save()
        # PostgreSQL cannot store an overlong varchar or NUL text. Exercise the
        # same production snapshot validator on a legacy in-memory record.
        for changes in (dict(city='X'*121), dict(delivery_note='\x00')):
            address=Address.objects.get(pk=self.address.pk)
            for key,value in changes.items():setattr(address,key,value)
            self.error(ErrorCode.VALIDATION_INVALID,flow.address_snapshot,address)
        self.assertEqual(Request.objects.count(), 0)

    def test_independent_permission_and_role_gate(self):
        self.ready();row, _ = self.create()
        self.error(ErrorCode.AUTH_FORBIDDEN, flow.detail, self.req(self.warehouse), row['id'], staff=True)
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading', codename='manage_grading_returns'))
        self.error(ErrorCode.AUTH_FORBIDDEN, self.progress, row, 'PACKED')
        self.operator.user_permissions.add(Permission.objects.get(content_type__app_label='grading', codename='manage_grading_returns'))
        self.operator.role = 'CUSTOMER';self.operator.save()
        self.error(ErrorCode.AUTH_FORBIDDEN, flow.listing, self.req(), staff=True)

    def test_owner_cannot_fake_transit_or_staff_self_process(self):
        self.ready();row, _ = self.create()
        self.error(ErrorCode.AUTH_FORBIDDEN, self.owner_action, row, 'PACKED')
        self.owner.role = 'ADMIN';self.owner.is_superuser = True;self.owner.save()
        self.error(ErrorCode.AUTH_FORBIDDEN, flow.update, self.req(self.owner), row['id'], uuid.uuid4(), 1, 'PACKED', True,
            observed_at=timezone.now(), message='Self processing.', staff=True)

    def test_auth_enabled_and_acknowledgment_gates(self):
        self.ready()
        self.error(ErrorCode.GRADING_RETURN_ACK_REQUIRED, self.create, demo_accepted=False)
        self.error(ErrorCode.GRADING_RETURN_ACK_REQUIRED, self.create, confirm_address=False)
        self.error(ErrorCode.AUTH_REQUIRED, flow.listing, self.req(AnonymousUser()))
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, self.create)
        policy = copy.deepcopy(settings.POLICY);policy['grading_returns']['enabled'] = False
        with self.settings(POLICY=policy):
            self.error(ErrorCode.FEATURE_DISABLED, flow.listing, self.req(self.other))

    def test_no_result_or_unconfirmed_intent_ineligible(self):
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)
        self.record()
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)
        self.assertEqual(Request.objects.count(), 0)

    def test_hold_or_listing_decisions_do_not_authorize_returns(self):
        self.ready('HOLD')
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)
        GradingResultDecision.objects.update(requested_action='LIST_FOR_SALE')
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)

    def test_missing_disputed_or_inactive_manifest_guards(self):
        result = self.ready()
        report = GradingResult.objects.get(pk=result['id'])
        report.unresolved_issues = [{'code':'MISSING'}];report.save()
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)
        report.unresolved_issues = [];report.save()
        report.member.active = False;report.member.save()
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)
        report.member.active = True;report.member.save()
        Submission.objects.filter(pk=self.id).update(status='RESULT_DISPUTED')
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE, self.create)

    def test_create_nonce_conflict_and_duplicate_live_guard(self):
        self.ready();nonce = uuid.uuid4();row, _ = self.create(client_reference=nonce)
        self.assertFalse(self.create(client_reference=nonce)[1])
        self.error(ErrorCode.CONFLICT, self.create, client_reference=nonce, address_id=self.other_address.pk)
        self.error(ErrorCode.GRADING_RETURN_STATE, self.create)
        self.assertEqual(Request.objects.count(), 1)

    def test_stale_submission_and_request_revision(self):
        self.ready()
        self.error(ErrorCode.CONFLICT, self.create, expected_submission_revision=1)
        row, _ = self.create()
        self.progress(row, 'PACKED')
        self.error(ErrorCode.CONFLICT, self.progress, row, 'PACKED')
        self.assertEqual(Event.objects.count(), 2)

    def test_timeline_retry_and_conflicting_replay(self):
        self.ready();row, _ = self.create();nonce = uuid.uuid4();observed = timezone.now()
        first, _ = self.progress(row, 'PACKED', client_reference=nonce, observed_at=observed)
        same, changed = self.progress(row, 'PACKED', client_reference=nonce, observed_at=observed)
        self.assertFalse(changed);self.assertEqual(first['revision'], same['revision'])
        self.error(ErrorCode.CONFLICT, self.progress, row, 'PACKED', client_reference=nonce, observed_at=observed, message='Changed')
        self.assertEqual(Event.objects.count(), 2)

    def test_owner_can_cancel_only_before_dispatch_and_retry_is_terminal(self):
        self.ready();row, _ = self.create();nonce = uuid.uuid4()
        cancelled, _ = self.owner_action(row, 'CANCELLED', client_reference=nonce)
        self.assertFalse(self.owner_action(row, 'CANCELLED', client_reference=nonce)[1])
        self.error(ErrorCode.GRADING_RETURN_STATE, self.progress, cancelled, 'PACKED')
        new, _ = self.create()
        packed, _ = self.progress(new, 'PACKED')
        shipped, _ = self.progress(packed, 'IN_TRANSIT')
        self.error(ErrorCode.GRADING_RETURN_STATE, self.owner_action, shipped, 'CANCELLED')
        self.error(ErrorCode.GRADING_RETURN_STATE, self.progress, shipped, 'CANCELLED')

    def test_owner_confirmation_requires_delivered_and_not_admin(self):
        row = self.shipped()
        self.error(ErrorCode.GRADING_RETURN_STATE, self.owner_action, row, 'OWNER_CONFIRMED')
        row, _ = self.progress(row, 'DELIVERED')
        self.error(ErrorCode.VALIDATION_INVALID, self.progress, row, 'OWNER_CONFIRMED')
        nonce = uuid.uuid4();out, _ = self.owner_action(row, 'OWNER_CONFIRMED', client_reference=nonce)
        self.assertFalse(self.owner_action(row, 'OWNER_CONFIRMED', client_reference=nonce)[1])
        self.error(ErrorCode.GRADING_RETURN_STATE, self.owner_action, out, 'OWNER_CONFIRMED')
        self.error(ErrorCode.GRADING_RETURN_STATE, self.create)

    def test_no_skipped_stages_or_false_delivery(self):
        self.ready();row, _ = self.create()
        for stage in ('IN_TRANSIT', 'DELIVERED', 'DELAYED'):
            self.error(ErrorCode.GRADING_RETURN_STATE, self.progress, row, stage)
        self.assertEqual(Event.objects.count(), 1)

    def test_aware_monotonic_nonfuture_event_times(self):
        self.ready();row, _ = self.create()
        for observed in (timezone.now().replace(tzinfo=None), timezone.now()+timedelta(days=1), row['created_at']-timedelta(seconds=1)):
            self.error(ErrorCode.VALIDATION_INVALID, self.progress, row, 'PACKED', observed_at=observed)
        self.assertEqual(Request.objects.get().revision, 1)

    def test_dispatch_requires_tracking_and_tracking_is_immutable(self):
        self.ready();row, _ = self.create();row, _ = self.progress(row, 'PACKED')
        self.error(ErrorCode.VALIDATION_INVALID, self.progress, row, 'IN_TRANSIT', tracking_number='')
        self.error(ErrorCode.VALIDATION_INVALID, self.progress, row, 'IN_TRANSIT', carrier='')
        row, _ = self.progress(row, 'IN_TRANSIT')
        self.error(ErrorCode.VALIDATION_INVALID, self.progress, row, 'DELIVERED', tracking_number='OTHER')
        row, _ = self.progress(row, 'DELIVERED')
        self.assertEqual(row['tracking_number'], 'DEMO-GRADING-RETURN-1')

    def test_quota_caps_allow_terminal_actions(self):
        self.ready();settings.POLICY['grading_returns']['max_requests_per_submission'] = 1
        row, _ = self.create();self.owner_action(row, 'CANCELLED')
        self.error(ErrorCode.GRADING_RETURN_LIMIT, self.create)
        settings.POLICY['grading_returns']['max_requests_per_submission'] = 2
        row, _ = self.create();row, _ = self.progress(row, 'PACKED');row, _ = self.progress(row, 'IN_TRANSIT')
        settings.POLICY['grading_returns']['max_events'] = 3
        self.error(ErrorCode.GRADING_RETURN_LIMIT, self.progress, row, 'DELAYED')
        # Completion remains possible at the timeline cap without increasing the policy.
        row, _ = self.progress(row, 'DELIVERED')
        self.assertTrue(self.owner_action(row, 'OWNER_CONFIRMED')[1])

    def test_atomic_create_and_event_failure_rollbacks(self):
        self.ready()
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertEqual(Request.objects.count(), 0)
        row, _ = self.create()
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):self.progress(row, 'PACKED')
        self.assertEqual(Request.objects.get().status, 'REQUESTED')
        self.assertEqual(Event.objects.count(), 1)

    def test_other_owner_cannot_cancel_or_confirm(self):
        self.ready();row, _ = self.create()
        for action in ('CANCELLED', 'OWNER_CONFIRMED'):
            self.error(ErrorCode.NOT_FOUND, flow.update, self.req(self.other), row['id'], uuid.uuid4(), 1, action, True)

    def test_terminal_retention_logical_expiry_and_redaction(self):
        self.ready();row, _ = self.create();row, _ = self.owner_action(row, 'CANCELLED')
        Request.objects.update(private_expires_at=timezone.now()-timedelta(seconds=1))
        self.error(ErrorCode.GRADING_RETURN_EXPIRED, flow.detail, self.req(self.owner), row['id'])
        self.error(ErrorCode.GRADING_RETURN_EXPIRED, flow.detail, self.req(), row['id'], staff=True)
        self.assertEqual(flow.listing(self.req(self.owner))['items'], [])
        self.assertTrue(Request.objects.get().address_snapshot)
        self.assertEqual(flow.prune(), 1)
        value = Request.objects.get()
        self.assertEqual(value.address_snapshot, {})
        self.assertEqual(value.digest, '')
        self.assertIsNotNone(value.redacted_at)
        self.assertEqual(value.card_references, ['actual-1'])
        self.assertEqual(Event.objects.count(), 2)
        self.assertFalse(Event.objects.exclude(message='', location='', digest='').exists())
        self.assertEqual(flow.prune(), 0)
        self.assertTrue(Submission.objects.filter(pk=self.id).exists())

    def test_cleanup_batch_limit_and_active_records_untouched(self):
        self.ready()
        for _ in range(2):
            row, _ = self.create();self.owner_action(row, 'CANCELLED')
        Request.objects.update(private_expires_at=timezone.now()-timedelta(seconds=1))
        active, _ = self.create()
        settings.POLICY['grading_returns']['cleanup_batch_size'] = 1
        self.assertEqual(flow.prune(), 1)
        self.assertEqual(flow.prune(), 1)
        self.assertEqual(flow.prune(), 0)
        self.assertEqual(flow.detail(self.req(self.owner), active['id'])['address']['recipient'], 'Example Recipient')

    def test_expired_retries_do_not_restore_address(self):
        self.ready();nonce = uuid.uuid4();row, _ = self.create(client_reference=nonce)
        self.owner_action(row, 'CANCELLED')
        Request.objects.update(private_expires_at=timezone.now()-timedelta(seconds=1))
        flow.prune()
        self.error(ErrorCode.GRADING_RETURN_EXPIRED, self.create, client_reference=nonce)
        self.assertEqual(Request.objects.get().address_snapshot, {})

    def test_retention_deadline_snapshot_and_disabled_cleanup_command(self):
        self.ready();row, _ = self.create();row, _ = self.owner_action(row, 'CANCELLED')
        deadline = row['private_expires_at']
        settings.POLICY['grading_returns']['closed_retention_days'] = 1
        self.assertEqual(flow.detail(self.req(self.owner), row['id'])['private_expires_at'], deadline)
        Request.objects.update(private_expires_at=timezone.now()-timedelta(seconds=1))
        settings.POLICY['grading_returns']['enabled'] = False
        import io
        output=io.StringIO();call_command('prune_grading_return_private_data',stdout=output)
        self.assertIn('redacted: 1', output.getvalue())

    def test_admin_list_keyset_status_and_owner_scope(self):
        self.ready();row, _ = self.create();self.owner_action(row, 'CANCELLED');self.create()
        settings.POLICY['grading_returns']['page_size'] = 1
        page = flow.listing(self.req(), staff=True)
        self.assertTrue(page['has_next_page'])
        second=flow.listing(self.req(),staff=True,before_id=page['end_id'])
        self.assertFalse(second['has_next_page'])
        self.assertNotEqual(page['items'][0]['id'],second['items'][0]['id'])
        self.assertEqual(flow.listing(self.req(self.owner),status='CANCELLED')['items'][0]['status'],'CANCELLED')
        self.error(ErrorCode.VALIDATION_INVALID,flow.listing,self.req(self.owner),status='ALL')
        self.error(ErrorCode.VALIDATION_INVALID,flow.detail,self.req(self.owner),'bad')

    def test_database_unique_live_submission(self):
        self.ready();self.create();old=Request.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Request.objects.create(submission=old.submission,decision=old.decision,owner=self.owner,client_reference=uuid.uuid4(),
                digest='x'*64,address_id_snapshot=self.address.pk,address_snapshot=old.address_snapshot,card_references=old.card_references,last_observed_at=timezone.now())

    def test_policy_validation(self):
        for key,value in [('PAGE_SIZE','0'),('MAX_EVENTS','4'),('CLOSED_RETENTION_DAYS','366'),('MAX_REQUESTS_PER_SUBMISSION','51')]:
            with patch.dict(os.environ, {'POLICY_GRADING_RETURNS_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def call(self,query,variables=None,user=None,csrf=False):
        client=Client(enforce_csrf_checks=csrf);client.force_login(user or self.owner)
        return client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json')

    def test_graphql_request_progress_owner_cancel_and_list_redaction(self):
        self.ready()
        out=self.call('mutation($s:ID!,$a:ID!,$r:UUID!,$v:Int!){requestMyDemoGradingReturn(submissionId:$s,addressId:$a,clientReference:$r,expectedSubmissionRevision:$v,demoAccepted:true,confirmAddress:true){ok request{id status address{recipient} source realShipmentCreated} errors{code}}}',dict(s=str(self.id),a=str(self.address.pk),r=str(uuid.uuid4()),v=Submission.objects.get(pk=self.id).revision)).json()
        value=out['data']['requestMyDemoGradingReturn'];self.assertTrue(value['ok']);id=value['request']['id']
        out=self.call('mutation($id:ID!,$r:UUID!,$t:DateTime!){adminProgressDemoGradingReturn(id:$id,clientReference:$r,expectedRevision:1,status:"PACKED",observedAt:$t,demoAccepted:true,message:"Demo packed."){ok request{revision} errors{code}}}',dict(id=id,r=str(uuid.uuid4()),t=timezone.now().isoformat()),self.operator).json()
        self.assertTrue(out['data']['adminProgressDemoGradingReturn']['ok'])
        out=self.call('mutation($id:ID!,$r:UUID!){cancelMyDemoGradingReturn(id:$id,clientReference:$r,expectedRevision:2,demoAccepted:true){ok request{status} errors{code}}}',dict(id=id,r=str(uuid.uuid4()))).json()
        self.assertEqual(out['data']['cancelMyDemoGradingReturn']['request']['status'],'CANCELLED')
        out=self.call('{myDemoGradingReturns{items{address{recipient} events{message} carrier cardReferences}}}').json()
        self.assertEqual(out['data']['myDemoGradingReturns']['items'],[dict(address=None,events=None,carrier=None,cardReferences=None)])
        out=self.call('query($id:ID!){myDemoGradingReturn(id:$id){address{recipient}}}',dict(id=id),self.other).json()
        self.assertEqual(out['errors'][0]['extensions']['code'],'NOT_FOUND')

    def test_graphql_confirm_and_csrf(self):
        row=self.shipped();row,_=self.progress(row,'DELIVERED')
        query='mutation($id:ID!,$r:UUID!,$v:Int!){confirmMyDemoGradingReturn(id:$id,clientReference:$r,expectedRevision:$v,demoAccepted:true){ok request{status ownerConfirmedDemo physicalReceiptConfirmed} errors{code}}}'
        values=dict(id=str(row['id']),r=str(uuid.uuid4()),v=row['revision'])
        self.assertEqual(self.call(query,values,csrf=True).status_code,403)
        out=self.call(query,values).json()['data']['confirmMyDemoGradingReturn']
        self.assertTrue(out['ok']);self.assertFalse(out['request']['physicalReceiptConfirmed'])
        config=self.call('{publicConfig{gradingReturns{enabled isDemo maxEvents}}}').json()['data']['publicConfig']['gradingReturns']
        self.assertEqual(config,dict(enabled=True,isDemo=True,maxEvents=30))

    def test_delivered_cleanup_removes_tracking_and_timeline_text(self):
        row=self.shipped();row,_=self.progress(row,'DELIVERED');row,_=self.owner_action(row,'OWNER_CONFIRMED')
        self.assertTrue(Request.objects.get().tracking_number)
        self.assertTrue(Event.objects.exclude(message='').exists())
        Request.objects.update(private_expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(flow.prune(),1)
        value=Request.objects.get()
        self.assertIsNone(value.address_id_snapshot)
        self.assertEqual((value.carrier,value.tracking_number),('',''))
        self.assertFalse(Event.objects.exclude(message='',location='',digest='').exists())
        self.assertEqual(value.status,'OWNER_CONFIRMED')

    def test_progress_rechecks_result_binding_but_cancellation_remains_possible(self):
        self.ready();row,_=self.create()
        Submission.objects.filter(pk=self.id).update(status='RESULT_DISPUTED')
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE,self.progress,row,'PACKED')
        self.assertTrue(self.owner_action(row,'CANCELLED')[1])
        self.assertEqual(Request.objects.get().status,'CANCELLED')

    def test_reads_do_not_write_or_extend_retention(self):
        self.ready();row,_=self.create();row,_=self.owner_action(row,'CANCELLED')
        before=Request.objects.values().get();events=list(Event.objects.values())
        flow.detail(self.req(self.owner),row['id']);flow.listing(self.req(),staff=True)
        self.assertEqual(before,Request.objects.values().get())
        self.assertEqual(events,list(Event.objects.values()))
