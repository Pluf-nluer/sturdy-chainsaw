# SPDX-License-Identifier: AGPL-3.0-only
"""Operator cleanup for the same retention policy enforced by report queries."""
from django.core.management.base import BaseCommand
from apps.moderation.services import prune


class Command(BaseCommand):
    help = 'Delete expired violation reports and their decision history.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired reports removed: {prune()}.')
