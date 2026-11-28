# SPDX-License-Identifier: AGPL-3.0-only
"""Signed sandbox URLs, hostile callbacks, durable IPN replay and real-money isolation."""
import copy
import hashlib
import hmac
import json
import os
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError
from django.test import TestCase, Client
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from apps.commerce import sandbox_payments as pay
from apps.commerce.models import SandboxPayment, OrderPlacement, OrderReceiptConfirmation
from .test_orders import OrderFixture


class SandboxPaymentTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp();self.order_id=self.place()['id'];self.updated=parse_datetime(OrderPlacement.objects.get().snapshot['updated_at']);self.original_calls=copy.deepcopy(self.calls)
        p=copy.deepcopy(settings.POLICY);p['vnpay_sandbox'].update(enabled=True,return_url='https://merchant.example.test/api/payments/vnpay-sandbox/return/')
        self.enterContext(self.settings(POLICY=p,VNPAY_SANDBOX_TMN_CODE='DEMOTEST',VNPAY_SANDBOX_HASH_SECRET='sandbox-test-signing-secret-only'))
        self.public=Client(enforce_csrf_checks=True)

    def start(self,**changes):
        values=dict(order_id=self.order_id,client_reference=uuid.uuid4(),expected_order_updated_at=self.updated,demo_accepted=True);values.update(changes)
        req=self.req();req.META={'REMOTE_ADDR':'127.0.0.1','HTTP_X_FORWARDED_FOR':'attacker.example'}
        return pay.start(req,**values)

    def callback(self,**changes):
        row=SandboxPayment.objects.get()
        values=dict(vnp_TmnCode=row.merchant_code,vnp_Amount=str(int(row.amount)*100),vnp_TxnRef=row.reference,vnp_OrderInfo=pay.order_info(row),
            vnp_ResponseCode='00',vnp_TransactionStatus='00',vnp_TransactionNo='123456789',vnp_BankCode='NCB',
            vnp_PayDate=timezone.now().astimezone(pay.VN).strftime('%Y%m%d%H%M%S'))
        values.update(changes)
        return values

    def send(self,values=None,path='ipn',mac=None):
        values=self.callback() if values is None else values
        query=pay.canonical(values)+'&vnp_SecureHash='+(mac or pay.signature(values))
        return self.public.get('/api/payments/vnpay-sandbox/'+path+'/?'+query)

    def test_url_amount_expiry_signature_and_demo_identity(self):
        result,changed=self.start();self.assertTrue(changed);self.assertTrue(result['is_demo'])
        parsed=urlsplit(result['payment_url']);self.assertEqual(parsed.netloc,'sandbox.vnpayment.vn')
        params={k:v[0] for k,v in parse_qs(parsed.query).items()};mac=params.pop('vnp_SecureHash')
        self.assertEqual(params['vnp_Amount'],'10000');self.assertEqual(params['vnp_IpAddr'],'127.0.0.1')
        self.assertTrue(params['vnp_OrderInfo'].startswith('DEMO '));self.assertEqual(params['vnp_CurrCode'],'VND')
        self.assertEqual(mac,pay.signature(params));self.assertEqual(params['vnp_Version'],'2.1.0')
        self.assertNotIn(self.checkout_id,result['payment_url']);self.assertNotIn(settings.VNPAY_SANDBOX_HASH_SECRET,str(result))

    def test_canonical_encoding_and_independent_hmac_vector(self):
        values={'vnp_B':'A +/~','vnp_A':'12'}
        expected=b'vnp_A=12&vnp_B=A+%2B%2F%7E'
        self.assertEqual(pay.canonical(values).encode(),expected)
        mac=hmac.new(b'sandbox-test-signing-secret-only',expected,hashlib.sha512).hexdigest()
        self.assertEqual(pay.signature(values),mac)

    def test_owner_retry_active_attempt_and_reference_binding(self):
        ref=uuid.uuid4();first,_=self.start(client_reference=ref)
        same,changed=self.start(client_reference=ref);self.assertFalse(changed);self.assertEqual(first,same)
        self.error(ErrorCode.CONFLICT,self.start)
        self.error(ErrorCode.CONFLICT,self.start,client_reference=ref,expected_order_updated_at=self.updated+timedelta(seconds=1))
        self.error(ErrorCode.NOT_FOUND,pay.listing,self.req(self.other),self.order_id)
        self.assertEqual(len(pay.listing(self.req(),self.order_id)),1)
        self.assertEqual(SandboxPayment.objects.count(),1)

    def test_only_ipn_commits_sandbox_result_and_duplicate_is_idempotent(self):
        self.start();values=self.callback()
        response=self.send(values,path='return');self.assertEqual(response.status_code,200)
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')
        self.assertEqual(self.send(values).json()['RspCode'],'00')
        self.assertEqual(self.send(values).json()['RspCode'],'02')
        row=SandboxPayment.objects.get();self.assertEqual(row.status,'SUCCEEDED');self.assertIsNotNone(row.paid_at)
        order=OrderPlacement.objects.get();self.assertFalse(order.snapshot['is_paid']);self.assertEqual(order.snapshot['charge_status'],'NONE')
        self.assertFalse(OrderReceiptConfirmation.objects.exists());self.assertEqual(self.create_count,1)
        self.assertEqual(self.calls,self.original_calls)
        self.assertEqual(response.headers['Cache-Control'],'no-store');self.assertEqual(response.headers['Referrer-Policy'],'no-referrer')
        self.assertIsNone(pay.listing(self.req(),self.order_id)[0]['payment_url'])

    def test_invalid_signature_does_not_query_attempt_or_change_state(self):
        self.start();values=self.callback()
        with patch.object(SandboxPayment.objects,'select_for_update',side_effect=AssertionError('No lookup before MAC')):
            self.assertEqual(self.send(values,mac='0'*128).json()['RspCode'],'97')
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')
        self.assertEqual(self.send(values,path='return',mac='0'*128).status_code,400)

    def test_duplicate_query_fields_and_oversized_callbacks_rejected(self):
        self.start();values=self.callback();query=pay.canonical(values)+'&vnp_SecureHash='+pay.signature(values)
        for suffix in ('&vnp_Amount=10000','&vnp_SecureHash=bad','&extra=x'):
            response=self.public.get('/api/payments/vnpay-sandbox/ipn/?'+query+suffix)
            self.assertEqual(response.json()['RspCode'],'97')
        values['vnp_Extra']='x'*9000
        self.assertEqual(self.send(values).json()['RspCode'],'97')
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')

    def test_amount_merchant_order_info_and_unknown_reference_binding(self):
        self.start()
        for changes,code in ((dict(vnp_Amount='1'),'04'),(dict(vnp_CurrCode='USD'),'04'),(dict(vnp_OrderInfo='Other order'),'04'),(dict(vnp_TmnCode='OTHER123'),'97'),(dict(vnp_TxnRef=uuid.uuid4().hex),'01')):
            self.assertEqual(self.send(self.callback(**changes)).json()['RspCode'],code)
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')

    def test_failed_suspicious_and_conflicting_terminal_results(self):
        self.start();values=self.callback(vnp_ResponseCode='24',vnp_TransactionStatus='02',vnp_TransactionNo='0')
        self.assertEqual(self.send(values).json()['RspCode'],'00');self.assertEqual(SandboxPayment.objects.get().status,'FAILED')
        self.assertEqual(self.send(self.callback()).json()['RspCode'],'99')
        self.assertEqual(SandboxPayment.objects.get().status,'FAILED')
        # A new explicitly requested attempt may follow a terminal failed demo.
        self.start();row=SandboxPayment.objects.order_by('-id').first()
        values.update(vnp_TxnRef=row.reference,vnp_OrderInfo=pay.order_info(row),vnp_ResponseCode='07',vnp_TransactionStatus='00')
        self.assertEqual(self.send(values).json()['RspCode'],'00');row.refresh_from_db();self.assertEqual(row.status,'REVIEW_REQUIRED')
        self.error(ErrorCode.CONFLICT,self.start)

    def test_invalid_dates_fields_and_late_callback(self):
        self.start();row=SandboxPayment.objects.get()
        for changes in (dict(vnp_PayDate='bad'),dict(vnp_PayDate=''),dict(vnp_BankCode='?'),dict(vnp_TransactionNo='bad'),dict(vnp_ResponseCode='0'),
                        dict(vnp_PayDate=(row.expires_at+timedelta(seconds=1)).astimezone(pay.VN).strftime('%Y%m%d%H%M%S'))):
            self.assertEqual(self.send(self.callback(**changes)).json()['RspCode'],'99')
        # Arrival after expiry is accepted if the signed payment time was within its validity window.
        values=self.callback()
        with patch('apps.commerce.sandbox_payments.timezone.now',return_value=row.expires_at+timedelta(days=1)):
            self.assertEqual(self.send(values).json()['RspCode'],'00')

    def test_expired_pending_link_is_hidden_and_attempt_cap_is_enforced(self):
        self.start();row=SandboxPayment.objects.get();row.expires_at=timezone.now()-timedelta(seconds=1);row.save()
        self.assertTrue(pay.listing(self.req(),self.order_id)[0]['expired']);self.assertIsNone(pay.listing(self.req(),self.order_id)[0]['payment_url'])
        p=copy.deepcopy(settings.POLICY);p['vnpay_sandbox']['max_attempts']=1
        with self.settings(POLICY=p):self.error(ErrorCode.SANDBOX_PAYMENT_LIMIT,self.start)

    def test_no_implicit_ack_no_production_gateway_and_no_missing_credentials(self):
        self.error(ErrorCode.SANDBOX_ACK_REQUIRED,self.start,demo_accepted=False)
        p=copy.deepcopy(settings.POLICY);p['vnpay_sandbox']['gateway_url']='https://pay.vnpay.vn/vpcpay.html'
        with self.settings(POLICY=p):self.error(ErrorCode.INTEGRATION_NOT_CONFIGURED,self.start)
        with self.settings(VNPAY_SANDBOX_HASH_SECRET=''):self.error(ErrorCode.INTEGRATION_NOT_CONFIGURED,self.start)
        p['vnpay_sandbox']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.start)
        self.assertFalse(SandboxPayment.objects.exists())

    def test_currency_fraction_paid_state_and_stale_quote_rejected(self):
        baseline=copy.deepcopy(OrderPlacement.objects.get().snapshot)
        for kind in ('fraction','currency','paid','canceled'):
            row=OrderPlacement.objects.get();row.snapshot=copy.deepcopy(baseline)
            if kind=='fraction':row.snapshot['total']['gross']['amount']='100.5'
            elif kind=='currency':row.snapshot['total']['gross']['currency']='USD'
            elif kind=='paid':row.snapshot['is_paid']=True
            else:row.snapshot['status']='CANCELED'
            row.save();self.error(ErrorCode.SANDBOX_PAYMENT_UNSUPPORTED,self.start)
        row.snapshot=baseline;row.save()
        self.error(ErrorCode.CONFLICT,self.start,expected_order_updated_at=self.updated-timedelta(seconds=1))

    def test_persistence_failure_returns_retry_code_and_retains_pending(self):
        self.start();values=self.callback()
        with patch.object(SandboxPayment,'save',side_effect=DatabaseError('Unavailable')):
            self.assertEqual(self.send(values).json()['RspCode'],'99')
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')
        self.assertEqual(self.send(values).json()['RspCode'],'00')

    def test_incomplete_ipn_does_not_freeze_a_later_success(self):
        self.start()
        self.assertEqual(self.send(self.callback(vnp_ResponseCode='99',vnp_TransactionStatus='01')).json()['RspCode'],'99')
        self.assertEqual(SandboxPayment.objects.get().status,'PENDING')
        self.assertEqual(self.send(self.callback()).json()['RspCode'],'00')

    def test_inactive_owner_and_history_gate_block_replay_and_history(self):
        ref=uuid.uuid4();self.start(client_reference=ref)
        self.user.is_active=False;self.user.save()
        self.error(ErrorCode.AUTH_REQUIRED,self.start,client_reference=ref)
        self.error(ErrorCode.AUTH_REQUIRED,pay.listing,self.req(),self.order_id)
        self.user.is_active=True;self.user.save()
        p=copy.deepcopy(settings.POLICY);p['orders']['history_enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,pay.listing,self.req(),self.order_id)

    def test_start_database_failure_does_not_return_or_leave_a_payment_link(self):
        with patch.object(SandboxPayment,'save',side_effect=DatabaseError('Unavailable')):
            with self.assertRaises(DatabaseError):self.start()
        self.assertFalse(SandboxPayment.objects.exists())
        self.assertEqual(self.calls,self.original_calls)

    def test_ipn_still_accepts_inactive_owner_observation_without_native_side_effects(self):
        self.start();self.user.is_active=False;self.user.save()
        self.assertEqual(self.send(self.callback()).json()['RspCode'],'00')
        self.assertFalse(OrderPlacement.objects.get().snapshot['is_paid'])

    def test_policy_rejects_production_url_and_unsafe_callback_configuration(self):
        for env in ({'POLICY_VNPAY_SANDBOX_GATEWAY_URL':'https://pay.vnpay.vn/vpcpay.html'},
                    {'POLICY_VNPAY_SANDBOX_RETURN_URL':'http://merchant.test/api/payments/vnpay-sandbox/return/'},
                    {'POLICY_VNPAY_SANDBOX_RETURN_URL':'https://user:pass@merchant.test/api/payments/vnpay-sandbox/return/'},
                    {'POLICY_VNPAY_SANDBOX_EXPIRY_MINUTES':'61'}, {'POLICY_DEMO_SHIPPING_MAX_EVENTS':'201'}):
            with patch.dict(os.environ,env),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_start_history_owner_and_csrf(self):
        self.client.force_login(self.user)
        mutation='mutation($o:ID!,$r:UUID!,$t:DateTime!){startMyVnpaySandboxPayment(orderId:$o,clientReference:$r,expectedOrderUpdatedAt:$t,demoAccepted:true){ok changed payment{id isDemo provider paymentUrl amount{amount currency}} errors{code}}}'
        payload={'query':mutation,'variables':{'o':self.order_id,'r':str(uuid.uuid4()),'t':self.updated.isoformat()}}
        result=self.client.post('/graphql/',json.dumps(payload),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['startMyVnpaySandboxPayment']['ok'])
        self.client.force_login(self.other)
        result=self.client.post('/graphql/',json.dumps({'query':'{mySandboxPayments(orderId:"%s"){id}}'%self.order_id}),content_type='application/json').json()
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post('/graphql/',json.dumps(payload),content_type='application/json').status_code,403)
        self.assertEqual(self.public.post('/api/payments/vnpay-sandbox/ipn/').status_code,403)
