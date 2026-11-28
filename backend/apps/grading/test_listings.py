# SPDX-License-Identifier: AGPL-3.0-only
"""Actual listing intent, card uniqueness, draft ownership and currency-safe downstream sync."""
import copy
import io
import json
import os
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.catalog import management as catalog
from . import listings as s, test_manual_results as fixture
from .models import Submission, GradingResult, GradingResultDecision, GradingListingRequest as Request, GradingListingEvent as Event


class GradingListingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.ManualResultTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename__in=['view_grading_listing_requests','review_grading_listing_requests']))
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='catalog',codename='manage_all_products'))
    req=fixture.ManualResultTests.req
    raw=fixture.ManualResultTests.raw
    confirm_intake=fixture.ManualResultTests.confirm_intake
    proof=fixture.ManualResultTests.proof
    dispatch_values=fixture.ManualResultTests.dispatch_values
    dispatch=fixture.ManualResultTests.dispatch
    error=fixture.ManualResultTests.error
    input=fixture.ManualResultTests.input
    record=fixture.ManualResultTests.record
    decide=fixture.ManualResultTests.decide

    def setUp(self):
        fixture.ManualResultTests.setUp(self)
        settings.POLICY['manual_operations']['enabled']=True;settings.POLICY['grading_listings']['enabled']=True
        self.owner.role='SELLER';self.owner.save()
        self.store=Store.objects.create(owner=self.owner,name='Grading Store',slug='grading-store')
        self.result,_=self.record();self.decide(self.result,requested_action='LIST_FOR_SALE')
        self.native=dict(id='listing-channel',currencyCode='USD',isActive=True)
        self.remote=self.enterContext(patch('apps.catalog.management.admin_query',side_effect=lambda *args,**kwargs:{'channel':self.native}))

    def create(self,**changes):
        offer=s.offer(self.req(self.owner),self.id)
        values=dict(submission_id=self.id,card_reference='actual-1',client_reference=uuid.uuid4(),expected_submission_revision=offer['submission_revision'],offer_digest_value=offer['offer_digest'],title='',price_value='125.50',currency='USD',condition='NEAR_MINT',language='ENGLISH',operations_confirmed=True,seller_note='Private listing instructions.')
        values.update(changes);return s.create(self.req(self.owner),**values)

    def review(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=1,decision='APPROVED',operations_confirmed=True,staff=True,message='Returned card and owner intent checked.',internal_note='Private operator assessment.',evidence_reference=uuid.uuid4(),product_type_id='card-product-type')
        values.update(changes);return s.decide(self.req(),**values)

    def withdraw(self,row,**changes):
        values=dict(id=row['id'],client_reference=uuid.uuid4(),expected_revision=1,decision='WITHDRAWN',operations_confirmed=True)
        values.update(changes);return s.decide(self.req(self.owner),**values)

    def test_actual_request_and_approval_create_unpublished_owned_draft_only(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'),patch('apps.catalog.management.mutation',side_effect=AssertionError('Native write forbidden')):
            row,_=self.create();self.assertFalse(ManagedProduct.objects.exists());result,_=self.review(row)
        product=ManagedProduct.objects.get();self.assertEqual(product.store_id,self.store.pk);self.assertEqual(product.created_by_id,self.operator.pk)
        self.assertEqual(product.price,125.5);self.assertEqual(product.expected_currency,'USD');self.assertFalse(product.desired_published)
        self.assertEqual(product.sync_status,'PENDING');self.assertIsNone(product.saleor_id);self.assertEqual(result['product_id'],product.pk)
        self.assertTrue(result['draft_created']);self.assertFalse(result['is_demo']);self.assertFalse(result['publication_performed']);self.assertFalse(result['certificate_verified'])
        self.assertIn('not been independently verified',product.description);self.assertNotIn('Private',product.description)
        self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_CONFIRMED')

    def test_source_choice_demo_and_missing_card_guards(self):
        GradingResultDecision.objects.filter(result_id=self.result['id']).update(requested_action='HOLD')
        self.error(ErrorCode.GRADING_LISTING_STATE,s.offer,self.req(self.owner),self.id)
        GradingResultDecision.objects.filter(result_id=self.result['id']).update(requested_action='LIST_FOR_SALE')
        result=GradingResult.objects.get(pk=self.result['id']);result.unresolved_issues=[dict(reference='actual-1',code='CARD_NOT_RETURNED')];result.save()
        self.error(ErrorCode.GRADING_LISTING_STATE,s.offer,self.req(self.owner),self.id)
        result.unresolved_issues=[];result.mode='DEMO';result.records_checked=False;result.evidence_reference=None;result.save()
        self.error(ErrorCode.GRADING_LISTING_STATE,s.offer,self.req(self.owner),self.id)

    def test_foreign_source_and_reference_cannot_be_listed(self):
        self.error(ErrorCode.NOT_FOUND,self.create,card_reference='foreign-card')
        self.other.role='SELLER';self.other.save()
        self.error(ErrorCode.NOT_FOUND,s.offer,self.req(self.other),self.id)
        self.error(ErrorCode.NOT_FOUND,self.create,submission_id=self.second['id'])
        self.assertFalse(Request.objects.exists())

    def test_seller_onboarding_and_active_store_are_required(self):
        self.owner.role='CUSTOMER';self.owner.save();self.error(ErrorCode.AUTH_FORBIDDEN,s.offer,self.req(self.owner),self.id)
        self.owner.role='SELLER';self.owner.save();self.store.is_suspended=True;self.store.save()
        self.error(ErrorCode.GRADING_LISTING_STATE,s.offer,self.req(self.owner),self.id)
        self.assertEqual(self.owner.role,'SELLER')

    def test_store_pause_and_owner_demotion_are_rechecked_on_approval(self):
        row,_=self.create();self.store.is_active=False;self.store.save()
        self.error(ErrorCode.GRADING_LISTING_STATE,self.review,row);self.assertFalse(ManagedProduct.objects.exists())
        self.store.is_active=True;self.store.save();self.owner.role='CUSTOMER';self.owner.save()
        self.error(ErrorCode.GRADING_LISTING_STATE,self.review,row)

    def test_approval_requires_both_grading_and_catalog_permissions(self):
        row,_=self.create();self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='catalog',codename='manage_all_products'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row)
        self.assertFalse(ManagedProduct.objects.exists())
        self.assertEqual(self.review(row,decision='REJECTED',product_type_id='')[0]['status'],'REJECTED')

    def test_review_permission_cannot_be_replaced_by_catalog_permission(self):
        row,_=self.create();self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='review_grading_listing_requests'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.review,row)

    def test_self_review_is_forbidden_even_with_all_permissions(self):
        row,_=self.create();self.owner.role='ADMIN';self.owner.save()
        self.owner.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename='review_grading_listing_requests'),Permission.objects.get(content_type__app_label='catalog',codename='manage_all_products'))
        self.error(ErrorCode.AUTH_FORBIDDEN,s.decide,self.req(self.owner),row['id'],uuid.uuid4(),1,'APPROVED',True,True,'Checked','',uuid.uuid4(),'card-type')

    def test_owner_scope_and_staff_fields_stay_private(self):
        row,_=self.create();self.review(row)
        self.error(ErrorCode.NOT_FOUND,s.detail,self.req(self.other),row['id']);self.assertEqual(s.listing(self.req(self.other))['items'],[])
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(self.warehouse),row['id'],True)
        owner=s.detail(self.req(self.owner),row['id']);self.assertNotIn('owner_id',owner);self.assertNotIn('Private operator',str(owner))
        self.assertTrue(all(e['actor_id'] is None and e['evidence_reference'] is None for e in owner['events']))

    def test_one_pending_or_approved_request_per_physical_card(self):
        row,_=self.create();self.error(ErrorCode.GRADING_LISTING_STATE,self.create)
        self.review(row);self.error(ErrorCode.GRADING_LISTING_STATE,self.create)
        self.assertEqual(Request.objects.count(),1);self.assertEqual(ManagedProduct.objects.count(),1)

    def test_withdraw_and_resubmit_does_not_reopen_old_request(self):
        row,_=self.create();old,_=self.withdraw(row);new,_=self.create()
        self.assertEqual(old['status'],'WITHDRAWN');self.assertNotEqual(row['id'],new['id']);self.assertFalse(ManagedProduct.objects.exists())

    def test_retained_request_quota_counts_withdrawn_and_rejected(self):
        settings.POLICY['grading_listings']['max_requests_per_card']=1
        row,_=self.create();self.withdraw(row);self.error(ErrorCode.GRADING_LISTING_LIMIT,self.create)

    def test_precise_positive_price_and_metadata_validation(self):
        for price in ('0','-1','NaN','Infinity','1.001'):
            self.error(ErrorCode.VALIDATION_INVALID,self.create,price_value=price)
        self.error(ErrorCode.VALIDATION_INVALID,self.create,condition='FAKE_GRADE')
        self.error(ErrorCode.VALIDATION_INVALID,self.create,language='Unknown')
        self.assertFalse(Request.objects.exists())

    def test_channel_currency_binding_rejects_wrong_owner_currency(self):
        self.error(ErrorCode.CATALOG_CURRENCY_MISMATCH,self.create,currency='VND',price_value='100000')
        offer=s.offer(self.req(self.owner),self.id);self.native['id']='other-channel'
        self.error(ErrorCode.CONFLICT,self.create,offer_digest_value=offer['offer_digest'])

    def test_channel_changes_after_request_do_not_reprice_or_create_draft(self):
        row,_=self.create();self.native['currencyCode']='VND'
        self.error(ErrorCode.CATALOG_CURRENCY_MISMATCH,self.review,row)
        self.assertFalse(ManagedProduct.objects.exists());self.assertEqual(Request.objects.get().price,125.5)

    def test_offer_terms_and_submission_revision_guards(self):
        offer=s.offer(self.req(self.owner),self.id);settings.POLICY['grading_listings']['terms_version']='updated-v2'
        self.error(ErrorCode.CONFLICT,self.create,offer_digest_value=offer['offer_digest'])
        self.error(ErrorCode.CONFLICT,self.create,expected_submission_revision=1)

    def test_native_currency_guard_runs_before_any_catalog_mutation(self):
        row,_=self.create();approved,_=self.review(row);product=ManagedProduct.objects.get(pk=approved['product_id']);self.native['currencyCode']='VND'
        with patch('apps.catalog.management.mutation',side_effect=AssertionError('Native write forbidden')):
            self.error(ErrorCode.CATALOG_CURRENCY_MISMATCH,catalog.synchronize,self.req(self.owner),product.pk,product.revision)
        self.assertIsNone(ManagedProduct.objects.get().saleor_id)

    def test_create_nonce_normalizes_payload_and_never_duplicates(self):
        nonce=uuid.uuid4();first,_=self.create(client_reference=nonce);same,changed=self.create(client_reference=nonce)
        self.assertFalse(changed);self.assertEqual(first['id'],same['id']);self.assertEqual(Request.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.create,client_reference=nonce,price_value='126.00')

    def test_approval_retry_needs_no_new_provider_read_or_draft(self):
        row,_=self.create();nonce=uuid.uuid4();proof=uuid.uuid4();first,_=self.review(row,client_reference=nonce,evidence_reference=proof)
        with patch('apps.catalog.management.admin_query',side_effect=AssertionError('Provider retry forbidden')):
            same,changed=self.review(row,client_reference=nonce,evidence_reference=proof)
        self.assertFalse(changed);self.assertEqual(first['product_id'],same['product_id']);self.assertEqual(ManagedProduct.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.review,row,client_reference=nonce,evidence_reference=uuid.uuid4())

    def test_stale_revision_and_terminal_case_cannot_be_approved_again(self):
        row,_=self.create();self.error(ErrorCode.CONFLICT,self.review,row,expected_revision=2)
        self.review(row);self.error(ErrorCode.CONFLICT,self.review,row)
        self.error(ErrorCode.GRADING_LISTING_STATE,self.review,row,expected_revision=2)

    def test_no_silent_draft_creation_on_rejection(self):
        row,_=self.create();rejected,_=self.review(row,decision='REJECTED',product_type_id='')
        self.assertEqual(rejected['status'],'REJECTED');self.assertIsNone(rejected['product_id']);self.assertFalse(ManagedProduct.objects.exists())
        self.assertTrue(self.create()[1])

    def test_approval_needs_proof_and_product_type_and_current_permission(self):
        row,_=self.create();self.error(ErrorCode.VALIDATION_INVALID,self.review,row,evidence_reference=None)
        self.error(ErrorCode.VALIDATION_INVALID,self.review,row,product_type_id='')
        self.operator.is_active=False;self.operator.save();self.error(ErrorCode.AUTH_REQUIRED,self.review,row)

    def test_audit_failure_rolls_back_new_draft_and_request_decision(self):
        row,_=self.create()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.review(row)
        self.assertFalse(ManagedProduct.objects.exists());self.assertEqual(Request.objects.get().status,'PENDING');self.assertEqual(Event.objects.count(),1)

    def test_create_audit_failure_rolls_back_entire_request(self):
        with patch.object(Event.objects,'create',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.create()
        self.assertFalse(Request.objects.exists())

    def test_owner_can_withdraw_with_creation_gate_disabled(self):
        row,_=self.create();settings.POLICY['manual_operations']['enabled']=False
        self.assertEqual(self.withdraw(row)[0]['status'],'WITHDRAWN')
        self.error(ErrorCode.FEATURE_DISABLED,self.create)

    def test_provider_failure_and_malformed_channel_leave_no_request(self):
        from apps.core.errors import DomainError
        with patch('apps.catalog.management.admin_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,s.offer,self.req(self.owner),self.id)
        self.native.pop('id');self.error(ErrorCode.PROVIDER_UNAVAILABLE,s.offer,self.req(self.owner),self.id)
        self.assertFalse(Request.objects.exists())

    def test_query_is_read_only_and_does_not_refresh_catalog(self):
        row,_=self.create();before=list(Event.objects.values());self.remote.reset_mock()
        s.detail(self.req(self.owner),row['id']);s.listing(self.req(self.owner));s.listing(self.req(),True)
        self.remote.assert_not_called();self.assertEqual(before,list(Event.objects.values()))

    def test_db_guards_duplicate_card_and_approval_without_draft(self):
        row,_=self.create();copy_row=Request.objects.get();copy_row.pk=uuid.uuid4();copy_row.client_reference=uuid.uuid4()
        with self.assertRaises(IntegrityError),transaction.atomic():copy_row.save(force_insert=True)
        with self.assertRaises(IntegrityError),transaction.atomic():Request.objects.filter(pk=row['id']).update(status='APPROVED')

    def test_cleanup_redacts_terminal_snapshots_but_keeps_approved_draft_and_duplicate_guard(self):
        row,_=self.create();row,_=self.review(row);product_id=row['product_id']
        with patch('apps.grading.listings.timezone.now',return_value=row['private_expires_at']):
            self.error(ErrorCode.GRADING_LISTING_EXPIRED,s.detail,self.req(self.owner),row['id']);self.assertEqual(s.prune(),1)
        self.assertEqual(Request.objects.get().card_snapshot,{});self.assertFalse(Event.objects.exclude(evidence_reference=None).exists())
        self.assertTrue(ManagedProduct.objects.filter(pk=product_id).exists());self.error(ErrorCode.GRADING_LISTING_STATE,self.create)

    def test_pending_requests_are_not_automatically_closed_by_cleanup(self):
        self.create();out=io.StringIO();call_command('prune_grading_listing_requests',stdout=out)
        self.assertIn('0',out.getvalue());self.assertEqual(Request.objects.get().status,'PENDING')

    def test_policy_validation_and_owner_read_after_role_change(self):
        for values in [dict(POLICY_GRADING_LISTINGS_PAGE_SIZE='101'),dict(POLICY_GRADING_LISTINGS_TERMS=''),dict(POLICY_GRADING_LISTINGS_MAX_REQUESTS_PER_CARD='201')]:
            with patch.dict(os.environ,values),self.assertRaises(ImproperlyConfigured):load_policy()
        row,_=self.create();self.owner.role='CUSTOMER';self.owner.save()
        self.assertEqual(s.detail(self.req(self.owner),row['id'])['id'],row['id'])

    def test_http_graphql_owner_request_admin_draft_and_csrf(self):
        self.client.force_login(self.owner)
        query='{myGradingListingOffer(submissionId:"%s"){offerDigest submissionRevision currency cards{reference certificateVerified}}}'%self.id
        result=self.client.post('/graphql/',json.dumps(dict(query=query)),content_type='application/json').json();self.assertNotIn('errors',result);offer=result['data']['myGradingListingOffer']
        query='mutation($s:ID!,$n:UUID!,$v:Int!,$d:String!){requestMyGradingListing(submissionId:$s,cardReference:"actual-1",clientReference:$n,expectedSubmissionRevision:$v,offerDigest:$d,price:"125.50",currency:"USD",condition:"NEAR_MINT",language:"ENGLISH",operationsConfirmed:true){ok request{id revision draftCreated} errors{code}}}'
        body=dict(query=query,variables=dict(s=self.id,n=str(uuid.uuid4()),v=offer['submissionRevision'],d=offer['offerDigest']))
        result=self.client.post('/graphql/',json.dumps(body),content_type='application/json').json();self.assertTrue(result['data']['requestMyGradingListing']['ok']);row=result['data']['requestMyGradingListing']['request']
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner);self.assertEqual(csrf.post('/graphql/',json.dumps(body),content_type='application/json').status_code,403)
        self.client.force_login(self.operator)
        query='mutation($id:UUID!,$n:UUID!,$e:UUID!){adminReviewGradingListingRequest(id:$id,clientReference:$n,expectedRevision:1,decision:"APPROVED",operationsConfirmed:true,message:"Actual card checked.",evidenceReference:$e,productTypeId:"card-type"){ok request{status productId draftCreated publicationPerformed} errors{code}}}'
        result=self.client.post('/graphql/',json.dumps(dict(query=query,variables=dict(id=row['id'],n=str(uuid.uuid4()),e=str(uuid.uuid4())))),content_type='application/json').json()
        self.assertTrue(result['data']['adminReviewGradingListingRequest']['ok']);self.assertFalse(result['data']['adminReviewGradingListingRequest']['request']['publicationPerformed'])
        self.client.force_login(self.owner)
        result=self.client.post('/graphql/',json.dumps(dict(query='{managedProducts{expectedCurrency}}')),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertEqual(result['data']['managedProducts'][0]['expectedCurrency'],'USD')

    def test_graphql_owner_cannot_select_staff_evidence_or_override_currency_guard(self):
        row,_=self.create();self.client.force_login(self.owner)
        query='{myGradingListingRequest(id:"%s"){ownerId events{evidenceReference}}}'%row['id']
        result=self.client.post('/graphql/',json.dumps(dict(query=query)),content_type='application/json').json();self.assertIn('errors',result)
        from apps.core.schema import schema
        self.assertNotIn('expectedCurrency',schema.graphql_schema.get_type('ProductInput').fields)

    def test_listing_currency_is_explicit_and_independent_from_grading_service_fees(self):
        self.native['currencyCode']='VND'
        row,_=self.create(currency='VND',price_value='100000');self.review(row)
        self.assertEqual(row['price'],'100000');self.assertEqual(ManagedProduct.objects.get().expected_currency,'VND')
        self.assertEqual(ManagedProduct.objects.get().price,100000);self.assertEqual(Submission.objects.get(pk=self.id).currency,'USD')

    def test_malformed_provider_currency_and_response_are_safe_domain_errors(self):
        self.native['currencyCode']=[]
        self.error(ErrorCode.PROVIDER_UNAVAILABLE,s.offer,self.req(self.owner),self.id)
        with patch('apps.catalog.management.admin_query',return_value=None):
            self.error(ErrorCode.PROVIDER_UNAVAILABLE,s.offer,self.req(self.owner),self.id)
