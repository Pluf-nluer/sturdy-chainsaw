# SPDX-License-Identifier: AGPL-3.0-only
"""Owner isolation, pinned native contracts and explicit receipt boundaries."""
import copy
import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from graphql import parse, validate
from graphql.execution.values import get_variable_values
from apps.core.errors import DomainError, ErrorCode
from apps.commerce import delivery as d, orders as o
from apps.commerce.models import OrderPlacement, OrderDeliverySnapshot, OrderReceiptConfirmation
from .test_orders import OrderFixture, schema


class DeliveryTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.id=self.place()['id']
        self.native_value=self.native_orders[self.checkout_id]
        self.native_value.update(status='FULFILLED',updatedAt=timezone.now().isoformat())
        self.native_value['lines'][0].update(id='private-order-line',quantityFulfilled=2,isShippingRequired=True)
        self.native_value['fulfillments']=[dict(id='private-fulfillment',status='FULFILLED',trackingNumber='TRACK-1',created=timezone.now().isoformat(),
            lines=[dict(quantity=2,orderLine={'id':'private-order-line'})])]
        self.provider.side_effect=self.delivery_native

    def delivery_native(self,document,variables):
        if document!=d.READ:return self.native(document,variables)
        tree=parse(document);self.assertEqual(validate(schema(),tree),[])
        self.assertNotIsInstance(get_variable_values(schema(),tree.definitions[0].variable_definitions,variables),list)
        self.assertEqual(variables,{'id':self.native_value['id']})
        self.calls.append((document,copy.deepcopy(variables)))
        return {'order':copy.deepcopy(self.native_value)}

    def refresh(self):return d.refresh(self.req(),self.id)

    def confirm(self,**changes):
        values=dict(client_reference=uuid.uuid4(),expected_delivery_revision=1,received=True)
        values.update(changes)
        return d.confirm(self.req(),self.id,**values)

    def test_cache_null_until_explicit_refresh_and_no_implicit_receipt(self):
        self.assertIsNone(d.get(self.req(),self.id));self.assertIsNone(d.get_receipt(self.req(),self.id))
        value=self.refresh()
        self.assertTrue(value['can_confirm_receipt']);self.assertEqual(value['revision'],1)
        self.assertEqual(value['shipments'][0]['tracking_number'],'TRACK-1')
        self.assertEqual(value['shipments'][0]['lines'][0]['quantity'],2)
        self.assertIsNone(d.get_receipt(self.req(),self.id));self.assertEqual(self.create_count,1)
        self.assertEqual([q for q,v in self.calls if q.startswith('mutation')],[o.CREATE])

    def test_public_projection_has_no_native_identifiers(self):
        value=self.refresh();representation=str(value)
        for secret in (self.checkout_id,self.native_value['id'],'private-order-line','private-fulfillment'):
            self.assertNotIn(secret,representation)
        self.assertEqual(len(value['shipments'][0]['reference']),64)
        row=OrderPlacement.objects.get(pk=self.id)
        self.assertNotEqual(d.reference(row,'private-fulfillment'),d.reference(row,'other'))

    def test_ownership_checked_before_network_even_for_staff(self):
        self.other.is_staff=True;self.other.is_superuser=True;self.other.save()
        before=len(self.calls)
        for fn in (d.get,d.get_receipt,d.refresh):
            self.error(ErrorCode.NOT_FOUND,fn,self.req(self.other),self.id)
        self.error(ErrorCode.NOT_FOUND,d.confirm,self.req(self.other),self.id,uuid.uuid4(),1,True)
        self.assertEqual(len(self.calls),before)

    def test_inactive_and_anonymous_cannot_read(self):
        self.error(ErrorCode.AUTH_REQUIRED,d.get,self.req(AnonymousUser()),self.id)
        self.user.is_active=False;self.user.save()
        self.error(ErrorCode.AUTH_REQUIRED,d.refresh,self.req(),self.id)

    def test_feature_gates_and_history_gate(self):
        for gate in ('delivery_enabled','history_enabled'):
            with self.policy(**{gate:False}):self.error(ErrorCode.FEATURE_DISABLED,d.refresh,self.req(),self.id)
        self.refresh()
        with self.policy(receipt_enabled=False):
            self.assertIsNotNone(d.get(self.req(),self.id))
            self.error(ErrorCode.FEATURE_DISABLED,self.confirm)

    def test_same_payload_preserves_revision_changed_payload_increments(self):
        first=self.refresh();second=self.refresh()
        self.assertEqual(second['revision'],1);self.assertGreaterEqual(second['observed_at'],first['observed_at'])
        self.native_value['fulfillments'][0]['trackingNumber']='TRACK-2'
        self.assertEqual(self.refresh()['revision'],2)

    def test_split_shipments_cover_order_and_canceled_history_ignored(self):
        first=self.native_value['fulfillments'][0];first['lines'][0]['quantity']=1
        second=copy.deepcopy(first);second.update(id='private-second',trackingNumber='TRACK-2')
        canceled=copy.deepcopy(first);canceled.update(id='private-canceled',status='CANCELED')
        self.native_value['fulfillments']=[first,second,canceled]
        self.assertTrue(self.refresh()['can_confirm_receipt'])

    def test_overlapping_shipments_fail_eligibility(self):
        second=copy.deepcopy(self.native_value['fulfillments'][0]);second['id']='second'
        self.native_value['fulfillments'].append(second)
        value=self.refresh();self.assertIn('SHIPMENT_COVERAGE_INCOMPLETE',value['confirmation_issues'])
        self.error(ErrorCode.ORDER_RECEIPT_NOT_READY,self.confirm)

    def test_partial_or_unconfirmed_order_cannot_confirm(self):
        for status in ('PARTIALLY_FULFILLED','UNCONFIRMED','CANCELED'):
            self.native_value['status']=status
            value=self.refresh();self.assertFalse(value['can_confirm_receipt'])
            self.error(ErrorCode.ORDER_RECEIPT_NOT_READY,self.confirm,expected_delivery_revision=value['revision'])
        self.native_value['status']='FULFILLED';self.native_value['lines'][0]['quantityFulfilled']=1
        self.assertIn('QUANTITY_NOT_FULFILLED',self.refresh()['confirmation_issues'])

    def test_return_refund_replace_and_pending_fulfillments_require_review(self):
        for status in ('RETURNED','REFUNDED','REPLACED','REFUNDED_AND_RETURNED','WAITING_FOR_APPROVAL'):
            self.native_value['fulfillments'][0]['status']=status
            value=self.refresh();self.assertFalse(value['can_confirm_receipt'])
            self.assertIn('FULFILLMENT_STATE_REQUIRES_REVIEW',value['confirmation_issues'])

    def test_unavailable_lines_are_visible_but_ineligible(self):
        self.native_value['fulfillments'][0]['lines']=None
        value=self.refresh();self.assertIn('FULFILLMENT_LINES_UNAVAILABLE',value['confirmation_issues'])
        self.native_value['fulfillments'][0]['lines']=[dict(quantity=2,orderLine=None)]
        self.assertFalse(self.refresh()['can_confirm_receipt'])

    def test_foreign_lines_wrong_native_binding_and_tracking_limits_fail_closed(self):
        baseline=copy.deepcopy(self.native_value)
        invalid=[]
        row=copy.deepcopy(baseline);row['fulfillments'][0]['lines'][0]['orderLine']['id']='foreign';invalid.append(row)
        row=copy.deepcopy(baseline);row['checkoutId']='foreign';invalid.append(row)
        row=copy.deepcopy(baseline);row['channel']['slug']='foreign';invalid.append(row)
        row=copy.deepcopy(baseline);row['fulfillments'][0]['trackingNumber']='x'*256;invalid.append(row)
        row=copy.deepcopy(baseline);row['fulfillments'][0]['trackingNumber']='bad\ntracking';invalid.append(row)
        row=copy.deepcopy(baseline);row['lines'][0]['quantityFulfilled']=True;invalid.append(row)
        row=copy.deepcopy(baseline);row['fulfillments'][0]['status']='DELIVERED';invalid.append(row)
        for value in invalid:
            self.native_value=value
            with self.assertRaises(DomainError):self.refresh()
            self.assertFalse(OrderDeliverySnapshot.objects.exists())
        self.native_value=baseline
        with self.policy(max_shipments=1):
            self.native_value['fulfillments']*=2
            with self.assertRaises(DomainError):self.refresh()

    def test_network_failure_does_not_erase_snapshot_or_record_receipt(self):
        first=self.refresh()
        self.provider.side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)
        self.error(ErrorCode.UPSTREAM_NETWORK,self.confirm)
        self.assertEqual(d.get(self.req(),self.id),first)
        self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_older_native_snapshot_is_rejected(self):
        self.refresh()
        self.native_value['updatedAt']=(parse_datetime(self.native_value['updatedAt'])-timedelta(days=1)).isoformat()
        self.error(ErrorCode.CONFLICT,self.refresh)
        self.assertEqual(d.get(self.req(),self.id)['revision'],1)

    def test_acknowledgment_reference_and_revision_are_required(self):
        self.error(ErrorCode.CONFLICT,self.confirm)
        self.refresh()
        for value in (False,None,1,'true'):
            self.error(ErrorCode.ORDER_RECEIPT_ACK_REQUIRED,self.confirm,received=value)
        self.error(ErrorCode.VALIDATION_INVALID,self.confirm,client_reference='bad')
        self.error(ErrorCode.VALIDATION_INVALID,self.confirm,expected_delivery_revision=True)
        self.error(ErrorCode.CONFLICT,self.confirm,expected_delivery_revision=2)

    def test_explicit_confirmation_idempotency_and_no_payment_write(self):
        self.refresh();ref=uuid.uuid4()
        receipt,changed=self.confirm(client_reference=ref);self.assertTrue(changed)
        calls=len(self.calls)
        same,changed=self.confirm(client_reference=ref)
        self.assertFalse(changed);self.assertEqual(receipt,same);self.assertEqual(len(self.calls),calls)
        self.error(ErrorCode.CONFLICT,self.confirm)
        row=OrderPlacement.objects.get(pk=self.id)
        self.assertFalse(row.snapshot['is_paid']);self.assertEqual(row.snapshot['charge_status'],'NONE')
        self.assertEqual(self.create_count,1)

    def test_fresh_native_change_conflicts_and_persists_latest_view(self):
        self.refresh();self.native_value['fulfillments'][0]['trackingNumber']='CHANGED'
        self.error(ErrorCode.CONFLICT,self.confirm)
        self.assertEqual(d.get(self.req(),self.id)['revision'],2)
        self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_concurrent_local_refresh_is_checked_again_before_commit(self):
        self.refresh();original=d.refresh
        def race(*args):
            result=original(*args)
            self.native_value['fulfillments'][0]['trackingNumber']='CHANGED'
            original(*args)
            return result
        with patch.object(d,'refresh',side_effect=race):self.error(ErrorCode.CONFLICT,self.confirm)
        self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_regular_order_refresh_between_native_read_and_receipt_is_rejected(self):
        self.refresh();original=d.refresh
        def race(*args):
            result=original(*args)
            self.native_value['updatedAt']=(timezone.now()+timedelta(seconds=1)).isoformat()
            self.native_value['status']='CANCELED'
            o.refresh(self.req(),self.id)
            return result
        with patch.object(d,'refresh',side_effect=race):self.error(ErrorCode.CONFLICT,self.confirm)
        self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_account_deactivated_during_native_read_cannot_commit_receipt(self):
        self.refresh();original=d.refresh
        def deactivate(*args):
            result=original(*args)
            self.user.is_active=False;self.user.save()
            return result
        with patch.object(d,'refresh',side_effect=deactivate):self.error(ErrorCode.AUTH_REQUIRED,self.confirm)
        self.assertFalse(OrderReceiptConfirmation.objects.exists())

    def test_owner_reference_cannot_be_reused_for_another_order(self):
        self.refresh();ref=uuid.uuid4();self.confirm(client_reference=ref)
        row=OrderPlacement.objects.get(pk=self.id)
        row.pk=None;row.client_reference=uuid.uuid4();row.checkout_id='another-private-checkout'
        row.checkout_token=uuid.uuid4();row.native_order_id='another-private-order';row.save(force_insert=True)
        self.error(ErrorCode.CONFLICT,d.confirm,self.req(),row.pk,ref,1,True)
        self.assertEqual(OrderReceiptConfirmation.objects.count(),1)

    def test_later_native_return_does_not_rewrite_owner_statement(self):
        self.refresh();receipt,_=self.confirm();stored=copy.deepcopy(OrderReceiptConfirmation.objects.get().snapshot)
        self.native_value['status']='PARTIALLY_RETURNED';self.native_value['fulfillments'][0]['status']='RETURNED'
        self.refresh()
        self.assertEqual(d.get_receipt(self.req(),self.id),receipt)
        self.assertEqual(OrderReceiptConfirmation.objects.get().snapshot,stored)

    def test_database_failure_creates_no_partial_confirmation(self):
        self.refresh()
        with patch.object(OrderReceiptConfirmation.objects,'create',side_effect=RuntimeError('Database unavailable')):
            with self.assertRaises(RuntimeError):self.confirm()
        self.assertFalse(OrderReceiptConfirmation.objects.exists());self.assertTrue(OrderDeliverySnapshot.objects.exists())

    def api(self,query,variables=None):
        return self.client.post('/graphql/',json.dumps({'query':query,'variables':variables or {}}),content_type='application/json').json()

    def test_graphql_owner_workflow_and_csrf(self):
        self.client.force_login(self.user)
        query='mutation($id:ID!){refreshMyOrderDelivery(id:$id){ok errors{code} delivery{id revision canConfirmReceipt shipments{reference trackingNumber lines{productName quantity}}}}}'
        result=self.api(query,{'id':self.id});self.assertNotIn('errors',result)
        value=result['data']['refreshMyOrderDelivery'];self.assertTrue(value['ok']);self.assertTrue(value['delivery']['canConfirmReceipt'])
        confirm='mutation($id:ID!,$ref:UUID!){confirmMyOrderReceived(id:$id,clientReference:$ref,expectedDeliveryRevision:1,received:true){ok changed receipt{id deliveryRevision confirmedAt} errors{code}}}'
        value=self.api(confirm,{'id':self.id,'ref':str(uuid.uuid4())})['data']['confirmMyOrderReceived']
        self.assertTrue(value['ok']);self.assertTrue(value['changed'])
        self.client.force_login(self.other)
        result=self.api('{myOrderDelivery(id:"%s"){id}}'%self.id)
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post('/graphql/',{'query':query},content_type='application/json').status_code,403)
