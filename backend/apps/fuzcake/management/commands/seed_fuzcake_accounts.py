# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare fictional identities only; never claim native product setup completed."""
import os
from django.core.management.base import BaseCommand, CommandError
from apps.fuzcake.accounts import seed_accounts


class Command(BaseCommand):
    help = 'Create 200 fuzcake personas with stores, addresses and fictional test credit.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('This creates active fictional accounts and test balances. Pass --yes after reviewing the target deployment.')
        count = seed_accounts({role:os.environ.get('BUILTIN_'+role+'_PASSWORD','') for role in ('CUSTOMER','SELLER','ADMIN')})
        self.stdout.write(f'{count} fuzcake identities prepared. Existing balances and credentials retained. Catalog, orders and reviews are not seeded by this command.')
