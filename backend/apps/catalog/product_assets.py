# SPDX-License-Identifier: AGPL-3.0-only
"""Product media publication, references and retryable filesystem cleanup."""
import hashlib
import os
import re
import stat
import fcntl
import shutil
import uuid
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.conversations.direct_files import folder, normalize, publication_lock, staging
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store, StoreClosure
from .management import scoped_product, platform_admin
from .models import ManagedProduct, ProductAsset as Asset, ProductAssetReference as Reference, ProductAssetCommand as Command

KEY = re.compile(r'(?:fuzcake/)?uploads/products/[0-9a-f]{32}\.bin\Z')


def path_for(key):
    if not KEY.fullmatch(key):
        raise DomainError(ErrorCode.NOT_FOUND)
    return folder(key.rsplit('/', 1)[0]) / key.rsplit('/', 1)[1]


def identifier(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID) from None


def fingerprint(values):
    import json
    return hashlib.sha256(json.dumps(values, default=str, separators=(',', ':')).encode()).hexdigest()


def projection(asset, alt='', native_product_id=None):
    url = f'/api/products/media/{asset.pk}/'
    if native_product_id:
        url += '?product=' + quote(native_product_id, safe='')
    return dict(id=str(asset.pk), url=url, alt=alt,
                contentType=asset.content_type, size=asset.size, width=asset.width,
                height=asset.height, duration=str(asset.duration) if asset.duration else None)


def gallery(product):
    return [{**projection(row.asset, row.alt, product.saleor_id), 'content_type': row.asset.content_type} for row in
            Reference.objects.filter(product=product, asset__purged_at__isnull=True)
            .select_related('asset').order_by('pk')]


def replay(user, reference, digest):
    old = Command.objects.filter(actor=user, client_reference=reference).select_related('asset', 'product').first()
    if old and old.digest != digest:
        raise DomainError(ErrorCode.CONFLICT, 'clientReference')
    return old


def locked_product(user, product_id, revision):
    preview = ManagedProduct.objects.filter(pk=product_id).values('store_id').first()
    if preview is None:
        raise DomainError(ErrorCode.NOT_FOUND)
    store = Store.objects.select_for_update().get(pk=preview['store_id'])
    if StoreClosure.objects.filter(store=store).exists():
        raise DomainError(ErrorCode.CONFLICT, 'storeId')
    product = scoped_product(user, product_id, lock=True)
    if product.sync_status != 'READY' or product.revision != revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    return product


def change(request, product_id, revision, client_reference, action, asset_id=None, uploaded=None, alt=''):
    """Authorize before parsing media; hold publication lock through database commit."""
    user = require_user(request)
    product_id, reference = identifier(product_id), identifier(client_reference)
    scoped_product(user, product_id)
    if type(revision) is not int or type(alt) is not str or len(alt) > 255:
        raise DomainError(ErrorCode.VALIDATION_INVALID)
    if action not in ('UPLOAD', 'ATTACH', 'REMOVE'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'action')
    maximum = settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB'] * 1024 * 1024
    namespace = ('fuzcake/' if settings.FUZCAKE_ENABLED else '') + 'uploads/products'
    with staging(folder(namespace)) as temporary:
        output = Path(temporary) / 'processed'
        if action == 'UPLOAD':
            if uploaded is None:
                raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'file')
            source = Path(temporary) / 'source'
            count = 0
            checksum = hashlib.sha256()
            with source.open('xb') as destination:
                for chunk in uploaded.chunks():
                    count += len(chunk)
                    if count > maximum:
                        raise DomainError(ErrorCode.VALIDATION_INVALID, 'file')
                    checksum.update(chunk)
                    destination.write(chunk)
            identity = checksum.hexdigest()
        else:
            identity = str(identifier(asset_id))
        digest = fingerprint([action, product_id, revision, identity, alt])
        old = replay(user, reference, digest)
        if old:
            return projection(old.asset, alt, old.product.saleor_id), False
        if action == 'UPLOAD':
            info = normalize(source, output, maximum,
                             limits={'image_max_pixels': 16_000_000, 'video_max_seconds': 999_999_999})
        published = None
        committed = False
        try:
            with ExitStack() as locks:
                with transaction.atomic(durable=True):
                    user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
                    if not user.is_active:
                        raise DomainError(ErrorCode.AUTH_REQUIRED)
                    old = replay(user, reference, digest)
                    if old:
                        return projection(old.asset, alt, old.product.saleor_id), False
                    product = locked_product(user, product_id, revision)
                    if action != 'REMOVE' and product.asset_references.count() >= settings.POLICY['products']['max_images']:
                        raise DomainError(ErrorCode.VALIDATION_INVALID, 'file')
                    # A product edit requiring approval must use the existing native
                    # unpublication recovery path before publishing local media.
                    if (not platform_admin(user) and product.desired_published
                            and settings.POLICY['products']['seller_publication'] == 'APPROVAL_REQUIRED'):
                        raise DomainError(ErrorCode.CONFLICT, 'desiredPublished',
                                          message='Unpublish and synchronize this product before editing local media.')
                    locks.enter_context(publication_lock())
                    if action == 'UPLOAD':
                        key = namespace + '/' + uuid.uuid4().hex + '.bin'
                        with output.open('rb') as processed:
                            os.fsync(processed.fileno())
                        published = path_for(key)
                        os.replace(output, published)
                        os.chmod(published, 0o600)
                        fd = os.open(published.parent, os.O_RDONLY | os.O_DIRECTORY)
                        try:
                            os.fsync(fd)
                        finally:
                            os.close(fd)
                        asset = Asset.objects.create(owner=user, storage_key=key, **info)
                    else:
                        asset = Asset.objects.select_for_update().filter(pk=identity, purged_at__isnull=True).first()
                        if asset is None:
                            raise DomainError(ErrorCode.NOT_FOUND)
                        if action == 'ATTACH' and asset.owner_id != user.pk and not platform_admin(user):
                            raise DomainError(ErrorCode.NOT_FOUND)
                    if action == 'REMOVE':
                        if not Reference.objects.filter(product=product, asset=asset).exists():
                            raise DomainError(ErrorCode.NOT_FOUND)
                        Reference.objects.filter(product=product, asset=asset).delete()
                    else:
                        _, created = Reference.objects.get_or_create(product=product, asset=asset, defaults={'alt': alt})
                        if not created:
                            raise DomainError(ErrorCode.CONFLICT, 'assetId')
                    Command.objects.create(actor=user, client_reference=reference, digest=digest,
                                           asset=asset, product=product, action=action)
                    product.revision += 1
                    product.updated_by = user
                    product.save(update_fields=['revision', 'updated_by', 'updated_at'])
                committed = True
        finally:
            if published and not committed:
                try:
                    published.unlink(missing_ok=True)
                except OSError:
                    pass
        return projection(asset, alt, product.saleor_id), True


