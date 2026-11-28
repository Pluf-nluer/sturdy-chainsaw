# SPDX-License-Identifier: AGPL-3.0-only
"""Actual operator ledgers and seller preparation, without native financial or carrier claims."""
import copy
import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TransactionTestCase
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.core.errors import ErrorCode
from apps.commerce import demo_shipping as demo, seller_orders as s, cancellations as c
from apps.commerce.models import DemoShipment, DemoShipmentEvent, OrderPlacement, OrderReceiptConfirmation, SellerOrderWork, SellerOrderWorkEvent, OrderSellerEntitlement
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from .test_orders import OrderFixture
from . import test_seller_orders as seller_fixture


class CommerceProvenanceMigrationTests(OrderFixture,TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.seller=User.objects.create_user('work_seller','seller@example.test',None,display_name='Seller',role='SELLER')
        self.second_seller=User.objects.create_user('work_second','second@example.test',None,display_name='Second Seller',role='SELLER')
        self.admin=User.objects.create_user('work_admin','admin@example.test',None,display_name='Admin',role='ADMIN')
        self.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='commerce',codename__in=['manage_demo_shipments','manage_order_cancellations']))
        self.store=Store.objects.create(owner=self.seller,name='First Store',slug='work-first')
        self.second_store=Store.objects.create(owner=self.second_seller,name='Second Store',slug='work-second')
        for store,product,variant,sku in ((self.store,'p1','v1','FIRST-SKU'),(self.second_store,'p2','v2','SECOND-SKU')):
            ManagedProduct.objects.create(store=store,saleor_id=product,variant_id=variant,name='Card',slug='work-'+product,sku=sku,price=100,
                product_type_id='type',desired_published=True,sync_status='READY',created_by=store.owner,updated_by=store.owner)
        line=copy.deepcopy(self.row['lines'][0]);line['variant'].update(id='v2',sku='SECOND-SKU');line['variant']['product'].update(id='p2',name='Second Store Card',slug='second-card')
        self.row['lines'].append(line)
        self.order_id=self.place()['id'];self.value=self.native_orders[self.checkout_id]
        self.entitlement=OrderSellerEntitlement.objects.get(store=self.store)
        self.second_entitlement=OrderSellerEntitlement.objects.get(store=self.second_store)
        p=copy.deepcopy(settings.POLICY);p['demo_shipping']['enabled']=True
        self.enterContext(self.settings(POLICY=p))

        settings.POLICY['manual_operations']['enabled']=True

    def native_order(self,checkout_id):
        row=super().native_order(checkout_id)
        row['lines'][0].update(variant={'id':'v1','product':{'id':'p1'}},productSku='FIRST-SKU',productName='First Store Card')
        other=copy.deepcopy(row['lines'][0]);other.update(variant={'id':'v2','product':{'id':'p2'}},productSku='SECOND-SKU',productName='Private Other Store Card')
        row['lines'].append(other)
        return row

    def test_upgrade_preserves_legacy_work_shipment_and_event(self):
        work=s.refresh(self.req(self.seller),self.entitlement.pk)
        shipment,_=demo.create(self.req(self.admin),self.order_id,uuid.uuid4(),'Demo Carrier')
        snapshot=SellerOrderWork.objects.get().snapshot_digest;event=DemoShipmentEvent.objects.get().digest
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('commerce','0008_alter_orderplacement_options_and_more')])
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(SellerOrderWork.objects.get().mode,'DEMO');self.assertEqual(SellerOrderWork.objects.get().snapshot_digest,snapshot)
            self.assertEqual(DemoShipment.objects.get().mode,'DEMO');self.assertIsNone(DemoShipment.objects.get().evidence_reference)
            self.assertEqual(DemoShipmentEvent.objects.get().digest,event);self.assertIsNone(DemoShipmentEvent.objects.get().evidence_reference)
        finally:MigrationExecutor(connection).migrate(latest)
