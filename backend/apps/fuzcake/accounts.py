# SPDX-License-Identifier: AGPL-3.0-only
"""Repeatable fictional personas, addresses, stores and opening test credit."""
import json
import secrets
from pathlib import Path
from django.conf import settings
from django.core.management.base import CommandError
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from apps.accounts.models import User, Address
from apps.stores.models import Store
from .models import Persona, Wallet, WalletEntry


def people():
    return json.loads((Path(__file__).parent/'data/people.json').read_text())


def seed_accounts(passwords):
    """Create only this namespace; preserve existing identities and never top up twice."""
    if not settings.FUZCAKE_ENABLED:
        raise CommandError('Fuzcake data is disabled in this deployment.')
    rows = people()
    if len(rows) != 200 or len({row['email'] for row in rows}) != 200:
        raise CommandError('Fuzcake persona data is incomplete or duplicated.')
    for role in ('CUSTOMER', 'SELLER', 'ADMIN'):
        if not passwords.get(role):
            raise CommandError('Configure separate fuzcake account passwords before seeding.')
        validate_password(passwords[role])
    if len(set(passwords.values())) != 3:
        raise CommandError('Customer, seller and administrator passwords must be different.')
    with transaction.atomic():
        # Preflight the entire namespace before the first write or privilege assignment.
        for row in rows:
            username = f"fuzcake_{row['index']:03d}"
            role = 'CUSTOMER' if row['index'] <= 160 else 'SELLER' if row['index'] < 200 else 'ADMIN'
            existing = User.objects.filter(username=username).first()
            if existing and (existing.email != row['email'] or existing.role != role or not Persona.objects.filter(index=row['index'],user=existing).exists()):
                raise CommandError('A fuzcake identity conflicts with an existing account; no credentials or roles were changed.')
            if User.objects.filter(email__iexact=row['email']).exclude(username=username).exists():
                raise CommandError('A fuzcake email is already bound to another account.')
        for row in rows:
            index = row['index']
            role = 'CUSTOMER' if index <= 160 else 'SELLER' if index < 200 else 'ADMIN'
            user = User.objects.filter(username=f'fuzcake_{index:03d}').first()
            if user is None:
                user = User.objects.create_user(username=f'fuzcake_{index:03d}',email=row['email'],display_name=row['name'],role=role,password=passwords[role],is_staff=role=='ADMIN',is_superuser=role=='ADMIN')
                Persona.objects.create(index=index,user=user)
            # Lock the identity before wallet creation; all wallet writers use this order.
            user = User.objects.select_for_update().get(pk=user.pk)
            if not Address.objects.filter(user=user).exists():
                Address.objects.create(user=user,label='Home',recipient=row['name'],street_line1=f'{index} Orchard Lane',city='Ho Chi Minh City',country='VN',is_default=True,delivery_note='Fuzcake fictional address. Replace before real delivery.')
            if role in ('SELLER', 'ADMIN'):
                Store.objects.get_or_create(owner=user, defaults={'name':row['name']+" Studio",'slug':f'fuzcake-studio-{index:03d}','description':'An independent store in the fictional fuzcake marketplace.','country':'VN'})
            wallet, created = Wallet.objects.get_or_create(user=user)
            if created:
                amount = 10000000 + secrets.randbelow(401) * 100000
                wallet.balance = amount
                wallet.save(update_fields=['balance'])
                WalletEntry.objects.create(wallet=wallet,reference='opening-credit',amount=amount)
    return len(rows)
