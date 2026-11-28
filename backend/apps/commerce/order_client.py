# SPDX-License-Identifier: AGPL-3.0-only
"""Fixed order-service transport with a separate app token and exact decimal JSON parsing."""
import json
import logging
import re
import socket
from decimal import Decimal
from http.client import IncompleteRead
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from django.conf import settings
from apps.catalog.admin_client import NoRedirect
from apps.core.errors import DomainError, ErrorCode


logger=logging.getLogger(__name__)


def operation_name(document):
    match=re.search(r'\{\s*([A-Za-z_][A-Za-z0-9_]*)', document)
    return match.group(1) if match else 'unknown'


def log_graphql_errors(document, errors):
    # Only codes/field paths from our fixed documents; never upstream messages,
    # variables, headers, response bodies or exception traces containing PII.
    for error in errors[:5] if isinstance(errors,list) else []:
        if not isinstance(error,dict):continue
        extensions=error.get('extensions') if isinstance(error.get('extensions'),dict) else {}
        exception=extensions.get('exception') if isinstance(extensions.get('exception'),dict) else {}
        raw=extensions.get('code') or exception.get('code')
        code=raw if isinstance(raw,str) and raw in {'PermissionDenied','PERMISSION_DENIED','GRAPHQL_VALIDATION_FAILED',
            'GraphQLError','INTERNAL_SERVER_ERROR','FORBIDDEN','UNAUTHENTICATED','JWTExpired','ExpiredSignatureError'} else 'UNSPECIFIED'
        path=error.get('path') or []
        allowed=set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*',document))
        fields=[part for part in path if isinstance(part,str) and part in allowed] if isinstance(path,list) else []
        logger.warning('Order provider operation=%s graphql_code=%s path=%s',operation_name(document),code,'.'.join(fields[:10]) or 'request')


def query(document,variables):
    """No redirects, arbitrary endpoint/token input or automatic HTTP write retry."""
    token=settings.SALEOR_ORDERS_APP_TOKEN
    if not token:raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    request=Request(settings.SALEOR_API_URL,data=json.dumps({'query':document,'variables':variables}).encode(),
        headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
    try:
        with build_opener(NoRedirect()).open(request,timeout=settings.SALEOR_TIMEOUT_SECONDS) as response:
            raw=response.read(settings.SALEOR_RESPONSE_MAX_BYTES+1)
        if len(raw)>settings.SALEOR_RESPONSE_MAX_BYTES:raise ValueError('Oversized order response')
        data=json.loads(raw,parse_float=Decimal)
        if isinstance(data,dict) and data.get('errors'):log_graphql_errors(document,data['errors'])
        if not isinstance(data,dict) or data.get('errors') or not isinstance(data.get('data'),dict):raise ValueError('Invalid order response')
        return data['data']
    except HTTPError as error:
        logger.warning('Order provider operation=%s http_status=%s',operation_name(document),error.code)
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
    except (URLError,socket.timeout,TimeoutError,ConnectionError,OSError,IncompleteRead):
        logger.warning('Order provider operation=%s network_failure',operation_name(document))
        raise DomainError(ErrorCode.UPSTREAM_NETWORK) from None
    except (ValueError,UnicodeError):raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
