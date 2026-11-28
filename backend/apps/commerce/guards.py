# SPDX-License-Identifier: AGPL-3.0-only
"""One centralized guard for cart/checkout writes during an uncertain placement."""
from apps.core.errors import DomainError, ErrorCode
from .models import OrderPlacement


def ensure_cart_mutable(user):
    """Caller holds the account lock; do not release checkout state on uncertain outcomes."""
    if OrderPlacement.objects.filter(user=user,state__in=['SUBMITTING','UNKNOWN']).exists():
        raise DomainError(ErrorCode.ORDER_OUTCOME_UNKNOWN)
