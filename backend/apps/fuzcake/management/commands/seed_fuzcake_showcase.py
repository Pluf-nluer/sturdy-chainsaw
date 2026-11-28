# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare fictional grading offers and five auctions without inventing participation."""
from django.core.management.base import BaseCommand, CommandError
from apps.core.errors import DomainError
from apps.fuzcake.showcase import seed_showcase


class Command(BaseCommand):
    help = 'Create eight fuzcake grading examples and five seller auctions ending December 31, 2027.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('Pass --yes after reviewing the fictional grading offers and auction schedule.')
        try:
            result = seed_showcase()
        except DomainError as error:
            raise CommandError(error.message) from None
        self.stdout.write(f"Fuzcake offers prepared or preserved: {result['packages']} grading packages, {result['auctions']} auctions. No bids, buyer consent or payments were created.")
        if result['endedAuctions']:
            self.stdout.write('The fixed 2027 auction schedule has ended. Historical examples were retained; closing dates were not moved.')
