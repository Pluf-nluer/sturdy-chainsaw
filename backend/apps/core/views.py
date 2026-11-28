# SPDX-License-Identifier: AGPL-3.0-only
from django.http import JsonResponse
from django.db import connection
from django.middleware.csrf import get_token
from redis import Redis
from django.conf import settings

def live(request):
    """Return process liveness without depending on external services."""
    return JsonResponse({"status": "ok"})

def ready(request):
    """Probe database and cache without revealing dependency exceptions."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2, socket_timeout=2).ping()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})

def csrf(request):
    """Issue a CSRF token and cookie for subsequent session-authenticated POSTs."""
    response = JsonResponse({"csrfToken": get_token(request)})
    response["Cache-Control"] = "no-store"
    return response


def activity_placeholder(request):
    """Reserved activity API: deliberately accepts and persists no event data."""
    from django.http import JsonResponse
    return JsonResponse({"error": {"code": "FEATURE_UNAVAILABLE", "severity": "ERROR",
                                  "message": "This legacy route does not collect events. Use the explicit activity API endpoints."}}, status=501)


def csrf_failure(request, reason=''):
    """Return a safe CSRF error without echoing origin, cookie or secret details."""
    return JsonResponse({'error': {'code': 'CSRF_FAILED', 'severity': 'ERROR',
                                  'message': 'Refresh the CSRF token and retry the request.'}}, status=403)


def platform_configuration(request):
    """Return only allowlisted presentation settings, never setup credentials."""
    from django.views.decorators.http import require_GET

    @require_GET
    def respond(request):
        policy = settings.EXPERIENCE
        return JsonResponse({
            'name': policy['PLATFORM_NAME'],
            'fuzcakeEnabled': settings.FUZCAKE_ENABLED,
            'reviewWindowDays': policy['PRODUCT_REVIEW_WINDOW_DAYS'],
            'mediaMaxFileSizeMb': policy['MEDIA_MAX_FILE_SIZE_MB'],
            'messageMediaRetentionDays': policy['MESSAGE_MEDIA_RETENTION_DAYS'],
        })
    return respond(request)
