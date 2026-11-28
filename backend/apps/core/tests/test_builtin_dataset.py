# SPDX-License-Identifier: AGPL-3.0-only
"""Active deployment identities, seller ownership, explicit confirmation and safe retries."""
import io
import os
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from apps.accounts.models import User, Address
from apps.accounts.backends import LocalAwareBackend
from apps.catalog.models import ManagedProduct
from apps.catalog.management import scoped_product
from apps.stores.models import Store
from apps.core import builtin_dataset as data

ENV={'BUILTIN_ADMIN_USERNAME':'demo_admin','BUILTIN_ADMIN_EMAIL':'demo_admin@example.test',
     'BUILTIN_ADMIN_DISPLAY_NAME':'Sample Administrator','BUILTIN_ADMIN_PASSWORD':'Admin-Secure-Password-1234',
     'BUILTIN_CUSTOMER_PASSWORD':'Buyer-Secure-Password-1234','BUILTIN_SELLER_PASSWORD':'Seller-Secure-Password-1234'}


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    FUZZY_PANCAKE_ENVIRONMENT='production',DEBUG=False,NGROK_ENDPOINT='https://public.example.test')
class ActiveDatasetTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,ENV))
        policy=deepcopy(settings.POLICY);policy['demo']['count']=100
        policy['accounts']['registration'].update(email_verification_required=False,phone_verification_required=False)
        self.enterContext(self.settings(POLICY=policy))
        self.importer=MagicMock();self.importer.prepare.return_value=('channel','type',{f'cxtra-demo-series-{i}':f'category-{i}' for i in range(1,6)})
        self.importer.import_record.side_effect=lambda record,*args:{'id':'native-'+record['sku'],'variant_id':'variant-'+record['sku']}
        self.importer.request.side_effect=lambda q,v:{'product':{'id':v['id'],'variants':[{'id':v['id'].replace('native-','variant-'),'sku':v['id'].removeprefix('native-')}]}}
        self.enterContext(patch.object(data,'SaleorSeeder',return_value=self.importer))
        self.order_app=self.enterContext(patch.object(data.order_client,'query',return_value={'app':{'id':'order-app','isActive':True,'permissions':[{'code':c} for c in ('HANDLE_CHECKOUTS','MANAGE_ORDERS','MANAGE_CHANNELS')]}}))
        self.output=io.StringIO();self.errors=io.StringIO()

    def run_seed(self,**options):
        return call_command('seed_builtin_dataset',yes=True,stdout=self.output,stderr=self.errors,**options)

    def test_one_command_creates_exact_counts_and_twenty_products_per_seller(self):
        self.run_seed()
        self.assertEqual(User.objects.filter(role='CUSTOMER').count(),20)
        self.assertEqual(User.objects.filter(role='SELLER').count(),5)
        self.assertEqual(User.objects.filter(role='ADMIN').count(),1)
        self.assertEqual(Store.objects.count(),5);self.assertEqual(ManagedProduct.objects.count(),100)
        for store in Store.objects.all():self.assertEqual(ManagedProduct.objects.filter(store=store).count(),20)
        self.assertEqual(self.importer.import_record.call_count,100)
        self.assertEqual(self.importer.image.call_count,5)
        self.assertFalse(User.objects.filter(is_local_admin=True).exists())
        self.assertFalse(User.objects.filter(email_verified=True).exists())
        self.assertFalse(User.objects.filter(privacy_accepted_at__isnull=False).exists())
        for secret in ENV.values():
            if 'Password' in secret:self.assertNotIn(secret,self.output.getvalue()+self.errors.getvalue())

    def test_addresses_fill_empty_books_and_preserve_existing_custom_entries(self):
        self.run_seed()
        self.assertEqual(Address.objects.count(), 26)
        self.assertEqual(Address.objects.filter(is_default=True).count(), 26)
        first=Address.objects.order_by('id').first()
        first.street_line1='Edited street';first.save()
        other=Address.objects.order_by('id').last();other.delete()
        self.run_seed()
        first.refresh_from_db()
        self.assertEqual(first.street_line1, 'Edited street')
        self.assertEqual(Address.objects.count(), 26)

    def test_normal_seed_admin_and_seller_authenticate_on_deployment_and_tunnel(self):
        self.run_seed()
        for name,key in [('demo_admin','BUILTIN_ADMIN_PASSWORD'),('demo_seller_001','BUILTIN_SELLER_PASSWORD'),('customer_001','BUILTIN_CUSTOMER_PASSWORD')]:
            user=User.objects.get(username=name)
            self.assertTrue(LocalAwareBackend().user_can_authenticate(user))
            self.assertTrue(user.check_password(ENV[key]))
            self.assertFalse(user.is_local_admin)
        answer=self.client.post('/graphql/',data={'query':'mutation($p:String!){login(identifier:"demo_admin",password:$p){ok user{role} errors{code}}}','variables':{'p':ENV['BUILTIN_ADMIN_PASSWORD']}},content_type='application/json').json()
        self.assertTrue(answer['data']['login']['ok']);self.assertEqual(answer['data']['login']['user']['role'],'ADMIN')

    def test_seller_management_is_own_store_only(self):
        self.run_seed();seller=User.objects.get(username='demo_seller_001')
        own=ManagedProduct.objects.filter(store__owner=seller).first();other=ManagedProduct.objects.exclude(store__owner=seller).first()
        self.assertEqual(scoped_product(seller,own.pk).pk,own.pk)
        from apps.core.errors import DomainError
        with self.assertRaises(DomainError):scoped_product(seller,other.pk)
        self.assertFalse(seller.is_staff);self.assertFalse(seller.is_superuser)

    def test_repeat_keeps_credentials_product_edits_and_unrelated_data(self):
        User.objects.create_user('unrelated','unrelated@example.test','Unrelated-Secure-1234',display_name='Unrelated')
        self.run_seed();password=User.objects.get(username='demo_admin').password
        row=ManagedProduct.objects.first();row.price=777;row.desired_published=False;row.save(update_fields=['price','desired_published'])
        self.run_seed()
        self.assertEqual(User.objects.count(),27);self.assertEqual(ManagedProduct.objects.count(),100)
        self.assertEqual(self.importer.import_record.call_count,100)
        self.assertEqual(User.objects.get(username='demo_admin').password,password)
        row.refresh_from_db();self.assertEqual(row.price,777);self.assertFalse(row.desired_published)

    def test_declining_or_missing_confirmation_has_no_side_effects(self):
        for value in ('no',''):
            with patch('builtins.input',return_value=value),self.assertRaises(CommandError):
                call_command('seed_builtin_dataset',stdout=self.output,stderr=self.errors)
        with patch('builtins.input',side_effect=EOFError),self.assertRaises(CommandError):call_command('seed_builtin_dataset',stdout=self.output,stderr=self.errors)
        self.assertFalse(User.objects.exists());self.importer.check.assert_not_called();self.order_app.assert_not_called()

    def test_explicit_interactive_confirmation_can_create_data(self):
        with patch('builtins.input',return_value=data.CONFIRMATION):call_command('seed_builtin_dataset',stdout=self.output,stderr=self.errors)
        self.assertEqual(User.objects.count(),26)

    def test_collision_never_promotes_reactivates_or_resets_existing_account(self):
        old=User.objects.create_user('customer_020','wrong@example.test','Existing-Secure-1234',display_name='Existing',is_active=False)
        original=old.password
        with self.assertRaises(CommandError):self.run_seed()
        self.importer.check.assert_not_called();self.assertEqual(User.objects.count(),1)
        old.refresh_from_db();self.assertFalse(old.is_active);self.assertEqual(old.password,original)

    def test_failed_upstream_preflight_creates_no_accounts(self):
        self.importer.check.side_effect=CommandError('Provider unavailable')
        with self.assertRaises(CommandError):self.run_seed()
        self.assertFalse(User.objects.exists());self.importer.prepare.assert_not_called()

    def test_missing_order_permissions_creates_no_accounts(self):
        self.order_app.return_value={'app':{'isActive':True,'permissions':[]}}
        with self.assertRaises(CommandError):self.run_seed()
        self.assertFalse(User.objects.exists());self.importer.prepare.assert_not_called()

    def test_invalid_image_preflight_creates_no_accounts_or_products(self):
        self.importer.image.side_effect=CommandError('Broken image snapshot')
        with self.assertRaises(CommandError):self.run_seed()
        self.assertFalse(User.objects.exists());self.importer.prepare.assert_not_called()

    def test_no_fabricated_contact_verification_to_bypass_login_policy(self):
        p=deepcopy(settings.POLICY);p['accounts']['registration']['email_verification_required']=True
        with self.settings(POLICY=p),self.assertRaises(CommandError):self.run_seed()
        self.assertFalse(User.objects.exists());self.importer.check.assert_not_called()

    def test_changed_account_password_is_not_reset_by_retry(self):
        self.run_seed();user=User.objects.get(username='customer_001');user.set_password('New-Owner-Password-1234');user.save(update_fields=['password'])
        with self.assertRaises(CommandError):self.run_seed()
        user.refresh_from_db();self.assertTrue(user.check_password('New-Owner-Password-1234'))

    def test_local_account_batch_rolls_back_if_store_creation_fails(self):
        with patch.object(Store.objects,'create',side_effect=RuntimeError('Store write unavailable')):
            with self.assertRaises(RuntimeError):self.run_seed()
        self.assertFalse(User.objects.exists());self.assertFalse(Store.objects.exists())

    def test_interrupted_remote_import_can_resume_without_duplicate_accounts(self):
        real=self.importer.import_record.side_effect;attempts=0
        def fail_once(*args):
            nonlocal attempts
            attempts+=1
            if attempts==11:raise CommandError('Lost upstream response')
            return real(*args)
        self.importer.import_record.side_effect=fail_once
        with self.assertRaises(CommandError):self.run_seed()
        self.assertEqual(User.objects.count(),26);self.assertEqual(ManagedProduct.objects.count(),10)
        self.run_seed();self.assertEqual(ManagedProduct.objects.count(),100);self.assertEqual(User.objects.count(),26)

    def test_old_admin_owned_catalog_is_not_silently_reassigned(self):
        self.run_seed();row=ManagedProduct.objects.first();old=User.objects.get(username='demo_admin')
        old_store=Store.objects.create(owner=old,name='Old store',slug='old-store');row.store=old_store;row.save(update_fields=['store'])
        with self.assertRaises(CommandError):self.run_seed()
        row.refresh_from_db();self.assertEqual(row.store_id,old_store.pk)

    def test_reserved_store_slug_collision_fails_before_network_or_accounts(self):
        owner=User.objects.create_user('store_owner','owner@example.test','Owner-Secure-1234',display_name='Owner',role='SELLER')
        Store.objects.create(owner=owner,name='Unrelated',slug='cxtra-sample-shop-001')
        with self.assertRaises(CommandError):self.run_seed()
        self.importer.check.assert_not_called();self.assertEqual(User.objects.count(),1)

    def test_matching_legacy_admin_is_migrated_without_password_rotation(self):
        record=data.credentials()[-1]
        user=User.objects.create_user(**record,is_active=True,is_staff=True,is_superuser=True,is_local_admin=True)
        old_hash=user.password;old_id=user.pk
        self.run_seed();user.refresh_from_db()
        self.assertEqual(user.pk,old_id);self.assertEqual(user.password,old_hash)
        self.assertFalse(user.is_local_admin)

    def test_wrong_legacy_admin_password_does_not_remove_local_guard(self):
        record=data.credentials()[-1];record['password']='Different-Private-Password-1234'
        user=User.objects.create_user(**record,is_active=True,is_staff=True,is_superuser=True,is_local_admin=True)
        with self.assertRaises(CommandError):self.run_seed()
        user.refresh_from_db();self.assertTrue(user.is_local_admin)
