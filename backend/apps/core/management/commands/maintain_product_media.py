# SPDX-License-Identifier: AGPL-3.0-only
"""Resume permanent closures and delete unreferenced product files."""
from django.core.management.base import BaseCommand
from apps.stores.closure import process
from apps.catalog.product_assets import prune


class Command(BaseCommand):
    def handle(self, **options):
        self.stdout.write(str(dict(closures=process(), files=prune())))
