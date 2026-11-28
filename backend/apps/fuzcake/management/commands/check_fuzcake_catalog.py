# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only validation; neither fetches media nor writes native products."""
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from apps.fuzcake.catalog import load_cards


class Command(BaseCommand):
    help = 'Validate the fuzcake source catalog without changing application data.'

    def add_arguments(self,parser):
        parser.add_argument('--source',type=Path,required=True)

    def handle(self,*args,**options):
        try:
            rows = load_cards(options['source'])
        except (OSError,ValueError) as error:
            raise CommandError('The catalog could not be read as valid source data.') from error
        self.stdout.write(f'{len(rows)} eligible products; prices use source ID times 10 VND. No images fetched or products written.')
