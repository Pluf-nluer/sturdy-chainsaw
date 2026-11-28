# SPDX-License-Identifier: AGPL-3.0-only
"""Request correlation without logging query variables, credentials or payloads."""
import logging
import uuid
from contextvars import ContextVar
from django.utils.cache import patch_cache_control

_request_id = ContextVar('cxtra_request_id', default='-')


class RequestIdFilter(logging.Filter):
    """Attach the current request ID to application log records."""

    def filter(self, record):
        """Enrich records without persisting request payloads."""
        record.request_id = _request_id.get()
        return True


class RequestIdMiddleware:
    """Correlate requests and prevent private GraphQL responses from being cached."""

    def __init__(self, get_response):
        """Wrap the downstream Django handler."""
        self.get_response = get_response

    def __call__(self, request):
        """Set a server-generated request ID and isolate its logging context."""
        request.request_id = uuid.uuid4().hex
        token = _request_id.set(request.request_id)
        try:
            response = self.get_response(request)
            response['X-Request-ID'] = request.request_id
            if request.path.startswith(('/graphql/', '/auth/', '/activity/', '/api/activity/')):
                patch_cache_control(response, no_store=True)
            return response
        finally:
            _request_id.reset(token)
