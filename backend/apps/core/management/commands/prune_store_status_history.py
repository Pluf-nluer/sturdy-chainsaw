# SPDX-License-Identifier: AGPL-3.0-only
"""Delete expired store status audit and retry references without changing current availability."""
from django.core.management.base import BaseCommand
from apps.stores.status import prune


class Command(BaseCommand):
    help = 'Delete expired store status history and retry references.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired store status events removed: {prune()}.')
