# SPDX-License-Identifier: AGPL-3.0-only
"""Apply closed-case retention without removing active investigations or shipment evidence."""
from django.core.management.base import BaseCommand
from apps.grading.cases import prune


class Command(BaseCommand):
    help = 'Delete closed grading inquiries past retention and their case timeline.'

    def handle(self, *args, **options):
        self.stdout.write(f'Expired closed grading cases removed: {prune()}.')
