# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded HTTPS image ingestion into the local fuzcake upload area."""
import hashlib
import os
import tempfile
import warnings
from io import BytesIO
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from PIL import Image
from django.conf import settings
from django.core.management.base import CommandError
from apps.catalog.admin_client import NoRedirect

opener = build_opener(NoRedirect())


def valid_url(url):
    """Accept only the supplied publisher host; never follow a redirect."""
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == 'https' and parsed.hostname == 'cookierunbraverse.com'
                and parsed.port in (None, 443) and not parsed.username and not parsed.password)
    except (ValueError, TypeError):
        return False


def canonical_image(content):
    """Decode a bounded still image, strip metadata and encode a JPEG for Saleor."""
    maximum = settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB'] * 1024 * 1024
    if not content or len(content) > maximum:
        raise ValueError('Image size is outside the permitted range.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format not in ('JPEG', 'PNG', 'WEBP') or image.width * image.height > 40000000:
                    raise ValueError('Unsupported image content.')
                image.load()
                canvas = Image.new('RGB', image.size, 'white')
                rgba = image.convert('RGBA')
                canvas.paste(rgba, mask=rgba.getchannel('A'))
                output = BytesIO()
                canvas.save(output, format='JPEG', quality=90)
                value = output.getvalue()
                if len(value) > maximum:
                    raise ValueError('The prepared image is too large.')
                return value
        except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
            raise ValueError('The source does not contain a supported image.') from error


def cached_image(url):
    """Return validated local bytes, fetching once if no cache exists; no credentials sent."""
    if not valid_url(url):
        raise CommandError('The source image must use the approved publisher HTTPS host.')
    root = Path(settings.MEDIA_ROOT).resolve() / 'fuzcake' / 'uploads' / 'source-images'
    if root.is_symlink() or not root.resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()):
        raise CommandError('The fuzcake image directory must remain inside the media directory.')
    root.mkdir(parents=True, exist_ok=True)
    target = root / (hashlib.sha256(url.encode()).hexdigest() + '.jpg')
    if target.is_symlink():
        raise CommandError('The cached source image must be a regular local file.')
    maximum = settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB'] * 1024 * 1024
    if target.exists():
        try:
            if target.stat().st_size > maximum:
                raise ValueError()
            content = target.read_bytes()
            canonical_image(content)
            return content
        except (OSError, ValueError):
            raise CommandError('A cached fuzcake image is damaged. Restore or remove that file after review; no replacement was downloaded.') from None
    try:
        request = Request(url, headers={'User-Agent': 'fuzzy-pancake-fuzcake-importer/1'})
        with opener.open(request, timeout=20) as response:
            content = response.read(maximum + 1)
        content = canonical_image(content)
    except (URLError, OSError, ValueError, TimeoutError):
        raise CommandError('The source image could not be downloaded and verified. Check the publisher connection and retry the import later; no placeholder was stored.') from None
    descriptor, temporary = tempfile.mkstemp(prefix='.source-image-', dir=root)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return content
