# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded, isolated SQLite access; never fall back to the business database."""
from contextlib import contextmanager
from django.conf import settings
from django.db import DatabaseError, transaction
from apps.core.errors import DomainError, ErrorCode
from .models import ActivityNamespace


@contextmanager
def storage(write=False):
    """Namespace validation and writes share one SQLite transaction.

    IMMEDIATE transactions serialize writers, including quota and consent changes.
    Read-only operations use ordinary reads without reserving the writer lock.
    """
    from contextlib import nullcontext
    try:
        with transaction.atomic(using='activity') if write else nullcontext():
            row = ActivityNamespace.objects.filter(pk=1).first()
            if row is None or row.value != settings.ACTIVITY_ACCOUNT_NAMESPACE:
                raise DomainError(ErrorCode.ACTIVITY_STORAGE_UNAVAILABLE)
            yield
    except DatabaseError as error:
        native = getattr(error.__cause__, 'sqlite_errorcode', 0) or 0
        code = ErrorCode.ACTIVITY_STORAGE_BUSY if native & 255 in (5, 6) else ErrorCode.ACTIVITY_STORAGE_UNAVAILABLE
        raise DomainError(code) from None
