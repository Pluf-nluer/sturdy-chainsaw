# SPDX-License-Identifier: AGPL-3.0-only
"""Shared provenance checks for explicit post-grading execution workflows."""
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from .models import GradingResultDecision


def confirmed_result(submission,user,action,error_code):
    """Require an owner's latest actual confirmed choice and complete, correctly identified returned manifest."""
    if submission.owner_id!=access.owner(user).pk:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    access.require_target(submission)
    result=submission.grading_results.select_related('member').order_by('-version').first()
    decision=GradingResultDecision.objects.filter(result=result,owner=access.owner(user),decision='CONFIRM',requested_action=action).first() if result else None
    if (submission.status!='RESULT_CONFIRMED' or result is None or result.mode!='MANUAL' or decision is None
        or result.unresolved_issues or not result.member.active or result.member.submission_id!=submission.pk
        or not result.payload['cards'] or any(not c['received'] or not c['identity_matches'] for c in result.payload['cards'])):
        raise DomainError(error_code)
    return result
