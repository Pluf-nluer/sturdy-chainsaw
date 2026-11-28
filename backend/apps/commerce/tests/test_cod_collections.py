# SPDX-License-Identifier: AGPL-3.0-only
"""Actual cash records, exact amounts, owner isolation and atomic dual-actor correction."""
import copy
import json
import os
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from graphql import parse, validate
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from apps.core.schema import schema as local_schema
from apps.commerce import cod_collections as c, orders, delivery, cancellations
from apps.commerce.models import CodCollection, CodCollectionEvent, OrderPlacement, OrderReceiptConfirmation, OrderCancellationRequest, OrderCancellationExecution
from .test_orders import OrderFixture, schema


class CodCollectionFixture(OrderFixture):
    def setUp(self):
        super().setUp()
        p=copy.deepcopy(settings.POLICY);p['cod_collections']['enabled']=True;p['manual_operations']['enabled']=True
        p['orders'].update(delivery_enabled=True,receipt_enabled=True)
        self.enterContext(self.settings(POLICY=p))
        self.operator=User.objects.create_user('cash_operator','cash@example.test',None,display_name='Operator',role='ADMIN')
        self.corrector=User.objects.create_user('cash_corrector','corrector@example.test',None,display_name='Corrector',role='ADMIN')
        self.operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['record_cod_collections','view_cod_collections','void_cod_collections']))
        self.corrector.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['void_cod_collections','view_cod_collections','record_cod_collections']))
        self.id=self.place()['id'];self.value=self.native_orders[self.checkout_id]
        self.value.update(status='FULFILLED',updatedAt=timezone.now().isoformat(),authorizeStatus='NONE',totalAuthorized={'amount':'0','currency':'VND'},
            transactions=[],payments=[],giftCards=[],metadata=[{'key':'cxtra.payment_method','value':'COD'}])
        self.value['lines'][0].update(id='private-order-line',quantityFulfilled=2,isShippingRequired=True)
        self.value['fulfillments']=[dict(id='private-fulfillment',status='FULFILLED',trackingNumber='PRIVATE-TRACK',created=timezone.now().isoformat(),
            lines=[dict(quantity=2,orderLine={'id':'private-order-line'})])]
        self.after_read=None
        view=delivery.refresh(self.req(),self.id)
        delivery.confirm(self.req(),self.id,uuid.uuid4(),view['revision'],True)
        order=OrderPlacement.objects.get(pk=self.id)
        self.values=dict(order_id=self.id,client_reference=uuid.uuid4(),expected_revision=0,expected_order_updated_at=parse_datetime(self.value['updatedAt']),
            amount=str(order.expected_total),currency=order.currency,collected_at=timezone.now(),message='Full COD cash collection recorded.',
            evidence_reference=uuid.uuid4(),operations_confirmed=True,internal_note='Private cash desk reference.')

    def native(self,document,variables):
        if document not in (c.READ,delivery.READ):return super().native(document,variables)
        self.assertEqual(validate(schema(),parse(document)),[]);self.assertEqual(variables,{'id':self.value['id']})
        self.calls.append((document,copy.deepcopy(variables)))
        value=copy.deepcopy(self.value)
        if document==c.READ and self.after_read:self.after_read()
        return {'order':value}

    def record(self,user=None,**changes):return c.record(self.req(user or self.operator),**{**self.values,**changes})

    def void(self,row,user=None,**changes):
        values=dict(order_id=self.id,client_reference=uuid.uuid4(),expected_revision=row['revision'],message='Incorrect cash entry corrected; no refund action.',
            evidence_reference=uuid.uuid4(),operations_confirmed=True,incorrect_entry_confirmed=True,internal_note='Private correction review.')
        return c.void(self.req(user or self.corrector),**{**values,**changes})


