# SPDX-License-Identifier: AGPL-3.0-only
"""Public projections expose status only; unknown availability never becomes zero."""
from unittest.mock import patch
from django.test import TestCase
from apps.catalog.schema import Product, normalize_product, Variant
from apps.catalog.management import validate_values
from apps.core.errors import DomainError


class StockVisibilityTests(TestCase):
    def test_only_three_statuses_and_unknown_is_not_out_of_stock(self):
        for values,expected in (([0],'OUT_OF_STOCK'),([1],'LOW_STOCK'),([10],'LOW_STOCK'),([11],'IN_STOCK'),([None],None),([],None),([5,7],'IN_STOCK')):
            with self.subTest(values=values):
                self.assertEqual(Product.resolve_availability({'id':'native-1','_available_quantities':values},None),expected)

    def test_raw_quantities_do_not_escape_the_variant_projection(self):
        raw={'id':'native-1','variants':[{'id':'v1','name':'English','sku':'A','quantityAvailable':3}]}
        value=normalize_product(raw)
        self.assertNotIn('quantityAvailable',value['variants'][0])
        self.assertNotIn('quantity_available',Variant._meta.fields)
        self.assertEqual(Product.resolve_availability(value,None),'LOW_STOCK')

    def test_threshold_validation_and_reset(self):
        validate_values({'low_stock_threshold':None})
        validate_values({'low_stock_threshold':25})
        for value in (0,-1,True,'10',1000001):
            with self.subTest(value=value),self.assertRaises(DomainError):
                validate_values({'low_stock_threshold':value})

    def test_malformed_native_variants_are_not_converted_to_an_empty_catalog(self):
        for value in ({},'',False,[None]):
            with self.subTest(value=value),self.assertRaises(DomainError):
                normalize_product({'id':'native-1','variants':value})
        value=normalize_product({'id':'native-1','variants':None})
        self.assertIsNone(value['variants'])
        self.assertIsNone(Product.resolve_availability(value,None))

    def test_admin_seller_workspace_is_separate_from_platform_catalog(self):
        from types import SimpleNamespace
        from apps.accounts.models import User
        from apps.stores.models import Store
        from apps.catalog.models import ManagedProduct
        from apps.core.schema import schema
        admin=User.objects.create_user('shop_admin','admin-shop@example.test',None,display_name='Admin',role='ADMIN',is_superuser=True,is_staff=True)
        seller=User.objects.create_user('shop_seller','seller-shop@example.test',None,display_name='Seller',role='SELLER')
        for index,owner in enumerate((admin,seller)):
            store=Store.objects.create(owner=owner,name='Store '+str(index),slug='owned-'+str(index))
            ManagedProduct.objects.create(store=store,name='Product '+str(index),slug='owned-product-'+str(index),sku='OWNED-'+str(index),price=100,product_type_id='type',created_by=owner,updated_by=owner)
        result=schema.execute('{myManagedProducts{name} managedProducts{name}}',context_value=SimpleNamespace(user=admin))
        self.assertIsNone(result.errors)
        self.assertEqual(result.data['myManagedProducts'],[{'name':'Product 0'}])
        self.assertEqual({r['name'] for r in result.data['managedProducts']},{'Product 0','Product 1'})
