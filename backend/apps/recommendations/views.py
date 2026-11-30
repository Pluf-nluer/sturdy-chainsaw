# SPDX-License-Identifier: AGPL-3.0-only
"""REST API views for the recommendations app.

Endpoints:
  GET  /api/recommendations/          — fetch cached recommendations for the caller
  POST /api/recommendations/refresh/  — recompute recommendations for the caller

Both endpoints require an authenticated session. The user must have given
activity-collection consent; without it the cache will be empty and the response
will indicate that gracefully (empty items list, not an error).
"""
import logging
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from . import services

logger = logging.getLogger(__name__)


def _int_param(request, name, default, maximum):
    raw = request.GET.get(name)
    if raw is None:
        return default
    if not raw.isdigit() or not 1 <= int(raw) <= maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, name)
    return int(raw)


@never_cache
def recommendations(request):
    """GET  — return the caller's recommendation list from cache.
       POST — trigger a fresh recompute, then return the updated list.
    """
    if request.method not in ('GET', 'POST'):
        response = JsonResponse(
            {'ok': False, 'error': DomainError(ErrorCode.METHOD_NOT_ALLOWED).as_dict()},
            status=405,
        )
        response['Allow'] = 'GET, POST'
        return response

    try:
        user = require_user(request)

        if request.method == 'POST':
            summary = services.refresh(user)
            return JsonResponse({'ok': True, **summary}, status=200)

        # GET — read from cache (cold-start recompute if empty)
        limit = _int_param(request, 'limit', services.DEFAULT_LIMIT, services.MAX_LIMIT)
        data = services.fetch(user, limit=limit)
        return JsonResponse({'ok': True, **data}, status=200)

    except DomainError as error:
        status_map = {
            ErrorCode.AUTH_REQUIRED: 401,
            ErrorCode.AUTH_FORBIDDEN: 403,
            ErrorCode.FEATURE_DISABLED: 403,
            ErrorCode.VALIDATION_INVALID: 400,
        }
        status = status_map.get(error.code, 400)
        return JsonResponse({'ok': False, 'error': error.as_dict()}, status=status)
    except Exception as exc:
        logger.error('Recommendations request failed (%s)', type(exc).__name__)
        return JsonResponse(
            {'ok': False, 'error': DomainError(ErrorCode.INTERNAL_ERROR).as_dict()},
            status=500,
        )
