# SPDX-License-Identifier: AGPL-3.0-only
"""Read a source-import checkpoint without sending native requests or exposing credentials."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.fuzcake.models import CatalogImport


class Command(BaseCommand):
    help = 'Inspect one fuzcake source import and its unconfirmed step; performs no writes.'

    def add_arguments(self, parser):
        parser.add_argument('--source-id', type=int, required=True)

    def handle(self, *args, **options):
        if not settings.FUZCAKE_ENABLED:
            raise CommandError('Fuzcake import inspection is disabled in this deployment.')
        entry = CatalogImport.objects.select_related('product').filter(source_id=options['source_id']).first()
        if entry is None:
            raise CommandError('No import checkpoint exists for that source product.')
        self.stdout.write(json.dumps({
            'sourceId': entry.source_id, 'name': entry.product.name,
            'listingReference': 'cxtra-listing-' + str(entry.product_id),
            'nativeProductId': entry.product.saleor_id, 'nativeVariantId': entry.product.variant_id,
            'openingInventoryPlan': entry.inventory_plan, 'ready': entry.ready, 'confirmedSteps': entry.completed,
            'unconfirmedStep': entry.pending_step or None, 'expected': entry.pending_values,
        }, indent=2))
