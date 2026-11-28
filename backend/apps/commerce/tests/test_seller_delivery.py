# SPDX-License-Identifier: AGPL-3.0-only
import copy
from django.test import TestCase
from django.conf import settings
from django.utils import timezone
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError
from apps.commerce.tests.test_orders import OrderFixture
from apps.commerce import seller_delivery as s,orders
from apps.commerce.models import StoreDeliveryOption,CheckoutSellerDelivery


class SellerDeliveryTests(OrderFixture,TestCase):
    def setUp(self):
        super().setUp()
        p=copy.deepcopy(settings.POLICY);p['seller_delivery']['enabled']=True
        self.enterContext(self.settings(POLICY=p))
        self.seller=User.objects.create_user('shipping_seller','shipping@example.test',None,display_name='Seller',role='SELLER')
        self.store=Store.objects.create(owner=self.seller,name='Delivery shop',slug='delivery-shop')
        line=self.row['lines'][0];self.pid=line['variant']['product']['id'];self.vid=line['variant']['id']
        ManagedProduct.objects.create(store=self.store,saleor_id=self.pid,variant_id=self.vid,name='Card',sku='DELIVERY',slug='delivery',price=100,product_type_id='pt',sync_status='READY',desired_published=True,created_by=self.seller,updated_by=self.seller)
        self.input=dict(name='GHN recipient pays',carrier_code='GHN',fee_payer='RECIPIENT',instructions='Recipient pays actual carrier fees separately.',active=True)
        s.save(self.req(self.seller),'ghn',self.input,0)
        self.option=StoreDeliveryOption.objects.get()

    def test_buyer_selects_only_published_option_and_order_keeps_snapshot(self):
        data=s.choices(self.req());self.assertFalse(data['complete']);self.assertEqual(data['groups'][0]['options'][0]['fee_payer'],'RECIPIENT')
        with self.assertRaises(DomainError):self.place()
        s.select(self.req(),self.option.pk,1)
        self.assertTrue(s.choices(self.req())['complete'])
        placed=self.place();snapshot=s.order_choices(self.req(),placed['id'])
        self.assertEqual(snapshot[0]['carrier_code'],'GHN')
        self.assertEqual(snapshot[0]['fee_payer'],'RECIPIENT')
        s.save(self.req(self.seller),'ghn',{**self.input,'instructions':'Changed terms'},1)
        self.assertEqual(s.order_choices(self.req(),placed['id'])[0]['instructions'],self.input['instructions'])
        with self.assertRaises(DomainError):s.order_choices(self.req(self.other),placed['id'])

    def test_revision_cart_and_address_changes_invalidate_acceptance(self):
        s.select(self.req(),self.option.pk,1)
        self.row['shippingAddress']['streetAddress1']='Different Street'
        self.assertFalse(s.choices(self.req())['complete'])
        s.select(self.req(),self.option.pk,1)
        s.save(self.req(self.seller),'ghn',{**self.input,'name':'New name'},1)
        self.assertFalse(s.choices(self.req())['complete'])
        with self.assertRaises(DomainError):s.select(self.req(),self.option.pk,1)

    def test_buyer_cannot_publish_and_cannot_select_foreign_store_option(self):
        with self.assertRaises(DomainError):s.save(self.req(),'bad',self.input,0)
        other=Store.objects.create(owner=self.other,name='Foreign',slug='foreign')
        option=StoreDeliveryOption.objects.create(store=other,code='foreign',**self.input)
        with self.assertRaises(DomainError):s.select(self.req(),option.pk,1)

    def test_unknown_carrier_is_rejected_and_native_totals_never_include_external_fee(self):
        with self.assertRaises(DomainError):s.save(self.req(self.seller),'phish',{**self.input,'carrier_code':'https://attacker.test'},0)
        s.select(self.req(),self.option.pk,1)
        selected=CheckoutSellerDelivery.objects.get()
        self.assertNotIn('shippingAddress',selected.snapshot)
        self.assertEqual(self.row['totalPrice']['gross']['amount'],'100')
        self.assertIsNone(s.tracking_url('Unrecognized carrier'))


    def test_fuzcake_registry_reads_seeded_options_and_filters_retired_checkout_choices(self):
        with self.settings(FUZCAKE_ENABLED=True):
            self.assertEqual(set(s.available_carriers()), {'FUZCAKE_DELIVERY','SWEETLEMON_DELIVERY','ULTRAFAZT_DELIVERY'})
            import json
            response=self.client.post('/graphql/',data=json.dumps({'query':'{ officialDeliveryCarriers }'}),content_type='application/json')
            self.assertNotIn('errors',response.json())
            self.assertEqual({row['code'] for row in response.json()['data']['officialDeliveryCarriers']},set(s.available_carriers()))
            for code in s.available_carriers():
                s.save(self.req(self.seller),code.lower().replace('_','-'),{**self.input,'name':s.available_carriers()[code]['name'],'carrier_code':code},0)
            own=s.mine(self.req(self.seller))
            self.assertEqual(len(own['items']),4)
            self.assertEqual(len(s.choices(self.req())['groups'][0]['options']),3)
            self.assertTrue(all(item['carrier']['tracking_url'] is None for item in s.choices(self.req())['groups'][0]['options']))
            with self.assertRaises(DomainError):s.select(self.req(),self.option.pk,1)
            with self.assertRaises(DomainError):s.save(self.req(self.seller),'another-ghn',self.input,0)
            s.save(self.req(self.seller),'ghn',{**self.input,'active':False},1)
            self.option.refresh_from_db();self.assertFalse(self.option.active)

    def test_historical_terms_and_tracking_do_not_change_when_profile_switches(self):
        s.select(self.req(),self.option.pk,1)
        placed=self.place();before=s.order_choices(self.req(),placed['id'])
        with self.settings(FUZCAKE_ENABLED=True):
            self.assertEqual(s.order_choices(self.req(),placed['id']),before)
            self.assertEqual(s.normalize_carrier('SweetLemon Delivery'),'SWEETLEMON_DELIVERY')
            self.assertIsNone(s.tracking_url('SweetLemon Delivery'))
            self.assertIsNone(s.tracking_url(None))
            self.assertIn('ghn.vn',s.tracking_url('GHN'))
        unknown=StoreDeliveryOption.objects.create(store=self.store,code='retired',**{**self.input,'carrier_code':'RETIRED_CARRIER'})
        self.assertEqual(s.project(unknown)['carrier']['name'],'Unavailable delivery service')
        self.assertIsNone(s.project(unknown)['carrier']['tracking_url'])
