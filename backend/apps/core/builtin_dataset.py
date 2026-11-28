# SPDX-License-Identifier: AGPL-3.0-only
"""Operator-confirmed active sample accounts and seller-owned native products.

This is fixture provisioning, not a public API, simulated commerce or automatic
contact verification. Normal account and business policies remain in effect.
"""
import hashlib
import os
import threading
from contextlib import contextmanager
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import Q
from apps.accounts.models import User, Address
from apps.accounts.provisioning import CUSTOMER_NAMES
from apps.catalog.demo import SaleorSeeder, build_dataset
from apps.catalog.models import ManagedProduct
from apps.stores.models import Store
from apps.commerce import order_client
from apps.core.errors import DomainError

CONFIRMATION = 'CREATE BUILTIN DATA'
WARNING = ('This creates ordinary, deployment-usable data: 100 published products, '
           '20 customers, 5 sellers with stores, and 1 full-privilege platform administrator. '
           'These accounts can sign in remotely and their actions use normal business APIs. '
           'Existing unrelated data and credentials are preserved. No payment, shipment, '
           'identity verification or consent is fabricated. Review the target deployment '
           'and protect .env.builtin before continuing.')
SELLER_NAMES = ('Atlas Cards','Birch Cards','Cedar Cards','Dawn Cards','Elm Cards')
_LOCK = threading.Lock()


def credentials():
    """Validate every account before the first write; return fixed 20/5/1 identities."""
    values={key:os.environ.get(key,'').strip() for key in (
        'BUILTIN_ADMIN_USERNAME','BUILTIN_ADMIN_EMAIL','BUILTIN_ADMIN_DISPLAY_NAME',
        'BUILTIN_ADMIN_PASSWORD','BUILTIN_CUSTOMER_PASSWORD','BUILTIN_SELLER_PASSWORD')}
    if any(not value or value=='__GENERATE__' for value in values.values()):
        raise CommandError('Complete .env.builtin; run devctl init. No credential was printed.')
    if len({values[key] for key in ('BUILTIN_ADMIN_PASSWORD','BUILTIN_CUSTOMER_PASSWORD','BUILTIN_SELLER_PASSWORD')})!=3:
        raise CommandError('Use different administrator, customer and seller passwords in .env.builtin.')
    records=[]
    for index,name in enumerate(CUSTOMER_NAMES,1):
        records.append(dict(username=f'customer_{index:03d}',email=f'customer{index:03d}@example.test',
            display_name=name,role='CUSTOMER',password=values['BUILTIN_CUSTOMER_PASSWORD']))
    for index,name in enumerate(SELLER_NAMES,1):
        records.append(dict(username=f'demo_seller_{index:03d}',email=f'demo_seller{index:03d}@example.test',
            display_name=name,role='SELLER',password=values['BUILTIN_SELLER_PASSWORD']))
    records.append(dict(username=values['BUILTIN_ADMIN_USERNAME'],email=values['BUILTIN_ADMIN_EMAIL'].lower(),
        display_name=values['BUILTIN_ADMIN_DISPLAY_NAME'],role='ADMIN',password=values['BUILTIN_ADMIN_PASSWORD']))
    if len({v['username'].lower() for v in records})!=26 or len({v['email'].lower() for v in records})!=26:
        raise CommandError('The administrator identity conflicts with a reserved sample identity.')
    for value in records:
        user=User(**{key:item for key,item in value.items() if key!='password'})
        user.is_staff=user.is_superuser=value['role']=='ADMIN'
        user.set_unusable_password()
        try:
            validate_password(value['password'],user)
            user.clean()
            for field in ('username','email','display_name'):user._meta.get_field(field).clean(getattr(user,field),user)
        except ValidationError:
            raise CommandError('Sample identity/password violates account policy. Review .env.builtin; no credential was printed.') from None
    return records


def existing_identity(value,lock=False):
    """Never promote, reactivate, rename or reset an account on a seed retry."""
    rows=User.objects.select_for_update() if lock else User.objects
    matches=list(rows.filter(Q(username__iexact=value['username'])|Q(email__iexact=value['email'])))
    if not matches:return None
    admin=value['role']=='ADMIN'
    if len(matches)!=1:raise CommandError('Reserved sample identity conflicts with existing accounts.')
    user=matches[0]
    if (user.username!=value['username'] or user.email!=value['email'] or user.role!=value['role']
        or not user.is_active or (user.is_local_admin and not admin) or user.is_staff!=admin or user.is_superuser!=admin
        or not user.check_password(value['password'])):
        raise CommandError('Reserved sample identity/credential conflict. Restore its matching .env.builtin or choose a new admin identity; no account was changed.')
    return user


