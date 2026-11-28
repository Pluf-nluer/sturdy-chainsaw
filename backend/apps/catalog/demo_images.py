# SPDX-License-Identifier: AGPL-3.0-only
"""Official-source snapshots and bounded downloads with persistent cache."""
import hashlib
import json
from http.client import IncompleteRead
from io import BytesIO
import os
from pathlib import Path
import socket
import ssl
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from PIL import Image
from django.conf import settings
from django.core.management.base import CommandError


class NoImageRedirect(HTTPRedirectHandler):
    """Reject redirects before contacting an unreviewed destination."""

    def redirect_request(self, *args, **kwargs):
        return None


urlopen = build_opener(NoImageRedirect()).open
BUNDLE_ROOT = Path(__file__).parent / 'fixtures' / 'demo_images'


def bundled_image(url):
    """Read the exact source snapshot; reject a missing entry or hash mismatch.

    The manifest records provenance and a digest of downloaded bytes. It is an
    integrity check for the distributed snapshot, not a publisher signature.
    """
    try:
        manifest = json.loads((BUNDLE_ROOT / 'manifest.json').read_text())
        if manifest['version'] != 1:
            raise ValueError('Unsupported manifest')
        records = [row for row in manifest['assets'] if row['image_url'] == url]
        if len(records) != 1:
            raise ValueError('Missing or duplicate source')
        record = records[0]
        filename = hashlib.sha256(url.encode()).hexdigest() + '.jpg'
        with (BUNDLE_ROOT / filename).open('rb') as stream:
            content = stream.read(settings.DEMO_IMAGE_MAX_BYTES + 1)
        validate_jpeg(content)
        if record['size_bytes'] != len(content) or record['sha256'] != hashlib.sha256(content).hexdigest():
            raise ValueError('Snapshot digest mismatch')
        return content
    except (OSError, ValueError, KeyError, TypeError):
        raise CommandError('IMAGE_BUNDLE_INVALID: Official image snapshot is missing, invalid or exceeds DEMO_IMAGE_MAX_BYTES. Restore the complete source archive and rebuild, or explicitly use DEMO_IMAGE_MODE=NETWORK_ONLY. No network fallback or placeholder was used.') from None


def persist_image(cache, target, content):
    """Atomically save only validated bytes; leave existing cache intact on failure."""
    try:
        descriptor, temporary = tempfile.mkstemp(prefix='.download-', dir=cache)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(content)
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError:
        raise CommandError('IMAGE_CACHE_IO: Cannot persist the image; check volume permissions.') from None


def validate_jpeg(content):
    """Check encoded byte and decoded pixel bounds, format and full JPEG decode."""
    if len(content) > settings.DEMO_IMAGE_MAX_BYTES:
        raise ValueError('IMAGE_TOO_LARGE')
    if not content.startswith(b'\xff\xd8\xff'):
        raise ValueError('IMAGE_INVALID_JPEG')
    try:
        with Image.open(BytesIO(content)) as image:
            if image.format != 'JPEG' or image.width * image.height > 40000000:
                raise ValueError('IMAGE_INVALID_JPEG')
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError('IMAGE_INVALID_JPEG') from error
    return content


