# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.conversations.blocking import prune


class Command(BaseCommand):
    help = 'Delete one bounded batch of expired withdrawn comment-author blocks; retain active preferences.'

    def handle(self, *args, **options):
        self.stdout.write(f'Withdrawn comment blocks removed: {prune()}.')
