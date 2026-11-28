# SPDX-License-Identifier: AGPL-3.0-only
"""Session/CSRF protected activity endpoints with bounded JSON and safe errors."""
import json
import logging
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from . import collector

logger = logging.getLogger(__name__)
METHODS = {'config': ('GET',), 'preferences': ('PATCH',), 'events': ('POST',),
           'history': ('GET', 'DELETE'), 'statistics': ('GET',)}


def pairs(values):
    result = {}
    for key, value in values:
        if key in result:
            raise ValueError('Duplicate key')
        result[key] = value
    return result


def body(request):
    limit = collector.policy()['request_max_bytes']
    if request.content_type != 'application/json':
        raise DomainError(ErrorCode.PARAMETER_TYPE)
    raw = request.read(limit + 1)
    if len(raw) > limit:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'body')
    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Invalid constant')))
        if not isinstance(value, dict):
            raise ValueError('Expected object')
        return value
    except (ValueError, UnicodeError, RecursionError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'body') from None


@never_cache
def endpoint(request, resource):
    """Only this explicit event route writes activity; response payloads are never logged."""
    methods = METHODS[resource]
    if request.method not in methods:
        response = JsonResponse({'ok': False, 'stored': False, 'error': DomainError(ErrorCode.METHOD_NOT_ALLOWED).as_dict()}, status=405)
        response['Allow'] = ', '.join(methods)
        return response
    try:
        require_user(request)
        if any(len(request.GET.getlist(key)) != 1 for key in request.GET):
            raise DomainError(ErrorCode.VALIDATION_INVALID)
        args = request.GET.dict()
        if resource not in ('statistics', 'history') and args or resource == 'history' and request.method == 'DELETE' and args:
            raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
        status = 200
        if resource == 'config':
            value = collector.config_for(request)
        elif resource == 'preferences':
            value = collector.preferences(request, body(request))
        elif resource == 'events':
            value = collector.record(request, body(request))
            status = 201 if value['created'] else 200
        elif resource == 'statistics':
            value = collector.statistics(request, args)
        elif request.method == 'DELETE':
            value = collector.delete_history(request)
        else:
            value = collector.history(request, args)
        response = JsonResponse(dict(ok=True, **value), status=status)
    except DomainError as error:
        code = error.code
        status = {ErrorCode.AUTH_REQUIRED: 401, ErrorCode.AUTH_FORBIDDEN: 403, ErrorCode.FEATURE_DISABLED: 403,
                  ErrorCode.ACTIVITY_TYPE_DISABLED: 403, ErrorCode.ACTIVITY_CONSENT_REQUIRED: 403,
                  ErrorCode.CONFLICT: 409, ErrorCode.RATE_LIMITED: 429, ErrorCode.ACTIVITY_DATA_UNAVAILABLE: 409,
                  ErrorCode.ACTIVITY_STORAGE_BUSY: 503, ErrorCode.ACTIVITY_STORAGE_UNAVAILABLE: 503}.get(code, 400)
        response = JsonResponse(dict(ok=False, stored=False, metrics=None, error=error.as_dict(), requestId=getattr(request, 'request_id', None)), status=status)
        if code == ErrorCode.RATE_LIMITED:
            response['Retry-After'] = str(error.params['retryAfter'])
    except Exception as error:
        logger.error('Activity request failed (%s)', type(error).__name__)
        response = JsonResponse({'ok': False, 'stored': False, 'error': DomainError(ErrorCode.INTERNAL_ERROR).as_dict(), 'requestId': getattr(request, 'request_id', None)}, status=500)
    response['Cache-Control'] = 'private, no-store'
    return response
