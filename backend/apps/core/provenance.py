# SPDX-License-Identifier: AGPL-3.0-only
"""Separate actual operator records from retained demonstrations without relabeling history."""
import uuid
from django.conf import settings
from .errors import DomainError, ErrorCode

MODES=('DEMO','MANUAL')


def validate(mode):
    if mode not in MODES:raise DomainError(ErrorCode.VALIDATION_INVALID,'mode')


def gate(mode):
    validate(mode)
    if mode=='MANUAL' and not settings.POLICY['manual_operations']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def ack(value):
    if value is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED,'operationsConfirmed')


def require(row,mode):
    validate(mode)
    if row.mode!=mode:raise DomainError(ErrorCode.WORKFLOW_MODE)


def bind(value,mode,evidence=None):
    validate(mode)
    return value if mode=='DEMO' else ['MANUAL',value,str(evidence) if evidence else None]


def evidence(value,mode):
    if mode=='DEMO':return None
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'evidenceReference') from None
