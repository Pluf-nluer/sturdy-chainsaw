# SPDX-License-Identifier: AGPL-3.0-only
"""Redact expired terminal return parcels without deleting manifest tombstones or source grading data."""
from django.core.management.base import BaseCommand
from apps.grading.return_batches import prune


class Command(BaseCommand):
    help = 'Redact expired private grading return parcel data.'
    def handle(self, *args, **options):
        self.stdout.write(f'Grading return parcels redacted: {prune()}.')
