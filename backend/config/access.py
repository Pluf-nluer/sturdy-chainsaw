# SPDX-License-Identifier: AGPL-3.0-only
"""Resolve optional ngrok access from one deployer-supplied HTTPS origin."""
import ipaddress
import re
from urllib.parse import urlsplit
from django.core.exceptions import ImproperlyConfigured


def parse_endpoint(raw):
    """Normalize an optional public HTTPS origin; never perform network discovery.

    Args:
        raw: Empty disables tunnel support. Otherwise a single HTTPS origin with
            a DNS host, no credentials, query, fragment or non-root path.
    Returns:
        tuple[str, str]: Canonical origin and hostname, or two empty strings.
    Raises:
        ImproperlyConfigured: Invalid or local-only endpoint configuration.
    """
    if not raw:
        return '', ''
    try:
        if raw != raw.strip() or any(char.isspace() for char in raw) or any(char in raw for char in ('?', '#', '\\')):
            raise ValueError('Whitespace is not allowed')
        parsed = urlsplit(raw)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None
                or parsed.path not in ('', '/') or parsed.query or parsed.fragment
                or parsed.port not in (None, 443) or not host or len(host) > 253):
            raise ValueError('Expected an HTTPS origin')
        if not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                   for label in host.split('.')) or '.' not in host:
            raise ValueError('Expected a DNS hostname')
        if host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('Local hosts cannot be tunnel endpoints')
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError('IP endpoints are not supported')
        return 'https://' + host, host
    except ValueError as error:
        raise ImproperlyConfigured('NGROK_ENDPOINT must be a public HTTPS origin, for example https://example.ngrok-free.app') from error


def configure_access(namespace, environ):
    """Apply scoped tunnel defaults to Django settings, preserving normal local mode.

    The ngrok agent is managed by the deployer. Application configuration does
    not start an agent, require its token, or expose Saleor's management API.
    """
    origin, host = parse_endpoint(environ.get('NGROK_ENDPOINT', ''))
    namespace['NGROK_ENDPOINT'] = origin
    namespace['NGROK_HOST'] = host
    namespace['SECURE_PROXY_SSL_HEADER'] = None
    namespace['USE_X_FORWARDED_HOST'] = False
    if not origin:
        return
    if any('*' in value or value.startswith('.') for value in namespace['ALLOWED_HOSTS']):
        raise ImproperlyConfigured('Tunnel mode requires exact DJANGO_ALLOWED_HOSTS entries without wildcards')
    if any('*' in value for value in namespace['CSRF_TRUSTED_ORIGINS']):
        raise ImproperlyConfigured('Tunnel mode does not accept wildcard CSRF origins')
    namespace['ALLOWED_HOSTS'] = list(dict.fromkeys(namespace['ALLOWED_HOSTS'] + [host]))
    namespace['CSRF_TRUSTED_ORIGINS'] = list(dict.fromkeys(namespace['CSRF_TRUSTED_ORIGINS'] + [origin]))
    namespace['SESSION_COOKIE_SECURE'] = True
    namespace['CSRF_COOKIE_SECURE'] = True
    # Never expose Django debug tracebacks or GraphiQL merely by enabling a tunnel.
    namespace['DEBUG'] = False
