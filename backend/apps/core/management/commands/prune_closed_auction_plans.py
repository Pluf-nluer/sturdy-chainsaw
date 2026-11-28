# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.auctions.plans import prune


class Command(BaseCommand):
    help='Delete one bounded batch of expired terminal demo auction plans and configuration history.'
    def handle(self,*args,**options):
        self.stdout.write(f'Closed demo auction plans removed: {prune()}.')
