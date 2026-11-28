# SPDX-License-Identifier: AGPL-3.0-only
"""Recognize HTTPS only for the configured tunnel host and ngrok's last header value."""
from django.conf import settings
from django.http import JsonResponse
from apps.core.errors import DomainError, ErrorCode


class TunnelAccessMiddleware:
    """Scope forwarded-protocol handling to the exact configured ngrok Host.

    Deployment contract: the agent preserves Host and appends X-Forwarded-Proto.
    Never trust X-Forwarded-Host or infer authentication from forwarding headers.
    """

    def __init__(self, get_response):
        """Store the next handler; settings remain runtime-overridable in tests."""
        self.get_response = get_response

    def __call__(self, request):
        """Reject non-HTTPS tunnel traffic; leave localhost protocol untouched."""
        host = request.get_host().lower()
        configured = settings.NGROK_HOST
        if configured and host in (configured, configured + ':443'):
            protocol = request.META.get('HTTP_X_FORWARDED_PROTO', '').split(',')[-1].strip().lower()
            if protocol != 'https':
                return JsonResponse({'error': DomainError(ErrorCode.TUNNEL_HTTPS_REQUIRED).as_dict()}, status=400)
            request.META['wsgi.url_scheme'] = 'https'
        return self.get_response(request)
