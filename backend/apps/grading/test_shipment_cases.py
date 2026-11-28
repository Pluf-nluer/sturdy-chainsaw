# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit owner-consented inquiries for outbound, international-return and domestic-return shipment legs."""
import copy
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import RateBucket
from apps.core.errors import ErrorCode
from . import cases as c, return_batches, test_return_batches as international, test_manual_returns as domestic
from .models import GradingCase, GradingCaseEvent, GradingReturnBatch, GradingReturnRequest


class InternationalShipmentCaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        international.ReturnBatchTests.setUpTestData.__func__(cls)
        cls.warehouse.user_permissions.add(Permission.objects.get(content_type__app_label='grading',codename='review_grading_cases'))
    req = international.ReturnBatchTests.req
    raw = international.ReturnBatchTests.raw
    confirm_intake = international.ReturnBatchTests.confirm_intake
    proof = international.ReturnBatchTests.proof
    dispatch_values = international.ReturnBatchTests.dispatch_values
    dispatch = international.ReturnBatchTests.dispatch
    error = international.ReturnBatchTests.error
    input = international.ReturnBatchTests.input
    create = international.ReturnBatchTests.create
    update = international.ReturnBatchTests.update
    api = international.ReturnBatchTests.api

    def setUp(self):
        international.ReturnBatchTests.setUp(self)
        settings.POLICY['grading_cases']['enabled'] = True
        self.parcel,_ = self.create()

    def open(self, user=None, **changes):
        values = dict(submission_id=self.first['id'],shipment_leg='RETURN_TO_PLATFORM',shipment_id=self.parcel['id'],
            client_reference=uuid.uuid4(),kind='DELAYED',details='Please investigate the selected return parcel.',share_shipment_details=True)
        values.update(changes)
        return c.open_shipment_case(self.req(user or self.owner),**values)

    def test_minimum_return_context_is_owned_and_contains_no_shared_manifest_or_staff_data(self):
        row,changed = self.open(); self.assertTrue(changed); self.assertEqual(row['shipment_leg'],'RETURN_TO_PLATFORM')
        context = row['context']; self.assertTrue(context['sharing_consent'])
        self.assertEqual(context['shipment']['id'],self.parcel['id']); self.assertEqual(context['shipment']['revision'],1)
        self.assertEqual(context['shipment']['source'],'OPERATOR_MANUAL'); self.assertFalse(context['shipment']['is_demo'])
        for forbidden in ('owner_id','members','card_references','evidence_reference','internal_note','Private dispatch record.',self.other.email):
            self.assertNotIn(forbidden,str(context))

    def test_explicit_consent_is_required_on_new_case_and_retry(self):
        before = list(RateBucket.objects.order_by('key').values())
        for consent in (False,None,1,'true'):
            self.error(ErrorCode.GRADING_CASE_CONTEXT_CONSENT_REQUIRED,self.open,share_shipment_details=consent)
        self.assertFalse(GradingCase.objects.exists()); self.assertEqual(list(RateBucket.objects.order_by('key').values()),before)
        nonce = uuid.uuid4(); self.open(client_reference=nonce)
        self.error(ErrorCode.GRADING_CASE_CONTEXT_CONSENT_REQUIRED,self.open,client_reference=nonce,share_shipment_details=False)

    def test_foreign_submission_or_unrelated_source_cannot_anchor_case(self):
        self.error(ErrorCode.NOT_FOUND,self.open,user=self.other)
        self.error(ErrorCode.NOT_FOUND,self.open,shipment_id=999999)
        self.error(ErrorCode.NOT_FOUND,self.open,shipment_leg='RETURN_TO_OWNER',shipment_id=self.parcel['id'])
        self.assertFalse(GradingCase.objects.exists())

    def test_other_member_can_open_case_only_for_own_submission_and_one_shared_parcel(self):
        row,_ = self.open(user=self.other,submission_id=self.second['id'])
        self.assertEqual(row['submission_id'],self.second['id']); self.assertEqual(row['context']['shipment']['id'],self.parcel['id'])
        self.error(ErrorCode.NOT_FOUND,c.detail,self.req(self.owner),row['id'])

    def test_legacy_general_and_leg_cases_share_active_case_guard_and_budget(self):
        row,_ = c.open_case(self.req(self.owner),self.first['id'],uuid.uuid4(),'DELAYED','General grading concern.')
        self.assertEqual(row['shipment_leg'],'GENERAL'); self.assertNotIn('shipment_leg',row['context'])
        self.error(ErrorCode.GRADING_CASE_ACTIVE,self.open)
        c.withdraw(self.req(self.owner),row['id'],1)
        self.open()
        self.assertEqual(GradingCase.objects.count(),2)

    def test_outbound_selector_is_bound_to_same_submission(self):
        row,_ = self.open(shipment_leg='OUTBOUND_TO_GRADER',shipment_id=self.batch['id'])
        self.assertEqual(row['context']['shipment']['source'],'OPERATOR'); self.assertEqual(row['shipment_leg'],'OUTBOUND_TO_GRADER')
        self.assertEqual(row['context']['shipment']['outbound_batch_id'],self.batch['id'])

    def test_nonce_conflicts_across_legs_and_legacy_route(self):
        nonce = uuid.uuid4(); row,_ = self.open(client_reference=nonce)
        self.error(ErrorCode.CONFLICT,self.open,client_reference=nonce,shipment_leg='OUTBOUND_TO_GRADER',shipment_id=self.batch['id'])
        self.error(ErrorCode.CONFLICT,c.open_case,self.req(self.owner),self.first['id'],nonce,'DELAYED','Please investigate the selected return parcel.')
        self.assertEqual(GradingCase.objects.count(),1)

    def test_retry_preserves_context_after_source_changes_and_redaction(self):
        nonce = uuid.uuid4(); row,_ = self.open(client_reference=nonce)
        GradingReturnBatch.objects.filter(pk=self.parcel['id']).update(tracking_number='CHANGED')
        self.assertEqual(c.detail(self.req(self.owner),row['id'])['context']['shipment']['tracking_number'],'ACTUAL-RETURN-001')
        received,_ = self.update(self.parcel,status='RECEIVED')
        with patch('apps.grading.return_batches.timezone.now',return_value=received['private_expires_at']):
            self.assertEqual(return_batches.prune(),1)
        same,changed = self.open(client_reference=nonce)
        self.assertFalse(changed); self.assertEqual(same['context'],row['context'])
        c.withdraw(self.req(self.owner),row['id'],1)
        self.error(ErrorCode.NOT_FOUND,self.open)

    def test_case_review_has_separate_permission_and_never_changes_source(self):
        row,_ = self.open(); before = GradingReturnBatch.objects.values().get(pk=self.parcel['id'])
        self.error(ErrorCode.AUTH_FORBIDDEN,c.review,self.req(self.operator),row['id'],1,'RESOLVED','PROGRESS_CONFIRMED','Progress checked.')
        c.review(self.req(self.warehouse),row['id'],1,'RESOLVED','PROGRESS_CONFIRMED','Progress checked.')
        self.assertEqual(GradingReturnBatch.objects.values().get(pk=self.parcel['id']),before)

    def test_case_context_outlives_source_only_under_case_retention_and_owner_can_withdraw(self):
        row,_ = self.open(); GradingCase.objects.filter(pk=row['id']).update(created_at=timezone.now()-timedelta(days=4000))
        self.assertEqual(c.prune(),0)
        c.withdraw(self.req(self.owner),row['id'],1)
        GradingCase.objects.filter(pk=row['id']).update(closed_at=timezone.now()-timedelta(days=settings.POLICY['grading_cases']['closed_retention_days']+1))
        self.assertEqual(c.prune(),1); self.assertFalse(GradingCaseEvent.objects.exists()); self.assertTrue(GradingReturnBatch.objects.exists())

    def test_failed_case_audit_rolls_back_case_and_budget(self):
        before = list(RateBucket.objects.order_by('key').values())
        with patch.object(GradingCaseEvent.objects,'create',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): self.open()
        self.assertFalse(GradingCase.objects.exists()); self.assertEqual(list(RateBucket.objects.order_by('key').values()),before)

    def test_leg_filters_cover_legacy_cases_without_rewriting_context(self):
        row,_ = c.open_case(self.req(self.owner),self.first['id'],uuid.uuid4(),'DELAYED','General concern.')
        c.withdraw(self.req(self.owner),row['id'],1); self.open()
        self.assertEqual(len(c.listing(self.req(self.owner),shipment_leg='GENERAL')['items']),1)
        self.assertEqual(len(c.listing(self.req(self.owner),shipment_leg='RETURN_TO_PLATFORM')['items']),1)
        self.assertEqual(c.listing(self.req(self.owner),shipment_leg='RETURN_TO_OWNER')['items'],[])
        self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(self.owner),shipment_leg='OTHER')

    def test_graphql_required_consent_summary_field_private_projection_and_csrf(self):
        query = 'mutation($s:ID!,$p:ID!,$n:UUID!){openGradingShipmentCase(submissionId:$s,shipmentLeg:"RETURN_TO_PLATFORM",shipmentId:$p,kind:"DELAYED",details:"Please investigate the selected parcel.",shareShipmentDetails:true,clientReference:$n){ok case{id shipmentLeg context} errors{code}}}'
        variables = dict(s=self.first['id'],p=self.parcel['id'],n=str(uuid.uuid4()))
        result = self.api(self.owner,query,variables); self.assertNotIn('errors',result)
        self.assertTrue(result['data']['openGradingShipmentCase']['ok'])
        result = self.api(self.owner,'{myGradingCases(shipmentLeg:"RETURN_TO_PLATFORM"){items{shipmentLeg}}}')
        self.assertEqual(result['data']['myGradingCases']['items'][0]['shipmentLeg'],'RETURN_TO_PLATFORM')
        self.assertNotIn(self.other.email,str(result))
        self.assertIn('errors',self.api(self.owner,query.replace('shareShipmentDetails:true,',''),variables))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',dict(query=query,variables=variables),content_type='application/json').status_code,403)

    def test_invalid_selectors_and_source_intake_disabled_do_not_bypass_case_gate(self):
        self.error(ErrorCode.VALIDATION_INVALID,self.open,shipment_leg='OTHER')
        self.error(ErrorCode.VALIDATION_INVALID,self.open,shipment_id='https://example.test/parcel')
        settings.POLICY['grading_return_batches']['enabled'] = False
        self.open()
        settings.POLICY['grading_cases']['enabled'] = False
        self.error(ErrorCode.FEATURE_DISABLED,self.open)


class DomesticShipmentCaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):domestic.ManualReturnTests.setUpTestData.__func__(cls)
    req = domestic.ManualReturnTests.req
    raw = domestic.ManualReturnTests.raw
    confirm_intake = domestic.ManualReturnTests.confirm_intake
    proof = domestic.ManualReturnTests.proof
    dispatch_values = domestic.ManualReturnTests.dispatch_values
    dispatch = domestic.ManualReturnTests.dispatch
    error = domestic.ManualReturnTests.error
    input = domestic.ManualReturnTests.input
    record = domestic.ManualReturnTests.record
    decide = domestic.ManualReturnTests.decide
    ready = domestic.ManualReturnTests.ready
    create = domestic.ManualReturnTests.create
    progress = domestic.ManualReturnTests.progress
    owner_action = domestic.ManualReturnTests.owner_action
    shipped = domestic.ManualReturnTests.shipped
    def setUp(self):
        domestic.ManualReturnTests.setUp(self)
        settings.POLICY['grading_cases']['enabled'] = True
        self.parcel = self.shipped()

    def open(self, **changes):
        values = dict(submission_id=self.id,shipment_leg='RETURN_TO_OWNER',shipment_id=self.parcel['id'],client_reference=uuid.uuid4(),
            kind='MISSING',details='Please investigate the selected domestic return.',share_shipment_details=True)
        values.update(changes); return c.open_shipment_case(self.req(self.owner),**values)

    def test_domestic_context_excludes_address_cards_proofs_and_result_details(self):
        row,_ = self.open(); context = row['context']; self.assertEqual(context['shipment']['source'],'GRADING_RETURN_MANUAL')
        self.assertEqual(context['shipment']['status'],'IN_TRANSIT')
        for key in ('address','street','phone','card_references','evidence','certificate','internal_note'):
            self.assertNotIn(key,str(context))

    def test_demo_or_expired_domestic_source_cannot_create_new_shipment_case(self):
        GradingReturnRequest.objects.filter(pk=self.parcel['id']).update(mode='DEMO')
        self.error(ErrorCode.NOT_FOUND,self.open)
        GradingReturnRequest.objects.filter(pk=self.parcel['id']).update(mode='MANUAL',redacted_at=timezone.now())
        self.error(ErrorCode.NOT_FOUND,self.open); self.assertFalse(GradingCase.objects.exists())

    def test_cancelled_or_owner_confirmed_source_cannot_open_new_shipping_inquiry(self):
        row,_ = self.progress(self.parcel,'DELIVERED'); self.owner_action(row,'OWNER_CONFIRMED')
        self.error(ErrorCode.GRADING_CASE_INELIGIBLE,self.open)

    def test_case_resolution_and_context_reads_make_no_native_or_tracking_writes(self):
        before = GradingReturnRequest.objects.values().get(pk=self.parcel['id'])
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected native call')):
            row,_ = self.open(); c.detail(self.req(self.owner),row['id']); c.withdraw(self.req(self.owner),row['id'],1)
        self.assertEqual(GradingReturnRequest.objects.values().get(pk=self.parcel['id']),before)