def store_for(user,index,create=False):
    slug=f'cxtra-sample-shop-{index:03d}'
    store=Store.objects.filter(Q(owner=user)|Q(slug=slug)).first()
    if store:
        if store.owner_id!=user.pk or store.slug!=slug or not store.is_active or store.is_suspended:
            raise CommandError('Sample store ownership/status conflicts with existing data; no store was changed.')
        return store
    if create:return Store.objects.create(owner=user,name=SELLER_NAMES[index-1],slug=slug,country=settings.POLICY['demo']['country'],
        description='Active sample storefront. The operator is responsible for any published offer.',
        shipping_policy='Review the configured shipping methods before ordering.',return_policy='Use the order support process for return requests.')


def preflight_local(records):
    if settings.POLICY['demo']['count']!=100:
        raise CommandError('The unified dataset requires POLICY_DEMO_COUNT=100; other counts are available only through legacy fixture export.')
    registration=settings.POLICY['accounts']['registration']
    if registration['email_verification_required'] or registration['phone_verification_required']:
        raise CommandError('Login requires verified contacts under the current policy. The sample dataset cannot fabricate verification. Complete real verification or choose an appropriate test deployment policy explicitly.')
    for value in records:
        user=existing_identity(value)
        if value['role']=='SELLER':
            if user:store_for(user,int(value['username'][-3:]))
            elif Store.objects.filter(slug=f"cxtra-sample-shop-{int(value['username'][-3:]):03d}").exists():
                raise CommandError('Reserved sample store slug belongs to another account.')
    # Existing sample products must already belong to their deterministic shop.
    for index in range(1,101):
        row=ManagedProduct.objects.select_related('store__owner').filter(Q(slug=f'cxtra-demo-{index:04d}')|Q(sku=f'CXTRA-DEMO-{index:04d}')).first()
        if row and row.store.owner.username!=f'demo_seller_{(index-1)%5+1:03d}':
            raise CommandError('An existing sample product belongs to another owner. Reassign it explicitly before seeding; ownership was not changed.')


def provision_accounts(records):
    """Commit the entire 26-account/store batch together; no fake onboarding evidence."""
    users={};created=0
    with transaction.atomic():
        for value in records:
            user=existing_identity(value,lock=True)
            if user is None:
                admin=value['role']=='ADMIN'
                user=User.objects.create_user(**value,is_active=True,is_staff=admin,is_superuser=admin,is_local_admin=False)
                created+=1
            if user.is_local_admin and value['role']=='ADMIN':
                user.is_local_admin=False
                user.save(update_fields=['is_local_admin'])
            if not Address.objects.filter(user=user).exists():
                Address.objects.create(user=user, label='Sample address', recipient=user.display_name,
                    street_line1=f'{len(users)+1} Sample Street', city='Ho Chi Minh City',
                    country='VN', is_default=True, delivery_note='Illustrative address; replace before actual delivery.')
            users[value['username']]=user
            if value['role']=='SELLER':
                store=store_for(user,int(value['username'][-3:]),create=True)
                from apps.commerce.models import StoreDeliveryOption
                for code,carrier,name in [('ghn-recipient','GHN','GHN · recipient pays carrier'),('viettel-recipient','VIETTEL_POST','Viettel Post · recipient pays carrier')]:
                    StoreDeliveryOption.objects.get_or_create(store=store,code=code,defaults=dict(name=name,carrier_code=carrier,fee_payer='RECIPIENT',instructions='Vietnam domestic delivery. Seller arranges delivery and supplies the official tracking reference. Recipient pays actual carrier charges separately; checkout does not collect this fee.'))
    return users,created


def bind_product(record,upstream,product_type,categories,seller):
    """Bind immutable ownership after native import; do not silently take another shop's product."""
    with transaction.atomic():
        row=ManagedProduct.objects.select_for_update().filter(Q(saleor_id=upstream['id'])|Q(sku=record['sku'])|Q(slug=record['slug'])).first()
        if row:
            if row.store_id!=seller.store.pk or row.saleor_id!=upstream['id'] or row.sku!=record['sku'] or row.variant_id!=upstream['variant_id']:
                raise CommandError('Sample product ownership/binding conflict; no ownership was changed.')
            return row
        return ManagedProduct.objects.create(store=seller.store,saleor_id=upstream['id'],variant_id=upstream['variant_id'],
            name=record['name'],slug=record['slug'],sku=record['sku'],price=Decimal(record['price']),expected_currency=record['currency'],
            product_type_id=product_type,category_id=categories[record['category_slug']],description='Active sample listing; image artwork is illustrative.',
            desired_published=True,sync_status='READY',created_by=seller,updated_by=seller)