def retry_after(value):
    """Parse delta seconds or HTTP date; return None for a malformed header."""
    if not value:
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return max(0, (date - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


def fetch_image(url, report):
    """Prepare an allowlisted image from cache/snapshot or bounded network fetch.

    Cache keys derive from source URLs. Cache contents are checked again on every
    process invocation. No credentials, provider body or proxy URL enter diagnostics.
    Retry-After beyond the wait cap stops the command instead of retrying early.
    """
    cache = Path(settings.DEMO_IMAGE_CACHE_DIR)
    target = cache / (hashlib.sha256(url.encode()).hexdigest() + '.jpg')
    try:
        cache.mkdir(parents=True, exist_ok=True)
        if target.exists():
            with target.open('rb') as stream:
                content = stream.read(settings.DEMO_IMAGE_MAX_BYTES + 1)
            try:
                validate_jpeg(content)
            except ValueError:
                report(f'Image cache invalid; downloading again: {url}')
            else:
                report(f'Image cache hit: {url}')
                return content
    except OSError:
        raise CommandError('IMAGE_CACHE_IO: Cannot read/create the demo image cache; check volume permissions.') from None
    if settings.DEMO_IMAGE_MODE == 'PACKAGED_FIRST':
        content = bundled_image(url)
        persist_image(cache, target, content)
        report(f'Using verified official image snapshot: {url}')
        return content
    for attempt in range(1, settings.DEMO_IMAGE_ATTEMPTS + 1):
        code, retryable, wait = 'IMAGE_NETWORK', True, None
        report(f'Fetching image {attempt}/{settings.DEMO_IMAGE_ATTEMPTS}: {url}')
        try:
            request = Request(url, headers={'User-Agent': settings.DEMO_IMAGE_USER_AGENT, 'Accept': 'image/jpeg'})
            with urlopen(request, timeout=settings.DEMO_IMAGE_TIMEOUT_SECONDS) as response:
                if response.geturl() != url:
                    raise ValueError('IMAGE_REDIRECT_REJECTED')
                content = validate_jpeg(response.read(settings.DEMO_IMAGE_MAX_BYTES + 1))
            persist_image(cache, target, content)
            return content
        except HTTPError as error:
            code = f'IMAGE_HTTP_{error.code}'
            retryable = error.code in (408, 429, 500, 502, 503, 504)
            wait = retry_after(error.headers.get('Retry-After')) if error.headers else None
            error.close()
        except ValueError as error:
            code = str(error) if str(error) in ('IMAGE_TOO_LARGE', 'IMAGE_INVALID_JPEG', 'IMAGE_REDIRECT_REJECTED') else 'IMAGE_INVALID_RESPONSE'
            retryable = False
        except (URLError, OSError, IncompleteRead) as error:
            reason = error.reason if isinstance(error, URLError) else error
            if isinstance(reason, ssl.SSLCertVerificationError):
                code, retryable = 'IMAGE_TLS_CERTIFICATE', False
            elif isinstance(reason, (socket.timeout, TimeoutError)):
                code = 'IMAGE_TIMEOUT'
            elif isinstance(reason, socket.gaierror):
                code = 'IMAGE_DNS'
        if wait is not None and wait > settings.DEMO_IMAGE_RETRY_MAX_WAIT_SECONDS:
            raise CommandError(f'{code}: {url}; Retry-After requires {int(wait) + 1}s. Wait before rerunning sample catalog. No placeholder was substituted.') from None
        if not retryable or attempt == settings.DEMO_IMAGE_ATTEMPTS:
            hint = {
                'IMAGE_HTTP_403': 'Check the identifying DEMO_IMAGE_USER_AGENT and outbound proxy/access policy.',
                'IMAGE_HTTP_404': 'The reviewed source may have moved; report this source URL.',
                'IMAGE_HTTP_429': 'Wikimedia is rate limiting this request. Use DEMO_IMAGE_MODE=PACKAGED_FIRST and rebuild, or wait before fetching again; increasing the timeout does not resolve rate limiting.',
                'IMAGE_TLS_CERTIFICATE': 'Check container CA certificates and any TLS-inspecting proxy; do not disable TLS verification.',
                'IMAGE_TOO_LARGE': 'Review DEMO_IMAGE_MAX_BYTES before increasing its bound.',
            }.get(code, 'Check container DNS/outbound HTTPS, timeout and source availability.')
            raise CommandError(f'{code}: {url}; attempts={attempt}. {hint} No placeholder was substituted. Rerun sample catalog to resume.') from None
        delay = max(wait or 0, min(settings.DEMO_IMAGE_RETRY_MAX_WAIT_SECONDS, settings.DEMO_IMAGE_RETRY_BASE_SECONDS * 2 ** (attempt - 1)))
        report(f'{code}; retrying in {delay:g}s.')
        time.sleep(delay)
