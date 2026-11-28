# SPDX-License-Identifier: AGPL-3.0-only
"""Exact currency cohorts, authorized store slices, cache completeness and demo-money separation."""
import copy
import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import ErrorCode
from apps.core.policy import load_policy
from apps.commerce import orders, cancellations
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, SellerOrderWork, SandboxPayment
from apps.commerce.tests.test_orders import OrderFixture, native_id
from . import services as reports


class ReportingTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('report_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        self.second=User.objects.create_user('report_second','second@example.test',None,display_name='Second',role='SELLER')
        self.admin=User.objects.create_user('report_admin','admin@example.test',None,display_name='Admin',role='ADMIN')
        self.admin.user_permissions.add(Permission.objects.get(content_type__app_label='commerce',codename='view_order_reports'))
        self.store=Store.objects.create(owner=self.seller,name='Report Store',slug='report-store')
        self.second_store=Store.objects.create(owner=self.second,name='Second Store',slug='report-second')
        for store,pid,vid,sku in ((self.store,'p1','v1','REPORT-1'),(self.second_store,'p2','v2','REPORT-2')):
            ManagedProduct.objects.create(store=store,saleor_id=pid,variant_id=vid,name='Card',slug='report-'+pid,sku=sku,price=100,
                product_type_id='type',desired_published=True,sync_status='READY',created_by=store.owner,updated_by=store.owner)
        line=copy.deepcopy(self.row['lines'][0]);line['variant']['id']='v2';line['variant']['product'].update(id='p2',slug='second-card')
        self.row['lines'].append(line)
        self.order_id=self.place()['id'];self.value=self.native_orders[self.checkout_id]
        self.start=date(2026,11,3);self.end=date(2026,11,6);self.zone=ZoneInfo('Asia/Ho_Chi_Minh')
        OrderPlacement.objects.filter(pk=self.order_id).update(created_at=datetime(2026,11,3,1,tzinfo=self.zone))

    def taxed(self,value,currency='VND'):
        return {kind:{'amount':str(value),'currency':currency} for kind in ('net','gross')}

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id);row['shippingPrice']=self.taxed('0')
        row['lines'][0].update(variant={'id':'v1','product':{'id':'p1'}},productName='Private First Card',productSku='REPORT-1',
            unitPrice=self.taxed('40'),totalPrice=self.taxed('80'))
        second=copy.deepcopy(row['lines'][0]);second.update(variant={'id':'v2','product':{'id':'p2'}},productName='Private Second Card',productSku='REPORT-2',
            unitPrice=self.taxed('10'),totalPrice=self.taxed('20'))
        row['lines'].append(second);return row

    def overview(self,user=None,platform=True,**changes):
        values=dict(date_from=self.start,date_to=self.end,platform=platform);values.update(changes)
        return reports.overview(self.req(user or self.admin),**values)

    def seller_report(self,**changes):return self.overview(self.seller,platform=False,**changes)

    def paid(self):
        self.value.update(isPaid=True,chargeStatus='FULL',totalCharged={'amount':'100','currency':'VND'},updatedAt=timezone.now().isoformat())
        orders.refresh(self.req(),self.order_id)

    def clone(self,currency='VND',paid=False,state='UNFULFILLED',when=None,entitle=True):
        original=OrderPlacement.objects.get(pk=self.order_id)
        original.pk=None;original.client_reference=uuid.uuid4();original.checkout_id=native_id();original.checkout_token=uuid.uuid4();original.native_order_id=native_id('Order')
        snapshot=copy.deepcopy(original.snapshot);snapshot.update(status=state,is_paid=paid,charge_status='FULL' if paid else 'NONE')
        snapshot['total_charged']={'amount':'100' if paid else '0','currency':currency}
        for field in ('subtotal','shipping_price','total'):
            for side in ('net','gross'):snapshot[field][side]['currency']=currency
        for line in snapshot['lines']:
            for field in ('unit_price','total_price'):
                for side in ('net','gross'):line[field][side]['currency']=currency
        original.snapshot=snapshot;original.currency=currency;original.save(force_insert=True)
        OrderPlacement.objects.filter(pk=original.pk).update(created_at=when or datetime(2026,11,4,1,tzinfo=self.zone))
        # Keep the instance date aligned too: subsequent save() must not restore auto_now_add's wall-clock date.
        original.refresh_from_db()
        if entitle:
            for source in OrderSellerEntitlement.objects.filter(placement_id=self.order_id):
                lines=copy.deepcopy(source.line_snapshot)
                for line in lines:
                    for field in ('unit_price','total_price'):
                        for side in ('net','gross'):line[field][side]['currency']=currency
                OrderSellerEntitlement.objects.create(placement=original,store=source.store,seller=source.seller,quantity=source.quantity,
                    line_snapshot=lines,line_snapshot_updated_at=parse_datetime(snapshot['updated_at']))
        return original

    def test_unpaid_cod_is_order_value_without_paid_revenue(self):
        report=self.overview();group=report['currency_groups'][0]
        self.assertEqual(report['order_count'],1);self.assertEqual(group['observed_gross_value'],Decimal('100'))
        self.assertEqual(group['fully_paid_order_gross_value'],0);self.assertEqual(group['observed_native_charged_amount'],0)
        self.assertFalse(report['settlement_verified']);self.assertEqual(report['time_basis'],'LOCAL_ORDER_INTENT_CREATED_AT')

    def test_native_paid_order_and_store_slice_are_kept_separate_from_platform_total(self):
        self.paid();platform=self.overview();seller=self.seller_report()
        self.assertEqual(platform['currency_groups'][0]['fully_paid_order_gross_value'],100)
        self.assertEqual(seller['currency_groups'][0]['fully_paid_order_gross_value'],80)
        self.assertEqual(seller['currency_groups'][0]['line_quantity'],2)
        self.assertIsNone(seller['currency_groups'][0]['observed_native_charged_amount'])
        other=self.overview(self.second,platform=False)
        self.assertEqual(other['currency_groups'][0]['fully_paid_order_gross_value'],20)
        for private in (self.user.email,self.checkout_id,self.value['id'],'Private Second Card','REPORT-2'):
            self.assertNotIn(private,str(seller))

    def test_currency_groups_never_use_implicit_fx(self):
        self.clone(currency='USD',paid=True)
        report=self.overview();groups={item['currency']:item for item in report['currency_groups']}
        self.assertEqual(set(groups),{'USD','VND'});self.assertEqual(groups['USD']['fully_paid_order_gross_value'],100)
        self.assertEqual(groups['VND']['fully_paid_order_gross_value'],0)
        self.assertNotIn('total_revenue',report)

    def test_half_open_local_dates_and_empty_days(self):
        self.clone(when=datetime(2026,11,3,0,tzinfo=self.zone))
        self.clone(when=datetime(2026,11,6,0,tzinfo=self.zone))
        self.clone(when=datetime(2026,11,2,23,59,tzinfo=self.zone))
        report=self.overview();self.assertEqual(report['order_count'],2)
        self.assertEqual(len(report['daily']),3);self.assertEqual(report['daily'][1]['currency_groups'],[])
        self.assertEqual(sum(g['order_count'] for day in report['daily'] for g in day['currency_groups']),2)
        self.assertEqual(report['daily'][0]['currency_groups'][0]['order_count'],2)

    def test_daily_money_sums_equal_currency_cohort_values_exactly(self):
        self.paid();self.clone(paid=True);self.clone(currency='USD',paid=True)
        report=self.seller_report()
        for group in report['currency_groups']:
            total=sum((g['fully_paid_order_gross_value'] for d in report['daily'] for g in d['currency_groups'] if g['currency']==group['currency']),Decimal('0'))
            self.assertEqual(total,group['fully_paid_order_gross_value'])

    def test_pending_and_rejected_intents_are_not_native_orders_or_money(self):
        for state in ('UNKNOWN','SUBMITTING','REJECTED'):
            row=self.clone(entitle=False);row.state=state;row.snapshot=None;row.native_order_id=None;row.save()
        report=self.overview()
        self.assertEqual(report['intent_count'],4);self.assertEqual(report['order_count'],1)
        self.assertEqual(report['unresolved_intent_count'],2);self.assertEqual(report['rejected_intent_count'],1)
        self.assertFalse(report['coverage_complete']);self.assertIn('UNRESOLVED_ORDER_INTENTS',report['warnings'])
        self.assertEqual(report['currency_groups'][0]['observed_gross_value'],100)

    def test_partial_charges_and_returns_are_not_guessed_as_fully_paid_sales(self):
        self.value.update(isPaid=False,chargeStatus='PARTIAL',totalCharged={'amount':'50','currency':'VND'})
        orders.refresh(self.req(),self.order_id)
        self.clone(paid=True,state='RETURNED');self.clone(paid=True,state='CANCELED')
        report=self.overview();g=report['currency_groups'][0]
        self.assertEqual(g['fully_paid_order_gross_value'],0);self.assertEqual(g['partially_charged_order_count'],1)
        self.assertEqual(g['returned_order_count'],1);self.assertEqual(g['observed_native_charged_amount'],250)
        self.assertIn('PAYMENT_OR_RETURN_REQUIRES_REVIEW',report['warnings'])

    def test_conflicting_is_paid_and_charge_status_require_review(self):
        self.value['isPaid']=True;self.value['chargeStatus']='NONE';orders.refresh(self.req(),self.order_id)
        group=self.overview()['currency_groups'][0]
        self.assertEqual(group['fully_paid_order_gross_value'],0);self.assertEqual(group['payment_review_order_count'],1)

    def test_legacy_missing_store_lines_are_null_not_zero(self):
        OrderSellerEntitlement.objects.filter(store=self.store).update(line_snapshot=None,line_snapshot_updated_at=None)
        report=self.seller_report();group=report['currency_groups'][0]
        self.assertIsNone(group['observed_gross_value']);self.assertIsNone(group['line_quantity'])
        self.assertEqual(group['missing_line_snapshot_count'],1);self.assertFalse(report['coverage_complete'])
        self.assertIn('MISSING_CURRENT_STORE_LINES',report['warnings'])
        self.assertEqual(group['fully_paid_order_gross_value'],0)

    def test_missing_paid_lines_make_paid_value_unknown(self):
        self.paid();OrderSellerEntitlement.objects.filter(store=self.store).update(line_snapshot=None,line_snapshot_updated_at=None)
        group=self.seller_report()['currency_groups'][0]
        self.assertIsNone(group['fully_paid_order_gross_value']);self.assertEqual(group['missing_paid_line_snapshot_count'],1)

    def test_store_work_snapshot_is_accepted_only_at_matching_native_version(self):
        entitlement=OrderSellerEntitlement.objects.get(store=self.store);lines=copy.deepcopy(entitlement.line_snapshot)
        entitlement.line_snapshot=None;entitlement.line_snapshot_updated_at=None;entitlement.save()
        row=OrderPlacement.objects.get(pk=self.order_id)
        work=SellerOrderWork.objects.create(entitlement=entitlement,snapshot_digest='x'*64,observed_at=timezone.now(),
            snapshot=dict(native_status=row.snapshot['status'],native_updated_at=row.snapshot['updated_at'],lines=lines))
        self.assertTrue(self.seller_report()['coverage_complete'])
        work.snapshot['native_updated_at']='2000-01-01T00:00:00Z';work.save()
        self.assertFalse(self.seller_report()['coverage_complete'])

    def test_changed_native_mapping_invalidates_only_current_line_facts_not_historical_entitlement(self):
        self.value['lines'][0]['quantity']=1;self.value['updatedAt']=timezone.now().isoformat();orders.refresh(self.req(),self.order_id)
        self.assertEqual(OrderSellerEntitlement.objects.count(),2)
        self.assertIsNone(OrderSellerEntitlement.objects.get(store=self.store).line_snapshot)
        self.assertFalse(self.seller_report()['coverage_complete'])

    def test_old_observations_are_labelled_stale(self):
        old=timezone.now()-timedelta(hours=25);OrderPlacement.objects.filter(pk=self.order_id).update(observed_at=old)
        report=self.overview()
        self.assertEqual(report['currency_groups'][0]['stale_order_count'],1)
        self.assertIn('STALE_NATIVE_OBSERVATIONS',report['warnings']);self.assertEqual(report['observed_from'],old)

    def test_demo_and_sandbox_success_do_not_enter_native_paid_value(self):
        row=OrderPlacement.objects.get(pk=self.order_id)
        SandboxPayment.objects.create(placement=row,user=self.user,client_reference=uuid.uuid4(),digest='x'*64,reference=uuid.uuid4().hex,
            merchant_code='DEMOTEST',amount=100,payment_url='https://sandbox.vnpayment.vn/',status='SUCCEEDED',expires_at=timezone.now()+timedelta(minutes=5))
        report=self.overview()
        self.assertEqual(report['sandbox_succeeded_attempt_count'],1);self.assertEqual(report['currency_groups'][0]['fully_paid_order_gross_value'],0)
        self.assertIsNone(self.seller_report()['sandbox_succeeded_attempt_count'])

    def test_demo_handover_counts_are_scoped_without_becoming_paid_value(self):
        for entitlement in OrderSellerEntitlement.objects.all():
            SellerOrderWork.objects.create(entitlement=entitlement,status='HANDED_OVER',snapshot_digest='x'*64,observed_at=timezone.now(),
                snapshot={'native_updated_at':self.value['updatedAt'],'lines':entitlement.line_snapshot})
        self.assertEqual(self.overview()['demo_handover_count'],2)
        report=self.seller_report();self.assertEqual(report['demo_handover_count'],1)
        self.assertEqual(report['currency_groups'][0]['fully_paid_order_gross_value'],0)

    def test_cancellation_counts_do_not_expose_another_store_inquiry(self):
        cancellations.open_request(self.req(self.second),self.order_id,uuid.uuid4(),parse_datetime(self.value['updatedAt']),
            'OUT_OF_STOCK',kind='SELLER',store_id=self.second_store.pk)
        self.assertEqual(self.overview()['orders_on_cancellation_hold'],1)
        self.assertEqual(self.seller_report()['orders_on_cancellation_hold'],0)
        self.assertEqual(self.overview(self.second,platform=False)['orders_on_cancellation_hold'],1)
        cancellations.open_request(self.req(),self.order_id,uuid.uuid4(),parse_datetime(self.value['updatedAt']),'CHANGED_MIND')
        self.assertEqual(self.seller_report()['orders_on_cancellation_hold'],1)
        self.assertEqual(self.overview()['orders_on_cancellation_hold'],1)

    def test_fractional_amounts_are_summed_without_float_rounding(self):
        for amount in ('0.10','0.20'):
            row=self.clone(currency='USD');row.snapshot['total']['gross']['amount']=amount;row.save()
        group=next(g for g in self.overview()['currency_groups'] if g['currency']=='USD')
        self.assertEqual(str(group['observed_gross_value']),'0.30')

    def test_read_reports_never_call_upstream_or_record_user_activity(self):
        self.provider.side_effect=AssertionError('No upstream call from reporting')
        before=OrderPlacement.objects.get(pk=self.order_id).updated_at
        self.overview();self.seller_report()
        self.assertEqual(OrderPlacement.objects.get(pk=self.order_id).updated_at,before)

    def test_permission_role_active_identity_and_no_arbitrary_store_selector(self):
        self.error(ErrorCode.AUTH_FORBIDDEN,self.overview,self.seller)
        self.admin.user_permissions.clear();self.error(ErrorCode.AUTH_FORBIDDEN,self.overview)
        self.error(ErrorCode.AUTH_FORBIDDEN,self.overview,self.user,platform=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.overview,AnonymousUser())
        self.seller.is_active=False;self.seller.save();self.error(ErrorCode.AUTH_REQUIRED,self.seller_report)

    def test_store_pause_and_suspension_do_not_remove_own_historical_reports(self):
        self.store.is_active=False;self.store.is_suspended=True;self.store.save()
        self.assertEqual(self.seller_report()['order_count'],1)
        self.store.owner=self.other;self.store.save()
        self.error(ErrorCode.NOT_FOUND,self.seller_report)

    def test_scan_limit_rejects_instead_of_silently_truncating(self):
        self.clone();p=copy.deepcopy(settings.POLICY);p['reporting']['max_orders']=1
        with self.settings(POLICY=p):
            self.error(ErrorCode.REPORT_SCAN_LIMIT,self.overview)
            self.error(ErrorCode.REPORT_SCAN_LIMIT,self.seller_report)

    def test_date_bounds_and_policy_validation(self):
        for values in (dict(date_to=self.start),dict(date_from='2026-11-03'),dict(date_to=self.start+timedelta(days=367))):
            self.error(ErrorCode.VALIDATION_INVALID,self.overview,**values)
        for env in ({'POLICY_REPORTING_MAX_ORDERS':'10001'},{'POLICY_REPORTING_TIME_ZONE':'Europe/Unknown'},{'POLICY_REPORTING_MAX_DAYS':'0'}):
            with patch.dict(os.environ,env),self.assertRaises(ImproperlyConfigured):load_policy()
        p=copy.deepcopy(settings.POLICY);p['reporting']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,self.overview)

    def test_invalid_cached_money_is_an_error_not_an_empty_success(self):
        row=OrderPlacement.objects.get(pk=self.order_id);row.snapshot['total']['gross']['amount']='NaN';row.save()
        self.error(ErrorCode.REPORT_DATA_UNAVAILABLE,self.overview)

    def test_order_reporting_policy_preserves_existing_violation_reporting_contract(self):
        result=self.client.post('/graphql/',json.dumps({'query':'{publicConfig{reporting{enabled retentionDays} orderReporting{enabled maxDays maxOrders timeZone}}}'}),content_type='application/json').json()
        self.assertNotIn('errors',result)
        self.assertEqual(result['data']['publicConfig']['reporting']['retentionDays'],180)
        self.assertEqual(result['data']['publicConfig']['orderReporting']['maxDays'],366)

    def test_graphql_aggregate_contract_and_scope_errors(self):
        self.client.force_login(self.admin)
        query='{adminOrderOverview(dateFrom:"2026-11-03",dateTo:"2026-11-06"){scope orderCount settlementVerified currencyGroups{currency observedGrossValue fullyPaidOrderGrossValue} daily{date currencyGroups{orderCount}}}}'
        result=self.client.post('/graphql/',json.dumps({'query':query}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertEqual(result['data']['adminOrderOverview']['currencyGroups'][0]['observedGrossValue'],'100')
        self.client.force_login(self.seller)
        result=self.client.post('/graphql/',json.dumps({'query':query}),content_type='application/json').json()
        self.assertEqual(result['errors'][0]['extensions']['code'],'AUTH_FORBIDDEN')
        query='{myStoreSalesOverview(dateFrom:"2026-11-03",dateTo:"2026-11-06"){scope storeId currencyGroups{observedGrossValue}}}'
        result=self.client.post('/graphql/',json.dumps({'query':query}),content_type='application/json').json()
        self.assertEqual(result['data']['myStoreSalesOverview']['currencyGroups'][0]['observedGrossValue'],'80')


    def test_fuzcake_admin_own_store_reports_remain_scoped_and_profile_bound(self):
        from apps.fuzcake.models import Persona
        from apps.core.errors import DomainError
        self.admin=self.seller
        self.admin.role='ADMIN';self.admin.save(update_fields=['role'])
        Persona.objects.create(index=200,user=self.admin)
        with self.settings(FUZCAKE_ENABLED=True):
            report=reports.overview(self.req(self.admin),self.start,self.end)
            self.assertEqual(report['order_count'],1)
            self.assertEqual(report['store_id'],self.store.pk)
            self.assertEqual(report['currency_groups'][0]['observed_gross_value'],Decimal('80'))
            self.admin.user_permissions.clear()
            with self.assertRaises(DomainError):reports.overview(self.req(self.admin),self.start,self.end,platform=True)
            Persona.objects.create(index=1,user=self.user)
            with self.assertRaises(DomainError):reports.actor(self.req(self.user),False)
        with self.settings(FUZCAKE_ENABLED=False):
            with self.assertRaises(DomainError):reports.overview(self.req(self.admin),self.start,self.end)
        Persona.objects.filter(user=self.admin).delete()
        with self.settings(FUZCAKE_ENABLED=True):
            with self.assertRaises(DomainError):reports.overview(self.req(self.admin),self.start,self.end)
