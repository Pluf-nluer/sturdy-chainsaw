# SPDX-License-Identifier: AGPL-3.0-only
"""Create the operator-confirmed, deployment-usable 100/20/5/1 dataset."""
from django.core.management.base import BaseCommand, CommandError
from apps.core.builtin_dataset import seed, WARNING, CONFIRMATION


class Command(BaseCommand):
    help='Create 100 active products, 20 customers, 5 sellers/stores and 1 ordinary platform administrator.'

    def add_arguments(self,parser):
        parser.add_argument('--yes',action='store_true',help='Explicitly acknowledge the printed active-data warning without an interactive prompt.')

    def handle(self,*args,**options):
        self.stderr.write(WARNING)
        if not options['yes']:
            try:answer=input(f'Type {CONFIRMATION} to continue: ')
            except (EOFError,KeyboardInterrupt):raise CommandError('Active dataset creation was not confirmed; nothing was seeded.') from None
            if answer!=CONFIRMATION:raise CommandError('Active dataset creation was not confirmed; nothing was seeded.')
        seed(self.stdout.write)
