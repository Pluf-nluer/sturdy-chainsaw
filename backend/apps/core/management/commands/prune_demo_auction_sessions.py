# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.auctions.simulation import prune


class Command(BaseCommand):
    help='Delete one bounded batch of expired local-only auction simulations and their demo audit.'
    def handle(self,*args,**options):
        self.stdout.write(f'Local auction simulations removed: {prune()}.')
