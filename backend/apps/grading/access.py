# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit fuzcake grading delegation while preserving the actual authenticated actor.

Only the dedicated admin owner-action adapter installs this context. Public owner
APIs never accept a selector and request.user is never replaced. Business records
keep the real owner; source audit events keep the real operator.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings

from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Persona

_delegation = ContextVar('grading_owner_delegation', default=None)


def fuzcake_operator(user, owner_id):
    """Grant a scoped exception only to a provisioned, explicitly privileged admin."""
    if (not settings.FUZCAKE_ENABLED or not settings.POLICY['grading_journey']['fuzcake_delegation_enabled']
            or not user.is_active or user.role != 'ADMIN'):
        return False
    if not user.has_perm('grading.operate_fuzcake_grading'):
        return False
    required = {user.pk, owner_id}
    return set(Persona.objects.filter(user_id__in=required).values_list('user_id', flat=True)) == required


def self_forbidden(user, owner_id):
    return owner_id == user.pk and not fuzcake_operator(user, owner_id)


def owner(user):
    context = _delegation.get()
    if context is None:
        return user
    if context['actor_id'] != user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    target = User.objects.filter(pk=context['owner_id'], is_active=True).first()
    if target is None or not fuzcake_operator(user, target.pk):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return target


def acceptance_capacity():
    """Identify explicit delegation without claiming that the owner clicked consent."""
    return 'DELEGATED_OWNER' if _delegation.get() is not None else None


def require_target(submission):
    require_target_id(submission.pk)


def require_target_id(submission_id):
    context = _delegation.get()
    if context is not None and submission_id != context['submission_id']:
        raise DomainError(ErrorCode.NOT_FOUND, 'submissionId')


@contextmanager
def delegated(user, submission):
    """Bind one authorized owner action; always clear the context after execution."""
    if not fuzcake_operator(user, submission.owner_id):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    token = _delegation.set(dict(actor_id=user.pk, owner_id=submission.owner_id, submission_id=submission.pk))
    try:
        yield
    finally:
        _delegation.reset(token)


@contextmanager
def delegated_creation(user, target):
    """Allow intake creation only; no existing submission matches this context."""
    if not target.is_active or not fuzcake_operator(user, target.pk):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    token = _delegation.set(dict(actor_id=user.pk, owner_id=target.pk, submission_id=None))
    try:
        yield
    finally:
        _delegation.reset(token)
