# SPDX-License-Identifier: AGPL-3.0-only
"""Process one bounded settlement scan, using the same checks as the worker."""
from django.core.management.base import BaseCommand
from apps.commerce.wallet_payments import settle_due


class Command(BaseCommand):
    help='Process one bounded batch of eligible fuzcake test-credit order settlements.'

    def handle(self,*args,**options):
        result=settle_due()
        self.stdout.write('Wallet orders scanned: {scanned}; released: {released}; blocked: {blocked}.'.format(**result))
