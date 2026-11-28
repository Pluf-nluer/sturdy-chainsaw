# SPDX-License-Identifier: AGPL-3.0-only
import copy
import re
import uuid
from pathlib import Path
from unittest.mock import patch
from django.contrib.auth.models import AnonymousUser, Permission
from django.test import TestCase
from apps.accounts.models import User
from apps.core.errors import ErrorCode
from apps.commerce import admin_orders as service, orders
from apps.commerce.models import OrderPlacement,OrderSellerEntitlement
from apps.stores.models import Store
from .test_orders import OrderFixture,native_id


class AdminOrderTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.admin=User.objects.create_user('platform_admin','admin@example.test',None,display_name='Platform Admin',role='ADMIN')
        self.permission=Permission.objects.get(content_type__app_label='commerce',codename='manage_platform_orders')
        self.admin.user_permissions.add(self.permission)

    def test_permission_and_role_are_both_required_before_native_or_private_reads(self):
        self.error(ErrorCode.AUTH_REQUIRED,service.summary,self.req(AnonymousUser()))
        self.user.user_permissions.add(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,service.listing,self.req())
        self.admin.user_permissions.clear()
        self.error(ErrorCode.AUTH_FORBIDDEN,service.summary,self.req(self.admin))
        self.assertEqual(self.calls,[])

    def test_admin_lists_all_customer_orders_filters_and_reads_only_local_state(self):
        first=self.place();original=OrderPlacement.objects.get(pk=first['id'])
        snap=copy.deepcopy(original.snapshot);snap['number']='402'
        OrderPlacement.objects.create(user=self.other,client_reference=uuid.uuid4(),digest='b'*64,checkout_id=native_id(),
            checkout_token=uuid.uuid4(),channel_slug=original.channel_slug,state='REJECTED',expected_total=200,currency='VND',terms_snapshot={})
        seller=User.objects.create_user('admin_order_seller','seller-admin-test@example.test',None,display_name='Historic Seller',role='SELLER')
        store=Store.objects.create(owner=seller,name='Atlas Cards',slug='admin-atlas')
        OrderSellerEntitlement.objects.create(placement=original,store=store,seller=seller,quantity=2)
        before=len(self.calls)
        result=service.listing(self.req(self.admin),first=1)
        self.assertTrue(result['has_next_page'])
        self.assertEqual(len(service.listing(self.req(self.admin),before_id=result['end_id'])['items']),1)
        self.assertEqual(service.summary(self.req(self.admin))['total'],2)
        self.assertEqual(len(service.listing(self.req(self.admin),search='Atlas')['items']),1)
        self.assertEqual(len(service.listing(self.req(self.admin),state='REJECTED')['items']),1)
        detail=service.detail(self.req(self.admin),original.pk)
        self.assertEqual(detail['sellers'][0]['seller_name'],'Historic Seller')
        self.assertEqual(detail['order']['email'],self.user.email)
        self.assertNotIn(self.checkout_id,str(detail));self.assertNotIn(original.native_order_id,str(detail))
        self.assertEqual(len(self.calls),before)
        self.error(ErrorCode.NOT_FOUND,orders.get_order,self.req(self.admin),original.pk)
        self.error(ErrorCode.VALIDATION_INVALID,service.listing,self.req(self.admin),first=999)

    def test_admin_reconciles_an_existing_intent_without_second_native_create(self):
        self.fail_after=True;values=self.values();first=orders.place(self.req(),**values)
        self.assertEqual(first['status'],'UNKNOWN')
        result=service.refresh(self.req(self.admin),first['id'])
        self.assertEqual(result['state'],'CREATED');self.assertEqual(self.create_count,1)
        self.assertIsNotNone(result['order'])

    def test_empty_pending_lookup_stays_pending_and_network_error_keeps_record(self):
        self.fail_before=True;first=self.place()
        result=service.refresh(self.req(self.admin),first['id'])
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(self.create_count,1)
        self.assertEqual(OrderPlacement.objects.count(),1)
        with patch('apps.commerce.order_client.query',side_effect=orders.DomainError(ErrorCode.PROVIDER_UNAVAILABLE)):
            self.error(ErrorCode.PROVIDER_UNAVAILABLE,service.refresh,self.req(self.admin),first['id'])
        self.assertEqual(OrderPlacement.objects.get().state,'UNKNOWN')

    def test_revoked_admin_role_is_rechecked_after_native_read(self):
        first=self.place();original=self.provider.side_effect
        def provider(document,variables):
            result=original(document,variables)
            if document==orders.READ:
                self.admin.role='CUSTOMER';self.admin.save()
            return result
        self.provider.side_effect=provider
        self.error(ErrorCode.AUTH_FORBIDDEN,service.refresh,self.req(self.admin),first['id'])
        self.assertEqual(self.create_count,1)

    def test_generated_admin_detail_and_refresh_return_money_and_cancellation_default_limit_works(self):
        first=self.place();self.client.force_login(self.admin)
        root=Path(__file__).resolve().parents[4]/'frontend-builtin/src/api/operations'
        for operation in ('adminPlatformOrder','adminRefreshPlatformOrder'):
            document=re.search(r'GraphQL \*/ `([\s\S]*?)`',(root/f'{operation}.js').read_text()).group(1)
            response=self.client.post('/graphql/',{'query':document,'variables':{'id':str(first['id'])}},content_type='application/json')
            self.assertEqual(response.status_code,200,response.content)
            body=response.json();self.assertNotIn('errors',body)
            result=body['data'][operation]
            if operation=='adminRefreshPlatformOrder':
                self.assertTrue(result['ok']);result=result['order']
            self.assertEqual(result['order']['lines'][0]['unitPrice']['gross']['currency'],'VND')
        self.admin.user_permissions.add(Permission.objects.get(content_type__app_label='commerce',codename='manage_order_cancellations'))
        document=re.search(r'GraphQL \*/ `([\s\S]*?)`',(root/'adminOrderCancellations.js').read_text()).group(1)
        response=self.client.post('/graphql/',{'query':document,'variables':{}},content_type='application/json')
        self.assertNotIn('errors',response.json())
        self.assertEqual(response.json()['data']['adminOrderCancellations']['items'],[])
