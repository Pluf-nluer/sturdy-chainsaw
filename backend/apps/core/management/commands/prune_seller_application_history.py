# SPDX-License-Identifier: AGPL-3.0-only
"""Expire minimal onboarding history without altering the current application or seller privileges."""
from django.core.management.base import BaseCommand
from apps.stores.onboarding import prune


class Command(BaseCommand):
    help = 'Delete expired seller application history and retry references.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired seller application events removed: {prune()}.')
