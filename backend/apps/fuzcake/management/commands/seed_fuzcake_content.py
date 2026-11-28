# SPDX-License-Identifier: AGPL-3.0-only
"""Populate public fictional conversations without inventing purchases or consent."""
from django.core.management.base import BaseCommand, CommandError
from apps.fuzcake.content import seed_content


class Command(BaseCommand):
    help = 'Create fuzcake community conversations and seller delivery choices.'

    def add_arguments(self,parser):
        parser.add_argument('--yes',action='store_true')

    def handle(self,*args,**options):
        if not options['yes']:raise CommandError('Pass --yes to confirm writing fictional public conversations and carrier choices.')
        count=seed_content()
        self.stdout.write(f'{count} fuzcake conversations and delivery choices prepared; existing edits preserved. No purchase, review, shipment or user consent was fabricated.')
