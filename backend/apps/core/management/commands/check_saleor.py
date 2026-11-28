# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only check of the app credential used by local catalog integration."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from uuid import uuid4
from apps.core.errors import DomainError,ErrorCode
from apps.catalog.demo import SaleorSeeder


class Command(BaseCommand):
    help = 'Check Saleor app authentication, required permissions and runtime version without writes.'

    def add_arguments(self, parser):
        parser.add_argument('--auction-stock',action='store_true',help='Check the private native stock adapter and anonymous reservation setting without writes.')
        parser.add_argument('--channels', action='store_true', help='List channels and validate the selected channel if it exists; never create it.')

    def handle(self, *args, **options):
        seeder = SaleorSeeder(report=self.stdout.write)
        version = seeder.check()
        if options['channels']:
            rows = seeder.channels()
            self.stdout.write('Configured channel: ' + json.dumps(settings.SALEOR_CHANNEL) + '; expected demo currency=' + settings.POLICY['demo']['currency'])
            for row in rows:
                self.stdout.write('Channel: ' + json.dumps(row['slug']) + '; currency=' + json.dumps(row['currencyCode']) + '; active=' + str(row['isActive']).lower())
            selected = next((row for row in rows if row['slug'] == settings.SALEOR_CHANNEL), None)
            if selected is None:
                self.stdout.write('Configured channel does not exist yet; seed or demo-channel can create a channel. No channel was created by this check.')
            else:
                seeder.validate_channel(selected)
        if options['auction_stock']:
            from apps.auctions.stock_provider import call
            try:
                result=call('READ',uuid4())
                if result.get('reservationEnabled') is not True:raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
            except DomainError as error:
                raise CommandError('Auction stock integration is unavailable: '+error.code.value) from None
            self.stdout.write('Auction stock adapter and native reservations are ready. No stock was reserved.')
        self.stdout.write(self.style.SUCCESS('Saleor app integration check passed: ' + version + '. No data was changed.'))
