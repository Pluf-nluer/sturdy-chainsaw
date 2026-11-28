# SPDX-License-Identifier: AGPL-3.0-only
"""Export a deterministic sample fixture or import it into a development Saleor."""
import json
import os
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.catalog.demo import SaleorSeeder, build_dataset


class Command(BaseCommand):
    """Create configured samples with resumable, namespaced remote writes."""

    help = 'Create demo Saleor products or export sample JSON without network access.'

    def add_arguments(self, parser):
        """Accept an optional export destination; counts and prices come from .env."""
        parser.add_argument('--export', metavar='PATH', help='Write sample JSON only; do not contact Saleor.')

    def handle(self, *args, **options):
        """Guard live writes, prefetch sources and import each product sequentially."""
        records = build_dataset()
        if options['export']:
            Path(options['export']).write_text(json.dumps(records, indent=2) + '\n', encoding='utf-8')
            self.stdout.write(f'Exported {len(records)} sample records.')
            return
        if settings.FUZZY_PANCAKE_ENVIRONMENT != 'local' or settings.NGROK_ENDPOINT or not settings.DEBUG:
            raise CommandError('Catalog seeding requires FUZZY_PANCAKE_ENVIRONMENT=local, DJANGO_DEBUG=true and NGROK_ENDPOINT empty. An enabled tunnel forces DEBUG off.')
        if not settings.POLICY['demo']['allow_seed']:
            raise CommandError('Legacy catalog seeding is disabled. Use devctl builtin-setup for the confirmed active dataset, or explicitly enable POLICY_DEMO_ALLOW_SEED for this local legacy command.')
        if not settings.SALEOR_APP_TOKEN:
            raise CommandError('SALEOR_APP_TOKEN is required with MANAGE_PRODUCTS, MANAGE_CHANNELS and MANAGE_PRODUCT_TYPES_AND_ATTRIBUTES permissions.')
        importer = SaleorSeeder(report=self.stderr.write)
        importer.check()
        # Fetch before mutations to fail without partial products when sources are unavailable.
        for url in dict.fromkeys(row['image_url'] for row in records):
            importer.image(url)
        channel, product_type, categories = importer.prepare()
        for index, record in enumerate(records, 1):
            upstream = importer.import_record(record, channel, product_type, categories)
            owner_name = os.environ.get('LOCAL_ADMIN_USERNAME')
            if owner_name:
                self.bind_sample(owner_name, record, upstream, product_type, categories)
            self.stdout.write(f"Ready {index}/{len(records)}: {record['slug']}")
        self.stdout.write(self.style.SUCCESS(f'Prepared {len(records)} sample products.'))

    @staticmethod
    def bind_sample(owner_name, record, upstream, product_type, categories):
        """Link seeded products to the local platform admin's demo store without reassignment."""
        from apps.accounts.models import User
        from apps.stores.models import Store
        from apps.catalog.models import ManagedProduct
        owner = User.objects.filter(username=owner_name,role='ADMIN',is_superuser=True,is_local_admin=True,is_active=True).first()
        if owner is None:
            raise CommandError('Create the configured local administrator before linking sample products.')
        store, _ = Store.objects.get_or_create(owner=owner, defaults={'name':'Sample Store','slug':'cxtra-demo-store'})
        ManagedProduct.objects.get_or_create(saleor_id=upstream['id'], defaults={
            'store':store,'variant_id':upstream['variant_id'],'name':record['name'],'slug':record['slug'],
            'product_type_id':product_type,'category_id':categories[record['category_slug']], 'sku':record['sku'],
            'price':record['price'],'desired_published':True,'sync_status':'READY','created_by':owner,'updated_by':owner})
