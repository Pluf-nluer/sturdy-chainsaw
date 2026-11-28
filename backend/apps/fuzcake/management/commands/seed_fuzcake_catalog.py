# SPDX-License-Identifier: AGPL-3.0-only
"""Import operator-approved source cards through fixed privileged native operations."""
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from apps.fuzcake.catalog import load_cards
from apps.fuzcake.importer import import_catalog


class Command(BaseCommand):
    help = 'Import fuzcake source products and local source images into the configured Saleor channel.'

    def add_arguments(self, parser):
        parser.add_argument('--source', type=Path, required=True)
        parser.add_argument('--yes', action='store_true')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('This publishes fictional listings into Saleor. Review the deployment and pass --yes to confirm.')
        try:
            records = load_cards(options['source'])
        except (OSError, ValueError) as error:
            raise CommandError('The fuzcake source catalog could not be read.') from error
        count = import_catalog(records, self.stdout.write)
        self.stdout.write(f'{count} fuzcake source listings prepared or preserved. Existing ready listings were not edited. No purchase, review or payment was created.')
