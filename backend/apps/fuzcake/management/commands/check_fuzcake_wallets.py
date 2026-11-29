# SPDX-License-Identifier: AGPL-3.0-only
"""Check a bounded wallet batch without repairing balances or sending payments."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.fuzcake.models import Wallet
from apps.fuzcake.wallet_statement import reconciliation


class Command(BaseCommand):
    help = 'Read-only local credit ledger check. Reports counts, never account names or balances.'

    def add_arguments(self, parser):
        parser.add_argument('--after-id', type=int, default=0, help='Continue strictly after this wallet ID; default 0.')
        parser.add_argument('--batch-size', type=int, default=None, help='Wallets per batch, 1..100; defaults to the configured statement page size.')

    def handle(self, *args, **options):
        after = options['after_id']
        size = options['batch_size'] if options['batch_size'] is not None else settings.EXPERIENCE['FUZCAKE_WALLET_STATEMENT_PAGE_SIZE']
        if not 0 <= after < 2**63 or not 1 <= size <= 100:
            raise CommandError('Use after-id between 0 and 2^63-1 and batch-size between 1 and 100.')
        # This operator audit remains available while profile/creation gates are
        # off. It does not authenticate as an owner or open their private API.
        candidates = list(Wallet.objects.filter(pk__gt=after).order_by('pk').values_list('pk', 'user_id')[:size+1])
        matched = reviewed = 0
        for wallet_id, user_id in candidates[:size]:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=user_id)
                wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
                status = reconciliation(wallet)['status']
                matched += status == 'MATCHED'
                reviewed += status != 'MATCHED'
        more = len(candidates) > size
        self.stdout.write(json.dumps(dict(scanned=matched+reviewed, matched=matched, reviewRequired=reviewed,
            hasNextPage=more, nextAfterId=candidates[size-1][0] if more else None,
            source='FUZCAKE_WALLET', nativeVerified=False)))