class CodCollectionTests(CodCollectionFixture,TestCase):

    def test_actual_record_is_atomic_and_never_native_paid_or_sandbox(self):
        row,changed=self.record();self.assertTrue(changed);self.assertEqual(row['status'],'RECORDED')
        self.assertEqual(row['source'],'ADMIN_COD_CASH_RECORD');self.assertFalse(row['is_demo']);self.assertFalse(row['native_payment_updated'])
        self.assertEqual(Decimal(row['amount']['amount']),Decimal(self.values['amount']))
        self.assertEqual(CodCollectionEvent.objects.count(),1)
        order=OrderPlacement.objects.get(pk=self.id);self.assertFalse(order.snapshot['is_paid']);self.assertEqual(order.snapshot['total_charged']['amount'],'0')
        self.assertEqual([q for q,_ in self.calls if q.startswith('mutation')],[orders.CREATE])

    def test_owner_view_and_history_omit_staff_evidence_and_native_capabilities(self):
        self.record();view=c.get(self.req(),self.id);history=c.history(self.req(),self.id)
        for secret in ('Private cash desk reference',str(self.values['evidence_reference']),self.value['id'],self.checkout_id,'PRIVATE-TRACK',self.user.email,'recorded_by_id','evidence_reference','internal_note','receipt_id'):
            self.assertNotIn(secret,str(view)+str(history))
        self.assertEqual(view['status'],'RECORDED');self.assertEqual(len(history['items']),1)
        self.assertEqual(c.history(self.req(self.operator),self.id,staff=True)['items'][0]['internal_note'],'Private cash desk reference.')

    def test_foreign_buyer_and_seller_cannot_read_cash_records(self):
        self.record()
        self.error(ErrorCode.NOT_FOUND,c.get,self.req(self.other),self.id)
        self.error(ErrorCode.NOT_FOUND,c.history,self.req(self.other),self.id)
        self.other.role='SELLER';self.other.save(update_fields=['role'])
        self.error(ErrorCode.NOT_FOUND,c.get,self.req(self.other),self.id)

    def test_no_record_and_empty_history_are_distinct_from_foreign_order(self):
        self.assertIsNone(c.get(self.req(),self.id));self.assertEqual(c.history(self.req(),self.id)['items'],[])

    def test_exact_record_replay_is_read_only_and_mutated_payload_conflicts(self):
        self.record();before=len(self.calls)
        self.assertFalse(self.record()[1]);self.assertEqual(len(self.calls),before);self.assertEqual(CodCollectionEvent.objects.count(),1)
        self.error(ErrorCode.CONFLICT,self.record,message='Changed cash assertion.')

    def test_second_nonce_cannot_double_collect(self):
        self.record()
        self.error(ErrorCode.CONFLICT,self.record,client_reference=uuid.uuid4())
        self.error(ErrorCode.COD_COLLECTION_STATE,self.record,client_reference=uuid.uuid4(),expected_revision=1)
        self.assertEqual(CodCollectionEvent.objects.count(),1)

    def test_void_requires_other_admin_and_does_not_refund_or_erase_history(self):
        row,_=self.record();before=len(self.calls)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.void,row,user=self.operator)
        row,changed=self.void(row);self.assertTrue(changed);self.assertEqual(row['status'],'VOIDED');self.assertIsNotNone(row['voided_at'])
        self.assertEqual(len(self.calls),before);self.assertEqual(CodCollectionEvent.objects.count(),2)
        self.assertEqual(c.get(self.req(),self.id)['status'],'VOIDED')
        self.assertEqual([e['status'] for e in c.history(self.req(),self.id)['items']],['VOIDED','RECORDED'])

    def test_void_replay_and_nonce_conflict(self):
        row,_=self.record();ref=uuid.uuid4();evidence=uuid.uuid4()
        result,_=self.void(row,client_reference=ref,evidence_reference=evidence)
        again,changed=self.void(row,client_reference=ref,evidence_reference=evidence)
        self.assertFalse(changed);self.assertEqual(again['revision'],result['revision'])
        self.error(ErrorCode.CONFLICT,self.void,row,client_reference=ref,evidence_reference=evidence,message='Different correction.')

    def test_correction_then_rerecord_preserves_original_events(self):
        row,_=self.record();row,_=self.void(row)
        row,_=self.record(client_reference=uuid.uuid4(),expected_revision=row['revision'],message='Corrected collection evidence recorded.',evidence_reference=uuid.uuid4())
        self.assertEqual(row['revision'],3);self.assertEqual(row['status'],'RECORDED');self.assertEqual(CodCollectionEvent.objects.count(),3)
        self.assertEqual(CodCollectionEvent.objects.get(revision=1).message,self.values['message'])

    def test_final_event_slot_is_reserved_for_void(self):
        p=copy.deepcopy(settings.POLICY);p['cod_collections']['max_events']=2
        with self.settings(POLICY=p):
            row,_=self.record();row,_=self.void(row)
            self.error(ErrorCode.COD_COLLECTION_LIMIT,self.record,client_reference=uuid.uuid4(),expected_revision=row['revision'])
        self.assertEqual(CodCollectionEvent.objects.count(),2)

    def test_permissions_active_role_and_explicit_ack_before_native_read(self):
        before=len(self.calls)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record,user=self.other)
        self.error(ErrorCode.AUTH_REQUIRED,c.record,self.req(AnonymousUser()),**self.values)
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.record,operations_confirmed=False)
        self.operator.user_permissions.remove(Permission.objects.get(codename='record_cod_collections'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record);self.assertEqual(len(self.calls),before)

    def test_separate_view_permission_and_replay_permission_recheck(self):
        self.record();self.operator.user_permissions.remove(Permission.objects.get(codename='view_cod_collections'))
        self.error(ErrorCode.AUTH_FORBIDDEN,c.listing,self.req(self.operator))
        self.operator.user_permissions.remove(Permission.objects.get(codename='record_cod_collections'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)

    def test_admin_cannot_collect_or_correct_own_purchase(self):
        OrderPlacement.objects.filter(pk=self.id).update(user=self.operator)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record)

    def test_buyer_receipt_and_full_native_delivery_are_both_required(self):
        receipt=OrderReceiptConfirmation.objects.get(placement_id=self.id);receipt.delete()
        self.error(ErrorCode.COD_COLLECTION_STATE,self.record)
        self.assertFalse(CodCollection.objects.exists())

    def test_native_financial_and_delivery_facts_fail_closed(self):
        original=copy.deepcopy(self.value)
        for key,value in dict(status='CANCELED',isPaid=True,chargeStatus='PARTIAL',totalCharged={'amount':'1','currency':'VND'},authorizeStatus='FULL',
            totalAuthorized={'amount':'1','currency':'VND'},transactions=[{'id':'transaction'}],payments=[{'id':'payment'}],giftCards=[{'id':'gift'}],metadata=[]).items():
            with self.subTest(key=key):
                self.value.clear();self.value.update(copy.deepcopy(original));self.value[key]=value
                self.error(ErrorCode.COD_COLLECTION_STATE,self.record)
        self.assertFalse(CodCollection.objects.exists())

    def test_exact_amount_currency_and_original_agreement_are_enforced(self):
        self.error(ErrorCode.CONFLICT,self.record,amount='1')
        self.error(ErrorCode.CONFLICT,self.record,currency='USD')
        OrderPlacement.objects.filter(pk=self.id).update(expected_total=Decimal(self.values['amount'])+1)
        self.error(ErrorCode.CONFLICT,self.record)

    def test_bad_input_and_future_or_pre_order_collection_time(self):
        for amount in ('NaN','Infinity','-1','0','1e2',1.5,True):
            with self.subTest(amount=amount):self.error(ErrorCode.VALIDATION_INVALID,self.record,amount=amount)
        self.error(ErrorCode.VALIDATION_INVALID,self.record,collected_at=timezone.now()+timedelta(days=1))
        self.error(ErrorCode.VALIDATION_INVALID,self.record,collected_at=timezone.now()-timedelta(days=1))
        self.error(ErrorCode.VALIDATION_INVALID,self.record,message='')

    def test_stale_revision_and_native_date_never_persist(self):
        self.error(ErrorCode.CONFLICT,self.record,expected_revision=9)
        self.error(ErrorCode.CONFLICT,self.record,expected_order_updated_at=self.values['expected_order_updated_at']-timedelta(seconds=1))
        self.assertFalse(CodCollection.objects.exists())

    def test_native_read_failure_and_wrong_identity_never_create_record(self):
        with patch('apps.commerce.order_client.query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,self.record)
        self.value['checkoutId']='foreign-checkout';self.error(ErrorCode.PROVIDER_UNAVAILABLE,self.record)
        self.assertFalse(CodCollection.objects.exists())

    def test_permission_revocation_during_native_read_is_rechecked(self):
        self.after_read=lambda:self.operator.user_permissions.remove(Permission.objects.get(codename='record_cod_collections'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.record);self.assertFalse(CodCollection.objects.exists())

    def test_local_audit_failure_rolls_back_record_and_cache(self):
        before=OrderPlacement.objects.get(pk=self.id).observed_at
        with patch.object(c,'append',side_effect=RuntimeError('Audit store unavailable')):
            with self.assertRaises(RuntimeError):self.record()
        self.assertFalse(CodCollection.objects.exists());self.assertEqual(OrderPlacement.objects.get(pk=self.id).observed_at,before)

    def test_active_cancellation_and_unresolved_native_latch_block_cash_entry(self):
        request=OrderCancellationRequest.objects.create(placement_id=self.id,requester=self.user,requester_kind='CUSTOMER',client_reference=uuid.uuid4(),
            digest='0'*64,reason='CHANGED_MIND',context={},native_status='UNFULFILLED',native_updated_at=timezone.now(),observed_at=timezone.now())
        self.error(ErrorCode.COD_COLLECTION_STATE,self.record)
        request.status='REJECTED';request.closed_at=timezone.now();request.save(update_fields=['status','closed_at'])
        OrderCancellationExecution.objects.create(placement_id=self.id,actor=self.operator,client_reference=uuid.uuid4(),digest='0'*64,state='UNKNOWN')
        self.error(ErrorCode.COD_COLLECTION_STATE,self.record)
        self.assertFalse(CodCollection.objects.exists())

    def test_newer_local_observation_during_native_read_is_not_overwritten(self):
        def newer():
            order=OrderPlacement.objects.get(pk=self.id);snapshot=copy.deepcopy(order.snapshot)
            snapshot['updated_at']=(self.values['expected_order_updated_at']+timedelta(seconds=1)).isoformat()
            OrderPlacement.objects.filter(pk=self.id).update(snapshot=snapshot)
        self.after_read=newer
        self.error(ErrorCode.CONFLICT,self.record);self.assertFalse(CodCollection.objects.exists())

    def test_void_acknowledgments_and_audit_failure_preserve_record(self):
        row,_=self.record()
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.void,row,incorrect_entry_confirmed=False)
        with patch.object(c,'append',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError):self.void(row)
        saved=CodCollection.objects.get();self.assertEqual(saved.status,'RECORDED');self.assertEqual(saved.revision,1)
        self.assertEqual(CodCollectionEvent.objects.count(),1)

    def test_owner_history_and_admin_listing_use_keyset_pagination(self):
        row,_=self.record();self.void(row)
        first=c.history(self.req(),self.id,first=1);self.assertTrue(first['has_next_page'])
        second=c.history(self.req(),self.id,first=1,before_id=first['end_id']);self.assertEqual(second['items'][0]['revision'],1)
        self.assertEqual(c.listing(self.req(self.operator),status='VOIDED')['items'][0]['order_id'],self.id)
        self.error(ErrorCode.VALIDATION_INVALID,c.listing,self.req(self.operator),first=0)

    def test_disabling_writes_preserves_read_access_and_cancellation_guard(self):
        self.record();p=copy.deepcopy(settings.POLICY);p['manual_operations']['enabled']=False
        with self.settings(POLICY=p):
            self.assertEqual(c.get(self.req(),self.id)['status'],'RECORDED')
            self.error(ErrorCode.FEATURE_DISABLED,self.record)
        self.assertIn('MANUAL_COD_COLLECTION_RECORDED',cancellations.eligibility(OrderPlacement.objects.get(pk=self.id),OrderPlacement.objects.get(pk=self.id).snapshot))

    def test_policy_bounds_are_strict(self):
        for key,value in dict(POLICY_COD_COLLECTIONS_MAX_EVENTS='1',POLICY_COD_COLLECTIONS_PAGE_SIZE='101',POLICY_COD_COLLECTIONS_LOOKBACK_DAYS='0').items():
            with patch.dict(os.environ,{key:value}),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_owner_schema_cannot_request_staff_fields(self):
        result=local_schema.execute('{myOrderCodCollection(orderId:"'+str(self.id)+'"){ evidenceReference }}',context_value=self.req())
        self.assertTrue(result.errors);self.assertIn('Cannot query field',str(result.errors[0]))

    def test_graphql_record_and_owner_read_contract(self):
        values=self.values
        mutation='''mutation($order:ID!,$ref:UUID!,$updated:DateTime!,$amount:String!,$when:DateTime!,$proof:UUID!){adminRecordCodCollection(orderId:$order,clientReference:$ref,expectedRevision:0,expectedOrderUpdatedAt:$updated,amount:$amount,currency:"VND",collectedAt:$when,message:"COD cash collected.",evidenceReference:$proof,operationsConfirmed:true){ok changed collection{status revision source nativePaymentUpdated} errors{code}}}'''
        result=local_schema.execute(mutation,context_value=self.req(self.operator),variable_values=dict(order=str(self.id),ref=str(values['client_reference']),updated=values['expected_order_updated_at'].isoformat(),amount=values['amount'],when=values['collected_at'].isoformat(),proof=str(values['evidence_reference'])))
        self.assertIsNone(result.errors);self.assertTrue(result.data['adminRecordCodCollection']['ok'])
        result=local_schema.execute('{myOrderCodCollection(orderId:"'+str(self.id)+'"){status source isDemo nativePaymentUpdated}}',context_value=self.req())
        self.assertIsNone(result.errors);self.assertEqual(result.data['myOrderCodCollection']['status'],'RECORDED')

    def test_http_mutation_still_requires_csrf(self):
        client=Client(enforce_csrf_checks=True);client.force_login(self.operator)
        response=client.post('/graphql/',data=json.dumps({'query':'mutation { adminRecordCodCollection }'}),content_type='application/json')
        self.assertEqual(response.status_code,403)
