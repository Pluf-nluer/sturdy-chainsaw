# SPDX-License-Identifier: AGPL-3.0-only
"""Fixed privileged Saleor operations; never expose credentials or arbitrary queries."""
import json
import socket
import uuid
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError, HTTPError
from django.conf import settings
from apps.core.errors import DomainError, ErrorCode


class NoRedirect(HTTPRedirectHandler):
    """Never forward the integration token to a redirect destination."""

    def redirect_request(self, *args, **kwargs):
        """Reject redirects; configure the final API URL explicitly."""
        return None


def admin_query(query, variables, image=None):
    """Execute an internal document with a bounded response and server-only app token."""
    if not settings.SALEOR_APP_TOKEN:
        raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    operation = json.dumps({'query': query, 'variables': variables}).encode()
    headers = {'Content-Type':'application/json','Authorization':'Bearer '+settings.SALEOR_APP_TOKEN}
    payload = operation
    if image is not None:
        boundary = uuid.uuid4().hex
        content_type = 'image/png' if image.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg'
        filename = 'product.png' if content_type == 'image/png' else 'product.jpg'
        chunks = []
        for name, value in [('operations',operation),('map',b'{"0":["variables.input.image"]}')]:
            chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()+value+b'\r\n')
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="0"; filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode()+image+b'\r\n')
        payload = b''.join(chunks)+f'--{boundary}--\r\n'.encode()
        headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
    request = Request(settings.SALEOR_API_URL,data=payload,headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=settings.SALEOR_TIMEOUT_SECONDS) as response:
            raw = response.read(settings.SALEOR_RESPONSE_MAX_BYTES + 1)
        if len(raw) > settings.SALEOR_RESPONSE_MAX_BYTES:
            raise ValueError('Response too large')
        body = json.loads(raw)
        if not isinstance(body, dict) or body.get('errors') or not isinstance(body.get('data'), dict):
            raise ValueError('Invalid provider response')
        return body['data']
    except HTTPError:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
    except (URLError, socket.timeout, TimeoutError, ConnectionError):
        raise DomainError(ErrorCode.UPSTREAM_NETWORK) from None
    except (ValueError, UnicodeError):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None


def mutation(field, input_type, values, selection, identity=None, image=None):
    """Apply a fixed product mutation and map safe business codes without raw messages."""
    variables = {'input': values}
    declaration, arguments = '$input:' + input_type + '!', 'input:$input'
    if identity is not None:
        variables['id'] = identity
        declaration += ',$id:ID!'
        arguments += ',id:$id'
    data = admin_query('mutation(' + declaration + '){' + field + '(' + arguments + '){errors{code field} ' + selection + '}}', variables, **({'image':image} if image is not None else {}))
    try:
        result = data[field]
        if not isinstance(result['errors'], list):
            raise ValueError('Invalid errors')
        if result['errors']:
            issue = result['errors'][0]
            code = {'UNIQUE': ErrorCode.CONFLICT, 'NOT_FOUND': ErrorCode.NOT_FOUND,
                    'REQUIRED': ErrorCode.VALIDATION_REQUIRED}.get(issue['code'], ErrorCode.VALIDATION_INVALID)
            raise DomainError(code, issue.get('field'))
        return result
    except (KeyError, TypeError, ValueError):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
