# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare an isolated demo channel without modifying existing business channels."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.catalog.demo import SaleorSeeder


class Command(BaseCommand):
    help = 'Create/reuse the active cxtra-demo-CURRENCY channel; env selection is a separate CLI step.'

    def handle(self, *args, **options):
        if settings.FUZZY_PANCAKE_ENVIRONMENT != 'local' or not settings.DEBUG or settings.NGROK_ENDPOINT or not settings.POLICY['demo']['allow_seed']:
            raise CommandError('Demo channel preparation requires local DEBUG mode, no ngrok and explicit seed permission.')
        currency = settings.POLICY['demo']['currency']
        if len(currency) != 3 or not currency.isascii() or not currency.isalpha() or currency != currency.upper():
            raise CommandError('SALEOR_DEMO_CURRENCY: Expected a three-letter uppercase demo currency.')
        slug = 'cxtra-demo-' + currency.lower()
        seeder = SaleorSeeder(report=self.stdout.write)
        seeder.check()
        channel = seeder.ensure_channel(slug)
        self.stdout.write(self.style.SUCCESS(f'Demo channel ready: {channel["slug"]}; currency={currency}; active=true. Existing channels were kept.'))
