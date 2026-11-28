# SPDX-License-Identifier: AGPL-3.0-only
"""Verify restored product media bytes against database metadata without writes."""
import hashlib
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.catalog.models import ProductAsset
from apps.catalog.product_assets import KEY


class Command(BaseCommand):
    def handle(self, **options):
        verified = 0
        for asset in ProductAsset.objects.filter(purged_at__isnull=True).iterator(chunk_size=100):
            try:
                root = Path(settings.MEDIA_ROOT)
                path = root / asset.storage_key
                if (not root.is_absolute() or root.resolve() != root or not KEY.fullmatch(asset.storage_key)
                        or not path.resolve().is_relative_to(root) or path.is_symlink()):
                    raise OSError()
                digest = hashlib.sha256()
                size = 0
                with path.open('rb') as source:
                    for block in iter(lambda: source.read(65536), b''):
                        size += len(block)
                        digest.update(block)
                if size != asset.size or digest.hexdigest() != asset.digest:
                    raise OSError()
            except OSError:
                raise CommandError(f'Product asset integrity check failed: {asset.pk}') from None
            verified += 1
        self.stdout.write(f'Verified {verified} product assets.')
