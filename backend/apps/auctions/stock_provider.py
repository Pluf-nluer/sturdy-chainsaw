# SPDX-License-Identifier: AGPL-3.0-only
"""Fixed, app-authenticated calls to the pinned native reservation adapter."""
import json
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, build_opener

from django.conf import settings
from apps.catalog.admin_client import NoRedirect
from apps.core.errors import DomainError, ErrorCode


def call(operation, reference, **values):
    """Send one bounded, fixed native operation with a private app token and sanitized errors."""
    if not settings.SALEOR_ORDERS_APP_TOKEN:
        raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    endpoint = urlsplit(settings.SALEOR_API_URL)
    if not endpoint.path.endswith('/graphql/'):
        raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    path = endpoint.path[:-len('graphql/')] + 'marketplace/auction-stock/'
    url = urlunsplit((endpoint.scheme, endpoint.netloc, path, '', ''))
    payload = json.dumps({'operation': operation, 'reference': str(reference), **values}, default=str).encode()
    request = Request(url, data=payload, headers={'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + settings.SALEOR_ORDERS_APP_TOKEN})
    try:
        with build_opener(NoRedirect()).open(request, timeout=settings.SALEOR_TIMEOUT_SECONDS) as response:
            raw = response.read(settings.SALEOR_RESPONSE_MAX_BYTES + 1)
        if len(raw) > settings.SALEOR_RESPONSE_MAX_BYTES:
            raise ValueError()
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except HTTPError as error:
        if error.code == 409:
            try:
                result=json.loads(error.read(65537))
                codes={issue.get('code') for issue in result.get('errors',[]) if isinstance(issue,dict)}
            except (ValueError,TypeError,AttributeError):
                codes=set()
            code=ErrorCode.STOCK_INSUFFICIENT if 'INSUFFICIENT_STOCK' in codes else ErrorCode.CHECKOUT_REJECTED
            raise DomainError(code, 'inventory') from None
        if error.code in (401, 403, 404):
            raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED) from None
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
    except (URLError, socket.timeout, TimeoutError, OSError):
        raise DomainError(ErrorCode.UPSTREAM_NETWORK) from None
    except (ValueError, TypeError):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
