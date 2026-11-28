# SPDX-License-Identifier: AGPL-3.0-only
"""Published package validity, exact estimates, admin permissions and audit rollback."""
import copy
import os
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy
from .models import ServicePackage, PackageRevision
from . import services as s


class GradingGuideTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('guide_admin', 'guide-admin@example.test', None, display_name='Guide Admin', role='ADMIN')
        cls.admin.user_permissions.add(Permission.objects.get(content_type__app_label='grading', codename='manage_service_packages'))
        cls.other = User.objects.create_user('guide_other', 'guide-other@example.test', None, display_name='Other Admin', role='ADMIN', is_staff=True)
        cls.buyer = User.objects.create_user('guide_buyer', 'guide-buyer@example.test', None, display_name='Guide Buyer')

    def req(self, user=None):
        return SimpleNamespace(user=user or self.admin)

    def values(self, **changes):
        now = timezone.now()
        result = dict(organization='Example Grader', name='Standard', description='', currency='USD',
            fee_per_card='12.30', handling_fee='1.10', minimum_cards=1, maximum_declared_value=None,
            business_days_min=10, business_days_max=20, timeline_note='Receipt, grading, return preparation. Days start at grader receipt.',
            delay_notice='', included_fees='Grading and platform handling only.', excluded_fees='Shipping, insurance, taxes and surcharges.',
            source_note='Fictional operator-entered test fees.', valid_from=now-timedelta(days=1), valid_until=now+timedelta(days=20), published=True)
        result.update(changes)
        return result

    def create(self, code='example-standard', **changes):
        return s.save(self.req(), code, 0, self.values(**changes))[0]

    def error(self, error_code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, error_code)
        return caught.exception

    def policy(self, **values):
        result = copy.deepcopy(settings.POLICY)
        result['grading_guide'].update(values)
        return self.settings(POLICY=result)

    def test_create_revise_and_noop_audits(self):
        initial = self.values()
        row, changed = s.save(self.req(), 'standard', 0, initial)
        self.assertTrue(changed)
        self.assertEqual(row['revision'], 1)
        self.assertFalse(s.save(self.req(), 'standard', 1, initial)[1])
        initial['fee_per_card'] = '15.50'
        row, changed = s.save(self.req(), 'standard', 1, initial)
        self.assertTrue(changed)
        self.assertEqual(row['revision'], 2)
        self.assertEqual(PackageRevision.objects.count(), 2)
        history = s.history(self.req(), 'standard')['items']
        self.assertEqual(history[0]['snapshot']['fee_per_card'], '15.50')
        self.assertEqual(history[1]['snapshot']['fee_per_card'], '12.30')
        self.assertEqual(history[0]['actor_id'], self.admin.pk)
        self.assertNotIn('actor_id', s.detail('standard'))

    def test_stale_and_duplicate_code_conflicts(self):
        row = self.create()
        for rev in (0,2):
            self.error(ErrorCode.CONFLICT, s.save, self.req(), row['code'], rev, self.values())
        self.error(ErrorCode.CONFLICT, s.save, self.req(), 'missing', 1, self.values())
        self.assertEqual(PackageRevision.objects.count(), 1)

    def test_permission_requires_role_and_permission_and_current_active(self):
        for user in (self.buyer,self.other,AnonymousUser()):
            expected = ErrorCode.AUTH_REQUIRED if isinstance(user,AnonymousUser) else ErrorCode.AUTH_FORBIDDEN
            self.error(expected, s.save, self.req(user), 'test', 0, self.values())
            self.error(expected, s.admin_packages, self.req(user))
        self.buyer.user_permissions.add(Permission.objects.get(content_type__app_label='grading', codename='manage_service_packages'))
        self.error(ErrorCode.AUTH_FORBIDDEN, s.save, self.req(self.buyer), 'test', 0, self.values())
        User.objects.filter(pk=self.admin.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_FORBIDDEN, s.save, self.req(), 'test', 0, self.values())

    def test_hidden_expired_future_not_disclosed(self):
        now = timezone.now()
        self.create('visible')
        self.create('draft', published=False)
        self.create('expired', valid_from=now-timedelta(days=10), valid_until=now)
        self.create('future', valid_from=now+timedelta(days=1), valid_until=now+timedelta(days=10))
        self.assertEqual([p['code'] for p in s.packages()['items']], ['visible'])
        for name in ('draft','expired','future','unknown'):
            self.error(ErrorCode.NOT_FOUND, s.detail, name)
            self.error(ErrorCode.NOT_FOUND, s.compare, ['visible',name], 2)
        self.assertEqual(len(s.admin_packages(self.req())['items']), 4)

    def test_exact_validity_boundaries_and_automatic_expiry(self):
        now = timezone.now()
        self.create('bounded', valid_from=now, valid_until=now+timedelta(days=1))
        with patch.object(s.timezone, 'now', return_value=now):
            self.assertEqual(s.detail('bounded')['code'], 'bounded')
        with patch.object(s.timezone, 'now', return_value=now+timedelta(days=1)):
            self.error(ErrorCode.NOT_FOUND, s.detail, 'bounded')
        self.assertTrue(ServicePackage.objects.get().published)

    def test_same_currency_comparison_is_exact_and_ordered(self):
        self.create('first')
        self.create('second', fee_per_card='10.10', handling_fee='0.20')
        result = s.compare(['second','first'], 3)
        self.assertEqual([i['package']['code'] for i in result['items']], ['second','first'])
        self.assertEqual(result['items'][0]['listed_fee_total']['amount'], Decimal('30.50'))
        self.assertEqual(result['items'][1]['listed_fee_total']['amount'], Decimal('38.00'))
        self.assertTrue(all(i['eligible'] for i in result['items']))
        self.assertEqual(result['cards'],3)

    def test_mixed_currency_does_not_convert(self):
        self.create('usd')
        self.create('vnd', currency='VND', fee_per_card='100000', handling_fee='20000')
        self.error(ErrorCode.GRADING_CURRENCY_MISMATCH, s.compare, ['usd','vnd'], 1)

    def test_eligibility_limits_do_not_return_a_misleading_total(self):
        self.create('minimum', minimum_cards=5)
        self.create('cap', maximum_declared_value='100.00')
        result = s.compare(['minimum','cap'], 2)
        self.assertEqual(result['items'][0]['eligibility_issues'], ['MINIMUM_CARDS'])
        self.assertEqual(result['items'][1]['eligibility_issues'], ['DECLARED_VALUE_REQUIRED'])
        self.assertTrue(all(i['listed_fee_total'] is None for i in result['items']))
        result = s.compare(['minimum','cap'], 5, '101')
        self.assertTrue(result['items'][0]['eligible'])
        self.assertEqual(result['items'][1]['eligibility_issues'], ['DECLARED_VALUE_EXCEEDED'])
        self.assertTrue(s.compare(['minimum','cap'],5,'100')['items'][1]['eligible'])

    def test_query_does_not_modify_packages_or_audit(self):
        self.create('first')
        self.create('second')
        before = list(ServicePackage.objects.values())
        with patch('apps.catalog.schema.saleor_query', side_effect=AssertionError('Unexpected Saleor request')):
            s.packages(); s.detail('first'); s.compare(['first','second'],3)
        self.assertEqual(list(ServicePackage.objects.values()),before)
        self.assertEqual(PackageRevision.objects.count(),2)
        # This TestCase allows no activity alias: hidden activity DB access would fail.

    def test_feature_gate_all_paths(self):
        self.create('first')
        self.create('second')
        with self.policy(enabled=False):
            for operation,args in ((s.packages,()),(s.detail,('first',)),(s.compare,(['first','second'],1)),
                                   (s.admin_packages,(self.req(),)),(s.history,(self.req(),'first')),
                                   (s.save,(self.req(),'new',0,self.values()))):
                self.error(ErrorCode.FEATURE_DISABLED, operation, *args)

    def test_currency_policy_hides_previously_published_units(self):
        self.create('usd')
        self.create('vnd', currency='VND', fee_per_card='100000', handling_fee='0')
        with self.policy(currencies='VND'):
            self.assertEqual([p['code'] for p in s.packages()['items']], ['vnd'])
            self.error(ErrorCode.NOT_FOUND,s.detail,'usd')
            self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'new',0,self.values())
            self.assertEqual(len(s.admin_packages(self.req())['items']),2)

    def test_numeric_validation_avoids_rounding_and_nonfinite_values(self):
        for value in ('NaN','Infinity','1e2','-1','0.001','1000000000000','12,30',True,0.1):
            self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'invalid',0,self.values(fee_per_card=value))
        self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'invalid',0,self.values(currency='VND',fee_per_card='1.01'))
        for key,value in (('minimum_cards',0),('minimum_cards',101),('business_days_min',0),('business_days_max',9),('business_days_max',731),('published',None)):
            self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'invalid',0,self.values(**{key:value}))
        self.assertEqual(ServicePackage.objects.count(),0)

    def test_input_dates_text_and_codes(self):
        now = timezone.now()
        for key,value in (('valid_from',now.replace(tzinfo=None)),('valid_until',now-timedelta(days=2)),('valid_until',now+timedelta(days=100)),
                          ('name',''),('description',None),('source_note','\x00'),('delay_notice','\ud800'),('name','x'*121),('timeline_note','')):
            self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'invalid',0,self.values(**{key:value}))
        for code in ('CAPS','with spaces','x'*65,'../path'):
            self.error(ErrorCode.VALIDATION_INVALID,s.detail,code)
        self.error(ErrorCode.VALIDATION_INVALID,s.save,self.req(),'invalid',-1,self.values())
        self.create('nfc', name='Cafe\u0301')
        self.assertEqual(s.detail('nfc')['name'],'Café')

    def test_compare_input_validation(self):
        self.create('first'); self.create('second')
        for codes,cards in ((['first'],1),(['first','first'],1),(['first','second']*3,1),(['first','second'],0),(['first','second'],101)):
            self.error(ErrorCode.VALIDATION_INVALID,s.compare,codes,cards)
        self.error(ErrorCode.VALIDATION_INVALID,s.compare,['first','second'],1,'NaN')

    def test_pages_filters_and_history_are_bounded(self):
        for index in range(3):
            self.create(f'package-{index}',organization='Example Grader' if index<2 else 'Other Grader')
        first=s.packages(first=2)
        self.assertTrue(first['has_next_page'])
        tail=s.packages(first=2,before_id=first['end_id'])
        self.assertFalse(tail['has_next_page'])
        self.assertEqual(tail['items'][0]['code'],'package-0')
        self.assertEqual(len(s.packages(organization='example grader',unit='USD')['items']),2)
        self.error(ErrorCode.VALIDATION_INVALID,s.packages,first=21)
        self.error(ErrorCode.VALIDATION_INVALID,s.packages,before_id='-1')
        self.error(ErrorCode.AUTH_FORBIDDEN,s.history,self.req(self.buyer),'package-0')
        self.error(ErrorCode.NOT_FOUND,s.history,self.req(),'unknown')

    def test_audit_failure_rolls_back_create_and_update(self):
        with patch.object(PackageRevision.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError): self.create()
        self.assertEqual(ServicePackage.objects.count(),0)
        row=self.create()
        with patch.object(PackageRevision.objects,'create',side_effect=RuntimeError('Audit failed')):
            with self.assertRaises(RuntimeError):
                s.save(self.req(),row['code'],1,self.values(fee_per_card='99'))
        self.assertEqual(ServicePackage.objects.get().fee_per_card,Decimal('12.30'))
        self.assertEqual(ServicePackage.objects.get().revision,1)
        self.assertEqual(PackageRevision.objects.count(),1)

    def test_unique_race_maps_conflict(self):
        with patch.object(ServicePackage.objects,'create',side_effect=IntegrityError('Duplicate')):
            self.error(ErrorCode.CONFLICT,s.save,self.req(),'new',0,self.values())
        self.assertEqual(PackageRevision.objects.count(),0)

    def test_database_constraints(self):
        self.create()
        for update in (dict(fee_per_card=-1),dict(handling_fee=-1),dict(maximum_declared_value=-1),dict(minimum_cards=0),dict(business_days_max=1),dict(valid_until=timezone.now()-timedelta(days=2))):
            with self.subTest(update=update),self.assertRaises(IntegrityError),transaction.atomic():
                ServicePackage.objects.update(**update)
        row=ServicePackage.objects.get()
        with self.assertRaises(IntegrityError),transaction.atomic():
            PackageRevision.objects.create(package=row,actor=self.admin,revision=1,snapshot={})

    def test_policy_bounds(self):
        for key,value in (('ENABLED','maybe'),('TEXT_MAX_LENGTH','3001'),('PAGE_SIZE','101'),('MAX_COMPARE','1'),('MAX_COMPARE','11'),('MAX_CARDS','1001'),('MAX_VALIDITY_DAYS','366'),('CURRENCIES','USD,GBP'),('CURRENCIES','USD,USD'),('CURRENCIES','')):
            with self.subTest(key=key),patch.dict(os.environ,{'POLICY_GRADING_GUIDE_'+key:value}):
                with self.assertRaises(ImproperlyConfigured):load_policy()

    def api(self,query,variables=None):
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def test_graphql_admin_input_defaults_public_comparison_and_permissions(self):
        self.client.force_login(self.admin)
        values=self.values()
        values={s.field_name(k):(v.isoformat() if hasattr(v,'isoformat') else v) for k,v in values.items()}
        for key in ('description','minimumCards','maximumDeclaredValue','delayNotice','published'): values.pop(key)
        mutation='mutation($code:String!,$rev:Int!,$input:GradingPackageInput!){saveGradingPackage(code:$code,expectedRevision:$rev,input:$input){ok changed package{code revision published} errors{code field}}}'
        result=self.api(mutation,{'code':'graphql','rev':0,'input':values})
        self.assertNotIn('errors',result)
        payload=result['data']['saveGradingPackage']
        self.assertTrue(payload['ok'],payload)
        self.assertFalse(payload['package']['published'])
        values['published']=True
        result=self.api(mutation,{'code':'graphql','rev':1,'input':values})
        self.assertTrue(result['data']['saveGradingPackage']['ok'])
        self.create('other')
        self.client.logout()
        result=self.api('{compareGradingPackages(codes:["graphql","other"],cards:3){currency items{eligible listedFeeTotal{amount currency} package{code timelineNote}}}}')
        self.assertNotIn('errors',result)
        self.assertEqual(result['data']['compareGradingPackages']['items'][0]['listedFeeTotal']['amount'],'38.00')
        result=self.api('{adminGradingPackages{items{code}}}')
        self.assertEqual(result['errors'][0]['extensions']['code'],'AUTH_REQUIRED')
        result=self.api('{publicConfig{gradingGuide{enabled currencies maxCompare}}}')
        self.assertEqual(result['data']['publicConfig']['gradingGuide']['currencies'],['VND','USD','EUR'])
        self.client.force_login(self.buyer)
        result=self.api(mutation,{'code':'other','rev':1,'input':values})
        self.assertEqual(result['data']['saveGradingPackage']['errors'][0]['code'],'AUTH_FORBIDDEN')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.admin)
        self.assertEqual(csrf.post('/graphql/',{'query':mutation},content_type='application/json').status_code,403)
