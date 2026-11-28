# SPDX-License-Identifier: AGPL-3.0-only
"""Activity access decisions; explicit recording is isolated in collector.py."""
from django.conf import settings
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode


def access_for(request, probe=True):
    """Return the caller's feature capability without accepting a user or role input.

    Both the global flag and role allowlist must permit use. Eligibility does not
    imply that events exist or that collection is enabled.
    """
    user = require_user(request)
    policy = settings.POLICY['activity']
    enabled = policy['statistics_enabled']
    roles = [role.strip() for role in policy['statistics_allowed_roles'].split(',') if role.strip()]
    available = False
    if probe and enabled and user.role in roles:
        from .storage import storage
        from .collector import retained
        with storage():
            available = retained(user).exists()
    return {'enabled': enabled, 'role': user.role, 'allowed': enabled and user.role in roles,
            'collection_enabled': policy['collection_enabled'], 'statistics_available': available}


def statistics_for(request):
    """Return an explicit failure rather than inventing empty or zero-valued metrics."""
    access = access_for(request, probe=False)
    if not access['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if not access['allowed']:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    from .collector import statistics
    from decimal import Decimal
    data = statistics(request, {})['metrics']
    def count(name):
        return data[name]['recordedCount'] if data[name] is not None else None
    duration = data['PRODUCT_VIEWING_TIME']
    return dict(interaction_count=None, search_count=count('SEARCH_HISTORY'), product_view_count=count('PRODUCT_VIEW_HISTORY'),
                product_view_seconds=Decimal(duration['recordedActiveMs'] or 0) / 1000 if duration is not None else None)