def detach(product):
    """Caller holds the product row, after a confirmed native product deletion."""
    Reference.objects.filter(product=product).delete()


def open_media(request, asset_id):
    asset = Asset.objects.filter(pk=asset_id, purged_at__isnull=True).first()
    if asset is None:
        raise DomainError(ErrorCode.NOT_FOUND)
    references = Reference.objects.filter(asset=asset).select_related('product__store__owner')
    user = request.user
    permitted = False
    if user.is_authenticated and user.is_active:
        private = references if platform_admin(user) else references.filter(product__store__owner=user)
        permitted = private.exists()
    if not permitted:
        # The public native ID selects exactly one proof read. A shared asset
        # never causes an unbounded series of upstream requests.
        native_id = request.GET.get('product', '')
        reference = references.filter(product__saleor_id=native_id).first() if native_id else None
        if reference is not None:
            from apps.commerce.availability import allowed
            from .schema import CatalogQuery
            product = reference.product
            if allowed(product) and CatalogQuery.resolve_product(None, None, native_id) is not None:
                fresh = ManagedProduct.objects.select_related('store__owner').get(pk=product.pk)
                permitted = allowed(fresh) and Reference.objects.filter(pk=reference.pk).exists()
    if not permitted:
        raise DomainError(ErrorCode.NOT_FOUND)
    try:
        fd = os.open(path_for(asset.storage_key), os.O_RDONLY | os.O_NOFOLLOW)
        file = os.fdopen(fd, 'rb')
        facts = os.fstat(fd)
        if not stat.S_ISREG(facts.st_mode) or facts.st_size != asset.size:
            file.close()
            raise OSError()
    except OSError:
        raise DomainError(ErrorCode.NOT_FOUND) from None
    return asset, file


def prune():
    """Retry unreferenced objects and age-qualified orphan files in bounded batches."""
    result = {'purged': 0, 'failed': 0}
    ids = list(Asset.objects.filter(purged_at__isnull=True, references__isnull=True)
               .order_by(F('cleanup_attempted_at').asc(nulls_first=True), 'created_at').values_list('pk', flat=True)[:50])
    for identity in ids:
        try:
            with transaction.atomic():
                asset = Asset.objects.select_for_update().get(pk=identity)
                with publication_lock():
                    if asset.references.exists() or asset.purged_at:
                        continue
                    path_for(asset.storage_key).unlink(missing_ok=True)
                    asset.purged_at = timezone.now()
                    asset.save(update_fields=['purged_at'])
            result['purged'] += 1
        except (OSError, DomainError):
            Asset.objects.filter(pk=identity).update(cleanup_attempted_at=timezone.now())
            result['failed'] += 1
    # Missing metadata after a process crash is recoverable independently of SQL.
    cutoff = (timezone.now() - timedelta(hours=24)).timestamp()
    with publication_lock():
        for namespace in ('uploads/products', 'fuzcake/uploads/products'):
            for entry in folder(namespace).iterdir():
                if entry.is_dir() and not entry.is_symlink() and entry.name.startswith('.incoming-'):
                    if entry.stat().st_mtime < cutoff:
                        try:
                            fd = os.open(entry / 'lease', os.O_RDWR | os.O_NOFOLLOW)
                            try:
                                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                shutil.rmtree(entry)
                            finally:
                                os.close(fd)
                        except FileNotFoundError:
                            shutil.rmtree(entry, ignore_errors=True)
                        except (OSError, BlockingIOError):
                            pass
                    continue
                if not entry.is_file() or entry.is_symlink() or not KEY.fullmatch(namespace + '/' + entry.name):
                    continue
                if entry.stat().st_mtime < cutoff and not Asset.objects.filter(storage_key=namespace + '/' + entry.name).exists():
                    entry.unlink(missing_ok=True)
    return result
