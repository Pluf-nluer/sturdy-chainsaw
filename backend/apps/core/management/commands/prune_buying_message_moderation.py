# SPDX-License-Identifier: AGPL-3.0-only
"""Delete expired minimal source-moderation audit without restoring hidden messages."""
from django.core.management.base import BaseCommand
from apps.buying_requests.moderation import prune


class Command(BaseCommand):
    help = 'Delete expired buying-message moderation audit and retry references.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired buying-message moderation events removed: {prune()}.')
