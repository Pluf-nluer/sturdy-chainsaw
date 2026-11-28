# SPDX-License-Identifier: AGPL-3.0-only
"""Synchronous alternative to scheduled administrative-history retention cleanup."""
from django.core.management.base import BaseCommand
from apps.core.tasks import prune_account_status_history


class Command(BaseCommand):
    help = 'Delete account status history older than the configured retention window.'

    def handle(self, *args, **options):
        count = prune_account_status_history.run()
        self.stdout.write(f'Expired account status events removed: {count}.')
