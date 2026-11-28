# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded store branding images, with atomic metadata/bytes and guarded delivery."""
import base64
import binascii
import hashlib
import io
import unicodedata
import warnings
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.urls import reverse
from PIL import Image, ImageOps, UnidentifiedImageError
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.catalog.management import platform_admin
from apps.core.errors import DomainError, ErrorCode
from .models import Store, StoreLogo


def revision(value):
    if type(value) is not int or value < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')


def owner_store(request, lock=False):
    """The command has no store ID input; even admins modify only their own logo."""
    actor = require_user(request)
    users = User.objects.select_for_update() if lock else User.objects
    actor = users.get(pk=actor.pk)
    if not actor.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if actor.role != 'SELLER' and not platform_admin(actor):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    stores = Store.objects.select_for_update() if lock else Store.objects
    store = stores.filter(owner=actor).first()
    if store is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'store')
    if lock:
        from .models import StoreClosure
        if StoreClosure.objects.filter(store=store).exists():
            raise DomainError(ErrorCode.CONFLICT, 'storeId')
    return store


def normalized_alt(value):
    maximum = settings.POLICY['stores']['logo_alt_max_length']
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'alt')
    value = unicodedata.normalize('NFC', value).strip()
    if len(value) > maximum or any(unicodedata.category(c) == 'Cc' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'alt')
    return value


def normalize_image(value):
    """Decode JPEG/PNG, bound dimensions, strip metadata and encode a small RGB JPEG.

    Input is strict raw base64, without a data URL, filename, path or fetched URL.
    EXIF orientation is applied before metadata is discarded. Alpha becomes white;
    animated/multi-frame images and any decode/size failure are rejected.
    """
    policy = settings.POLICY['stores']
    limit = policy['logo_input_max_bytes']
    if not isinstance(value, str) or len(value) > ((limit + 2) // 3) * 4:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'imageBase64')
    try:
        raw = base64.b64decode(value, validate=True)
        if not raw or len(raw) > limit:
            raise ValueError('Invalid image byte length')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in ('JPEG', 'PNG') or getattr(source, 'n_frames', 1) != 1:
                    raise ValueError('Only single-frame JPEG and PNG are supported')
                if source.width * source.height > policy['logo_max_pixels']:
                    raise ValueError('Image dimensions exceed the pixel budget')
                source.load()
                oriented = ImageOps.exif_transpose(source)
                oriented.thumbnail((policy['logo_max_side'], policy['logo_max_side']), Image.Resampling.LANCZOS)
                rgba = oriented.convert('RGBA')
                # A fresh image carries no source EXIF, ICC profile, text chunks or filenames.
                clean = Image.new('RGB', rgba.size, 'white')
                clean.paste(rgba, mask=rgba.getchannel('A'))
                output = io.BytesIO()
                clean.save(output, format='JPEG', quality=85, optimize=True)
                result = output.getvalue()
                if len(result) > policy['logo_max_bytes']:
                    raise ValueError('Normalized image exceeds the byte budget')
                return result
    except (ValueError, binascii.Error, OSError, SyntaxError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'imageBase64') from None


def upload(request, expected_revision, image_base64, alt=''):
    """Validate before the transaction, then recheck ownership/revision under row locks."""
    revision(expected_revision)
    preview = owner_store(request)
    if preview.is_suspended:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if preview.logo_revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if not settings.POLICY['stores']['logo_uploads_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    alt = normalized_alt(alt)
    data = normalize_image(image_base64)
    digest = hashlib.sha256(data).hexdigest()
    with transaction.atomic():
        store = owner_store(request, lock=True)
        if store.is_suspended:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        if store.logo_revision != expected_revision:
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        if store.logo_digest == digest and store.logo_alt == alt and StoreLogo.objects.filter(store=store).exists():
            return store, False
        StoreLogo.objects.update_or_create(store=store, defaults={'content': data})
        store.logo_digest, store.logo_alt = digest, alt
        store.logo_revision += 1
        store.save(update_fields=['logo_digest', 'logo_alt', 'logo_revision', 'updated_at'])
    return store, True


@transaction.atomic
def delete(request, expected_revision):
    """Remove the owner's branding even while uploads are disabled or the shop is suspended."""
    revision(expected_revision)
    store = owner_store(request, lock=True)
    if store.logo_revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if not store.logo_digest:
        return store, False
    StoreLogo.objects.filter(store=store).delete()
    store.logo_digest, store.logo_alt = '', ''
    store.logo_revision += 1
    store.save(update_fields=['logo_digest', 'logo_alt', 'logo_revision', 'updated_at'])
    return store, True


def logo_url(store):
    """Return a relative current-revision URL; the HTTP view rechecks access on every read."""
    if not store.logo_digest:
        return None
    return reverse('store-logo', kwargs={'store_id': store.pk, 'logo_revision': store.logo_revision})


def response(status=200, content=b'', digest=None, method='GET'):
    result = HttpResponse(content if method != 'HEAD' else b'', status=status, content_type='image/jpeg')
    result['Cache-Control'] = 'private, no-store'
    result['X-Content-Type-Options'] = 'nosniff'
    result['Content-Security-Policy'] = "default-src 'none'; sandbox"
    if digest:
        result['ETag'] = '"' + digest + '"'
    return result


def serve(request, store_id, logo_revision):
    """GET/HEAD only; hide stale, removed or unauthorized images with the same 404."""
    if request.method not in ('GET', 'HEAD'):
        result = response(status=405)
        result['Allow'] = 'GET, HEAD'
        return result
    # Django path converters do not enforce the signed 64-bit database bound.
    if store_id > 9223372036854775807 or logo_revision > 2147483647:
        return response(status=404)
    # One SQL snapshot keeps content, revision and visibility consistent during
    # replacements. Separate metadata/content queries could mix two revisions.
    blob = StoreLogo.objects.select_related('store__owner').filter(
        store_id=store_id, store__logo_revision=logo_revision).first()
    if blob is None or not blob.store.logo_digest:
        return response(status=404)
    store = blob.store
    public = store.is_active and not store.is_suspended and store.owner.is_active
    user = request.user
    private = user.is_authenticated and user.is_active and (user.pk == store.owner_id or platform_admin(user))
    if not public and not private:
        return response(status=404)
    etag = f'{store.logo_digest}-{store.logo_revision}'
    # Do not return 304 or public cache directives: every access must recheck moderation.
    result = response(content=bytes(blob.content), digest=etag, method=request.method)
    result['Content-Length'] = str(len(blob.content))
    result['Content-Disposition'] = f'inline; filename="store-{store.pk}-logo.jpg"'
    return result
