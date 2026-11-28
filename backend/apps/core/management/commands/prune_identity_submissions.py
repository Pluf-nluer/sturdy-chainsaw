# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.accounts.identity_review import prune


class Command(BaseCommand):
    help = 'Remove one bounded batch of expired identity submissions and their private history.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired identity submissions removed: {prune()}.')
