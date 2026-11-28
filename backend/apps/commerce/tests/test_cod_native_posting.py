# SPDX-License-Identifier: AGPL-3.0-only
"""Durable native manual posting, exact correlation proof and fail-closed money-source linkage."""
import copy
import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import connection, transaction
from django.test import TransactionTestCase, Client
from django.utils import timezone
from graphql import parse, validate
from graphql.execution.values import get_variable_values
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema as local_schema
from apps.commerce import cod_native_posting as n, cod_collections as c, payment_overview as overview, orders
from apps.commerce.models import CodNativePosting as Posting, CodNativePostingEvent as Event, CodCollection, OrderPlacement
from .test_cod_collections import CodCollectionFixture
from .test_orders import schema


class CodNativePostingTests(CodCollectionFixture,TransactionTestCase):
    def setUp(self):
        super().setUp()
        policy=copy.deepcopy(settings.POLICY);policy['cod_collections']['native_posting_enabled']=True
        policy['payment_overview']['enabled']=True
        self.enterContext(self.settings(POLICY=policy))
        self.permission=Permission.objects.get(codename='post_cod_collections_to_saleor')
        self.corrector.user_permissions.add(self.permission)
        self.recorded,_=self.record()
        self.value['channel']['orderSettings']={'markAsPaidStrategy':'TRANSACTION_FLOW'}
        self.app['permissions'].append({'code':'HANDLE_PAYMENTS'})
        self.post_count=0;self.mode='success';self.after_post_read=None
        self.post_values=dict(order_id=self.id,client_reference=uuid.uuid4(),expected_collection_revision=self.recorded['revision'],
            expected_order_updated_at=self.values['expected_order_updated_at'],evidence_reference=uuid.uuid4(),operations_confirmed=True,
            record_verified=True,internal_note='Private second-admin cash review.')

    def native(self,document,variables):
        if document not in (n.READ,n.CREATE):return super().native(document,variables)
        tree=parse(document);self.assertEqual(validate(schema(),tree),[])
        self.assertNotIsInstance(get_variable_values(schema(),tree.definitions[0].variable_definitions,variables),list)
        self.calls.append((document,copy.deepcopy(variables)));self.assertEqual(variables['id'],self.value['id'])
        if document==n.READ:
            value=copy.deepcopy(self.value)
            if self.after_post_read:self.after_post_read()
            return {'app':copy.deepcopy(self.app),'order':value}
        self.post_count+=1
        self.assertFalse(connection.in_atomic_block)
        row=Posting.objects.get();self.assertEqual(row.state,'SUBMITTING');self.assertEqual(Event.objects.count(),1)
        payload=variables['transaction']
        self.assertEqual(payload['pspReference'],n.correlation(row));self.assertEqual(payload['availableActions'],[])
        self.assertEqual(payload['amountCharged'],{'amount':format(CodCollection.objects.get().amount,'f'),'currency':'VND'})
        if self.mode=='before':raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        if self.mode=='errors':return {'transactionCreate':{'transaction':None,'errors':[{'code':'INVALID'}]}}
        amount=str(CodCollection.objects.get().amount)
        self.value.update(isPaid=True,chargeStatus='FULL',updatedAt=timezone.now().isoformat(),totalCharged={'amount':amount,'currency':'VND'})
        item=dict(id='private-native-transaction',pspReference=payload['pspReference'],chargedAmount={'amount':amount,'currency':'VND'})
        item.update({name:{'amount':'0','currency':'VND'} for name in n.ZERO_FIELDS})
        self.value['transactions']=[item]
        if self.mode=='price_change':
            self.value['total']['gross']['amount']=str(CodCollection.objects.get().amount+1)
            self.value.update(isPaid=False,chargeStatus='PARTIAL')
        if self.mode=='after':raise DomainError(ErrorCode.UPSTREAM_NETWORK)
        if self.mode=='foreign_reference':item['pspReference']='unrelated-real-payment'
        if self.mode=='extra_transaction':self.value['transactions'].append(copy.deepcopy(item))
        if self.mode=='wrong_amount':item['chargedAmount']['amount']='1'
        if self.mode=='pending':item['refundPendingAmount']['amount']='1'
        if self.mode=='legacy':self.value['payments']=[{'id':'legacy-payment'}]
        if self.mode=='malformed':return {'transactionCreate':{'transaction':{'order':{'id':'wrong-order'}},'errors':[]}}
        return {'transactionCreate':{'transaction':{'order':copy.deepcopy(self.value)},'errors':[]}}

    def post(self,user=None,**changes):return n.post(self.req(user or self.corrector),**{**self.post_values,**changes})

    def test_second_admin_native_payment_has_durable_intent_and_exact_proof(self):
        row,changed=self.post();self.assertTrue(changed);self.assertEqual(row['state'],'CONFIRMED')
        self.assertEqual(row['confirmation_source'],'SALEOR_RESPONSE');self.assertEqual(self.post_count,1)
        self.assertEqual(Event.objects.count(),2);self.assertTrue(OrderPlacement.objects.get(pk=self.id).snapshot['is_paid'])
        self.assertEqual(CodCollection.objects.get().status,'RECORDED')

    def test_recorder_and_order_buyer_cannot_approve_native_posting(self):
        self.operator.user_permissions.add(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.post,user=self.operator)
        OrderPlacement.objects.filter(pk=self.id).update(user=self.corrector)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.post);self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_posting_permission_gate_and_explicit_review_are_required(self):
        self.corrector.user_permissions.remove(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.post)
        self.corrector.user_permissions.add(self.permission)
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.post,record_verified=False)
        policy=copy.deepcopy(settings.POLICY);policy['cod_collections']['native_posting_enabled']=False
        with self.settings(POLICY=policy):self.error(ErrorCode.FEATURE_DISABLED,self.post)
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_preview_is_read_only_and_returns_bound_amount_and_revision(self):
        quote=n.preview(self.req(self.corrector),self.id)
        self.assertEqual(quote['collection_revision'],1);self.assertEqual(quote['order_updated_at'],self.post_values['expected_order_updated_at'])
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_legacy_strategy_missing_strategy_and_existing_payment_fail_before_intent(self):
        for policy in ({'markAsPaidStrategy':'PAYMENT_FLOW'},None,{}):
            with self.subTest(policy=policy):
                self.value['channel']['orderSettings']=policy
                self.error(ErrorCode.COD_COLLECTION_STATE,self.post)
        self.value['channel']['orderSettings']={'markAsPaidStrategy':'TRANSACTION_FLOW'}
        self.value['transactions']=[{'id':'existing-payment'}]
        self.error(ErrorCode.COD_COLLECTION_STATE,self.post)
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_exact_replay_never_queries_or_posts_again(self):
        self.post();before=len(self.calls)
        self.assertFalse(self.post()[1]);self.assertEqual(len(self.calls),before);self.assertEqual(self.post_count,1)
        self.error(ErrorCode.CONFLICT,self.post,internal_note='Different review.')

    def test_new_nonce_cannot_retry_unknown_even_when_no_native_write_occurred(self):
        self.mode='before';row,_=self.post();self.assertEqual(row['state'],'UNKNOWN')
        self.error(ErrorCode.CONFLICT,self.post,client_reference=uuid.uuid4());self.assertEqual(self.post_count,1)
        observed,changed=n.reconcile(self.req(self.corrector),self.id,staff=True)
        self.assertEqual(observed['state'],'UNKNOWN');self.assertFalse(changed);self.assertEqual(Event.objects.count(),2)

    def test_timeout_after_commit_is_read_only_reconciled_with_exact_reference(self):
        self.mode='after';self.assertEqual(self.post()[0]['state'],'UNKNOWN')
        row,changed=n.reconcile(self.req(self.corrector),self.id,staff=True)
        self.assertTrue(changed);self.assertEqual(row['state'],'CONFIRMED');self.assertEqual(row['confirmation_source'],'SALEOR_READ')
        self.assertEqual(self.post_count,1);self.assertEqual(Event.objects.count(),3)

    def test_owner_payment_refresh_can_prove_existing_approved_intent_without_admin_rights(self):
        self.mode='after';self.post()
        view=overview.refresh(self.req(),self.id)
        self.assertTrue(view['native']['is_paid']);self.assertEqual(view['cod_cash']['posting_state'],'CONFIRMED')
        self.assertTrue(view['cod_cash']['posting_matches_observation']);self.assertFalse(view['requires_review'])
        self.assertEqual(self.post_count,1)

    def test_generic_paid_state_or_another_reference_does_not_confirm_this_posting(self):
        self.mode='foreign_reference';row,_=self.post();self.assertEqual(row['state'],'UNKNOWN')
        row,_=n.reconcile(self.req(self.corrector),self.id,staff=True);self.assertEqual(row['state'],'UNKNOWN')
        view=overview.get(self.req(),self.id);self.assertIn('CASH_AND_NATIVE_PAYMENT_OBSERVED',view['review_reasons'])
        self.assertIn('COD_NATIVE_POSTING_UNRESOLVED',view['review_reasons'])

    def test_extra_transaction_wrong_amount_pending_money_and_legacy_payload_stay_unknown(self):
        # Each test run has one immutable attempt; directly test alternative native proof shapes.
        self.post();row=Posting.objects.get();order=OrderPlacement.objects.get(pk=self.id);record=CodCollection.objects.get()
        native=copy.deepcopy(self.value)
        for change in ('extra','amount','pending','legacy'):
            value=copy.deepcopy(native)
            if change=='extra':value['transactions'].append(copy.deepcopy(value['transactions'][0]))
            if change=='amount':value['transactions'][0]['chargedAmount']['amount']='1'
            if change=='pending':value['transactions'][0]['refundPendingAmount']['amount']='1'
            if change=='legacy':value['payments']=[{'id':'legacy'}]
            with self.subTest(change=change):self.assertFalse(n.proof(order,record,row,value))

    def test_native_error_payload_never_means_safe_to_retry_or_void(self):
        self.mode='errors';row,_=self.post();self.assertEqual(row['state'],'UNKNOWN')
        self.error(ErrorCode.COD_COLLECTION_STATE,self.void,self.recorded)
        self.assertEqual(CodCollection.objects.get().status,'RECORDED');self.assertEqual(self.post_count,1)

    def test_confirmed_native_posting_prevents_local_cash_void(self):
        self.post();self.error(ErrorCode.COD_COLLECTION_STATE,self.void,self.recorded)
        self.assertTrue(OrderPlacement.objects.get(pk=self.id).snapshot['is_paid'])

    def test_stale_collection_revision_and_native_timestamp_never_post(self):
        self.error(ErrorCode.CONFLICT,self.post,expected_collection_revision=999)
        self.error(ErrorCode.CONFLICT,self.post,expected_order_updated_at=self.post_values['expected_order_updated_at']-timedelta(seconds=1))
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_permission_revocation_during_read_is_rechecked_before_intent(self):
        self.after_post_read=lambda:self.corrector.user_permissions.remove(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.post);self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_rollbackable_outer_transaction_is_rejected_before_native_write(self):
        with transaction.atomic():
            with self.assertRaises(RuntimeError):self.post()
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_local_finalization_failure_preserves_latch_and_can_be_observed(self):
        with patch.object(n,'finish',side_effect=RuntimeError('Local audit unavailable')):
            self.error(ErrorCode.COD_NATIVE_POSTING_UNKNOWN,self.post)
        self.assertEqual(Posting.objects.get().state,'SUBMITTING');self.assertEqual(self.post_count,1)
        self.assertEqual(n.reconcile(self.req(self.corrector),self.id,staff=True)[0]['state'],'CONFIRMED')

    def test_link_suppresses_overlap_only_for_the_exact_verified_observation(self):
        self.post();view=overview.get(self.req(),self.id)
        self.assertTrue(view['cod_cash']['posting_matches_observation']);self.assertNotIn('CASH_AND_NATIVE_PAYMENT_OBSERVED',view['review_reasons'])
        orders.refresh(self.req(),self.id)
        view=overview.get(self.req(),self.id);self.assertFalse(view['cod_cash']['posting_matches_observation'])
        self.assertIn('COD_NATIVE_POSTING_REQUIRES_RECHECK',view['review_reasons'])
        self.assertTrue(overview.refresh(self.req(),self.id)['cod_cash']['posting_matches_observation'])

    def test_later_financial_changes_keep_history_but_remove_current_link_proof(self):
        self.post();self.value['transactions'][0]['refundPendingAmount']['amount']='1';self.value['updatedAt']=timezone.now().isoformat()
        view=overview.refresh(self.req(),self.id)
        self.assertEqual(view['cod_cash']['posting_state'],'CONFIRMED');self.assertFalse(view['cod_cash']['posting_matches_observation'])
        self.assertTrue(view['requires_review']);self.assertEqual(Event.objects.count(),2)

    def test_disabling_native_writes_keeps_readonly_reconciliation_and_cash_hold(self):
        self.mode='after';self.post();policy=copy.deepcopy(settings.POLICY);policy['cod_collections']['native_posting_enabled']=False
        with self.settings(POLICY=policy):
            self.assertEqual(n.reconcile(self.req(self.corrector),self.id,staff=True)[0]['state'],'CONFIRMED')
            self.error(ErrorCode.FEATURE_DISABLED,self.post)
        self.error(ErrorCode.COD_COLLECTION_STATE,self.void,self.recorded)

    def test_owner_and_other_users_never_receive_staff_reference_or_evidence(self):
        staff,_=self.post();owner=n.get(self.req(),self.id)
        for value in (staff['transaction_reference'],str(self.post_values['evidence_reference']),'Private second-admin cash review.','private-native-transaction',self.value['id']):
            self.assertNotIn(value,str(owner)+str(overview.get(self.req(),self.id)))
        self.error(ErrorCode.NOT_FOUND,n.get,self.req(self.other),self.id)
        self.error(ErrorCode.NOT_FOUND,n.reconcile,self.req(self.other),self.id)

    def test_malformed_native_response_stays_unknown_without_discarding_cash(self):
        self.mode='malformed';self.assertEqual(self.post()[0]['state'],'UNKNOWN')
        self.assertEqual(CodCollection.objects.get().status,'RECORDED');self.assertEqual(self.post_count,1)

    def test_owner_graphql_type_cannot_read_staff_transaction_reference(self):
        result=local_schema.execute('{myOrderCodNativePosting(orderId:"'+str(self.id)+'"){transactionReference}}',context_value=self.req())
        self.assertTrue(result.errors);self.assertIn('Cannot query field',str(result.errors[0]))

    def test_preview_graphql_contract_is_a_read_only_preparation(self):
        result=local_schema.execute('mutation{adminPreviewCodNativePosting(orderId:"'+str(self.id)+'"){ok quote{collectionRevision orderUpdatedAt amount{amount currency}} errors{code}}}',context_value=self.req(self.corrector))
        self.assertIsNone(result.errors);self.assertTrue(result.data['adminPreviewCodNativePosting']['ok'])
        self.assertEqual(self.post_count,0);self.assertFalse(Posting.objects.exists())

    def test_cash_correction_during_native_read_cannot_be_posted(self):
        self.after_post_read=lambda:self.void(self.recorded)
        self.error(ErrorCode.COD_COLLECTION_STATE,self.post)
        self.assertEqual(CodCollection.objects.get().status,'VOIDED');self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_graphql_post_contract_and_owner_metadata(self):
        value=self.post_values
        query='''mutation($order:ID!,$ref:UUID!,$updated:DateTime!,$proof:UUID!){adminPostCodCollectionToSaleor(orderId:$order,clientReference:$ref,expectedCollectionRevision:1,expectedOrderUpdatedAt:$updated,evidenceReference:$proof,operationsConfirmed:true,recordVerified:true){ok changed posting{state confirmationSource} errors{code}}}'''
        result=local_schema.execute(query,context_value=self.req(self.corrector),variable_values=dict(order=str(self.id),ref=str(value['client_reference']),updated=value['expected_order_updated_at'].isoformat(),proof=str(value['evidence_reference'])))
        self.assertIsNone(result.errors);self.assertTrue(result.data['adminPostCodCollectionToSaleor']['ok'])
        result=local_schema.execute('{myOrderCodNativePosting(orderId:"'+str(self.id)+'"){state confirmationSource}}',context_value=self.req())
        self.assertIsNone(result.errors);self.assertEqual(result.data['myOrderCodNativePosting']['state'],'CONFIRMED')

    def test_http_native_post_requires_csrf(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.corrector)
        response=client.post('/graphql/',data=json.dumps({'query':'mutation{adminPostCodCollectionToSaleor}'}),content_type='application/json')
        self.assertEqual(response.status_code,403);self.assertEqual(self.post_count,0)

    def test_native_handle_payments_scope_is_required_before_intent(self):
        self.app['permissions']=[item for item in self.app['permissions'] if item['code']!='HANDLE_PAYMENTS']
        self.error(ErrorCode.INTEGRATION_NOT_CONFIGURED,self.post)
        self.assertFalse(Posting.objects.exists());self.assertEqual(self.post_count,0)

    def test_price_race_records_only_actual_cash_amount_and_stays_unresolved(self):
        self.mode='price_change';row,_=self.post();self.assertEqual(row['state'],'UNKNOWN')
        self.assertEqual(self.value['transactions'][0]['chargedAmount']['amount'],str(CodCollection.objects.get().amount))
        self.assertEqual(self.value['chargeStatus'],'PARTIAL');self.assertEqual(self.post_count,1)
