# SPDX-License-Identifier: AGPL-3.0-only
"""Run only in the pinned Saleor image after explicit active-data acknowledgement.

Create missing dedicated app credentials. Existing configured integrations are
left untouched and must pass GraphQL preflight in the dataset importer.
"""
import os
from io import StringIO
from django.core.management import call_command
from django.db import transaction
from django.contrib.auth.hashers import check_password
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.core.cache import cache
from saleor.app.models import App, AppToken
from saleor.permission.models import Permission
from saleor.graphql.app.dataloaders.app import create_app_cache_key_from_token


def provision_staff():
    """Create one explicit native staff identity, or verify without rotation."""
    if os.environ.get('CXTRA_BUILTIN_DATA_ACK') != 'CREATE_BUILTIN_DATA':
        raise RuntimeError('Builtin setup acknowledgement is required before creating staff.')
    email = os.environ.get('BUILTIN_SALEOR_ADMIN_EMAIL', '').strip().lower()
    password = os.environ.get('BUILTIN_SALEOR_ADMIN_PASSWORD', '')
    if not email or not password or password == '__GENERATE__':
        raise RuntimeError('Initialize builtin Saleor staff credentials; no credential was printed.')
    validate_email(email)
    User = get_user_model()
    with transaction.atomic():
        user = User.objects.select_for_update().filter(email__iexact=email).first()
        if user is None:
            validate_password(password, User(email=email))
            # Saleor 3.23.44 supplies its own command; its UserManager does not
            # implement Django's create_superuser. The native command also sets
            # the default customer type and staff permission-group membership.
            previous = os.environ.get('DJANGO_SUPERUSER_PASSWORD')
            try:
                os.environ['DJANGO_SUPERUSER_PASSWORD'] = password
                call_command('createsuperuser', email=email, interactive=False,
                             stdout=StringIO(), stderr=StringIO(), verbosity=0)
            finally:
                if previous is None:
                    os.environ.pop('DJANGO_SUPERUSER_PASSWORD', None)
                else:
                    os.environ['DJANGO_SUPERUSER_PASSWORD'] = previous
            user = User.objects.select_for_update().filter(email__iexact=email).first()
        if user is None or not user.is_active or not user.is_staff or not user.is_superuser or not user.check_password(password):
            raise RuntimeError('Builtin Saleor staff credential/status conflict. Restore matching configuration; no password or privileges were changed.')


def upgrade_legacy_catalog():
    """Adopt only the exact old catalog app with its matching migrated token."""
    if os.environ.get('CXTRA_BUILTIN_DATA_ACK') != 'CREATE_BUILTIN_DATA':
        raise RuntimeError('Builtin setup acknowledgement is required before integration migration.')
    raw=os.environ.get('SALEOR_APP_TOKEN','') or os.environ.get('BUILTIN_CATALOG_APP_TOKEN','')
    if not raw or raw != os.environ.get('BUILTIN_CATALOG_APP_TOKEN',''): return False
    if len(raw) != 30: raise RuntimeError('Legacy catalog token format is unsupported by pinned Saleor. Restore a valid matching native credential; no token was truncated or rotated.')
    with transaction.atomic():
        apps=App.objects.select_for_update().filter(identifier='cxtra.local.catalog')
        if apps.count() == 0: return False
        if apps.count() != 1: raise RuntimeError('Legacy catalog app is ambiguous; no permission changed.')
        app=apps.first()
        required=[Permission.objects.get(content_type__app_label=label,codename=code) for label,code in
                  [('product','manage_products'),('channel','manage_channels'),('product','manage_product_types_and_attributes')]]
        actual=set(app.permissions.values_list('pk',flat=True))
        if not app or not app.is_active or app.removed_at is not None or actual not in ({p.pk for p in required[:2]}, {p.pk for p in required}):
            raise RuntimeError('Legacy catalog app permissions/state conflict; no permission changed.')
        tokens=list(AppToken.objects.select_for_update().filter(app=app,name='cxtra-local-configured'))
        if len(tokens)!=1 or not check_password(raw,tokens[0].auth_token):
            raise RuntimeError('Legacy catalog credential mismatch; no token or permission changed.')
        if actual == {p.pk for p in required[:2]}: app.permissions.add(required[2])
        transaction.on_commit(lambda: cache.delete(create_app_cache_key_from_token(raw)))
        return True


def provision():
    if os.environ.get('CXTRA_BUILTIN_DATA_ACK')!='CREATE_BUILTIN_DATA':
        raise RuntimeError('Active dataset acknowledgement is required before provisioning integration apps.')
    specs=(('shipping','SALEOR_SHIPPING_APP_TOKEN','BUILTIN_SHIPPING_APP_TOKEN',(('shipping','manage_shipping'),('product','manage_products'),('channel','manage_channels'))),
        ('catalog','SALEOR_APP_TOKEN','BUILTIN_CATALOG_APP_TOKEN',(
        ('product','manage_products'),('channel','manage_channels'),('product','manage_product_types_and_attributes'))),
        ('orders','SALEOR_ORDERS_APP_TOKEN','BUILTIN_ORDERS_APP_TOKEN',(
        ('checkout','handle_checkouts'),('order','manage_orders'),('channel','manage_channels'),('payment','handle_payments'))))
    provision_staff()
    adopted_catalog=upgrade_legacy_catalog()
    # Resolve all grants before writes. Never substitute codenames from another app.
    prepared=[]
    for kind,configured,key,grants in specs:
        if os.environ.get(configured) or (kind=='catalog' and adopted_catalog is True):continue
        token=os.environ.get(key,'')
        if len(token)!=30 or not token.isascii() or not token.isalnum():
            raise RuntimeError('Generate valid 30-character sample app credentials with devctl init.')
        permissions=[Permission.objects.get(content_type__app_label=app,codename=codename) for app,codename in grants]
        prepared.append((kind,token,permissions))
    with transaction.atomic():
        for kind,token,permissions in prepared:
            identifier='cxtra.active-demo.'+kind
            apps=App.objects.select_for_update().filter(identifier=identifier)
            if apps.count()>1:raise RuntimeError('Multiple reserved sample integration apps exist; resolve the conflict explicitly.')
            app=apps.first();fresh=app is None;required={p.pk for p in permissions}
            if app is None:
                app=App.objects.create(name='Builtin '+kind.title(),identifier=identifier);app.permissions.set(permissions)
            elif not app.is_active or app.removed_at is not None or set(app.permissions.values_list('pk',flat=True))!=required:
                raise RuntimeError('Reserved sample app state or permissions conflict; no permissions were changed.')
            tokens=list(AppToken.objects.select_for_update().filter(app=app,name='cxtra-active-sample'))
            if not tokens:
                if not fresh:raise RuntimeError('Reserved sample app credential is missing; restore or explicitly rotate it instead of recreating it through seed.')
                AppToken.objects.create(app=app,name='cxtra-active-sample',auth_token=token)
            elif len(tokens)!=1 or not check_password(token,tokens[0].auth_token):
                raise RuntimeError('Sample app credential mismatch; restore .env.fuzcake. No token was rotated.')
            transaction.on_commit(lambda value=token:cache.delete(create_app_cache_key_from_token(value)))
    print('Required sample integration apps are ready. Existing configured apps and the configured Saleor staff identity is ready.')


provision()