@contextmanager
def dataset_lock():
    """Serialize the whole cross-service run on PostgreSQL; never claim a distributed transaction."""
    key=int.from_bytes(hashlib.sha256(b'cxtra.active-demo.v1').digest()[:8],'big',signed=True)
    if connection.vendor=='postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(%s)',[key]);acquired=cursor.fetchone()[0]
        if not acquired:raise CommandError('Another active dataset importer is running.')
        try:yield
        finally:
            with connection.cursor() as cursor:cursor.execute('SELECT pg_advisory_unlock(%s)',[key])
    else:
        if not _LOCK.acquire(blocking=False):raise CommandError('Another dataset importer is running.')
        try:yield
        finally:_LOCK.release()


def seed(report):
    records=credentials()
    with dataset_lock():
        preflight_local(records)
        importer=SaleorSeeder(report=report);importer.check()
        try:
            app=order_client.query('{app{id isActive permissions{code}}}',{}).get('app')
        except DomainError:raise CommandError('Order integration is unavailable. Configure SALEOR_ORDERS_APP_TOKEN; no sample accounts were created.') from None
        required={'HANDLE_CHECKOUTS','MANAGE_ORDERS','MANAGE_CHANNELS'}
        if not app or not app.get('isActive') or not required<={p.get('code') for p in app.get('permissions',[])}:
            raise CommandError('Order app lacks HANDLE_CHECKOUTS, MANAGE_ORDERS or MANAGE_CHANNELS. No sample accounts were created.')
        dataset=build_dataset()
        for url in dict.fromkeys(row['image_url'] for row in dataset):importer.image(url)
        channel,product_type,categories=importer.prepare()
        if settings.POLICY['seller_delivery']['enabled']:
            from apps.catalog.builtin_shipping import ShippingSeeder
            ShippingSeeder(report).ensure(channel)
        users,created=provision_accounts(records)
        for index,record in enumerate(dataset,1):
            existing=ManagedProduct.objects.select_related('store__owner').filter(sku=record['sku']).first()
            if existing:
                value=importer.request('query($id:ID!){product(id:$id){id variants{id sku}}}',{'id':existing.saleor_id}).get('product')
                if not value or not any(v.get('id')==existing.variant_id for v in value.get('variants',[])):
                    raise CommandError('A bound sample product is missing upstream; reconcile it explicitly before retrying.')
                report(f'Existing product preserved: {index}/100')
                continue
            upstream=importer.import_record(record,channel,product_type,categories)
            bind_product(record,upstream,product_type,categories,users[f'demo_seller_{(index-1)%5+1:03d}'])
            report(f'Products ready: {index}/100')
        from apps.grading.models import ServicePackage
        from apps.grading.services import save as save_package
        from types import SimpleNamespace
        from django.utils import timezone
        from datetime import timedelta
        admin=users[records[-1]['username']]
        old_package=ServicePackage.objects.filter(code='license-e2e-standard').first()
        if old_package and not ServicePackage.objects.filter(code='builtin-standard').exists():
            old_package.code='builtin-standard';old_package.save(update_fields=['code'])
        if not ServicePackage.objects.filter(code='builtin-standard').exists():
            package_start=timezone.now()
            save_package(SimpleNamespace(user=admin),'builtin-standard',0,dict(organization='Sample grading workflow',name='Builtin grading and storage pathway',
                description='Illustrative service terms for exercising the grading-to-storage workflow. No certificate or physical custody is preconfirmed.',currency='VND',fee_per_card='100000',handling_fee='0',minimum_cards=1,maximum_declared_value=None,business_days_min=1,business_days_max=7,
                timeline_note='An operator records each actual step.',delay_notice='Contact the operator for delays.',included_fees='Workflow handling only.',excluded_fees='Carrier and external grading charges.',source_note='Operator-configured builtin example; not an external grading provider commitment.',valid_from=package_start,valid_until=package_start+timedelta(days=min(30,settings.POLICY['grading_guide']['max_validity_days'])),published=True))
        report(f'Active dataset ready: 100 products, 20 customers, 5 sellers, 1 administrator; accounts created: {created}.')
        report('Credentials remain in .env.builtin. Normal verification, authorization and feature policies apply. No money or shipment was created.')
