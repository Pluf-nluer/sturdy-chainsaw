# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only owner overview across grading workflows, with explicit source gates and retention coverage."""
from datetime import timedelta
from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.warehouse.models import Holding
from . import submissions as intake
from .models import (Submission, IntakeReceipt, BatchMember, GradingReturnBatch, GradingResult,
                     GradingResultDecision, GradingReturnRequest, GradingListingRequest, GradingCase)


def record(row, source, is_demo=None, status=None, revision=None, version=None, updated_at=None, requested_action=None):
    """Only navigation/state facts; never include payloads, prices, tracking, addresses, proofs or staff identity."""
    return dict(id=row.pk,status=status or row.status,revision=revision,version=version,source=source,is_demo=is_demo,
                updated_at=updated_at,requested_action=requested_action)


def private_rows(rows, now):
    return rows.filter(redacted_at__isnull=True).filter(Q(private_expires_at__isnull=True)|Q(private_expires_at__gt=now))


def component(key, enabled, raw, builder, retained=None, status_field=None, order='-pk'):
    """Disabled sources are not queried; zero means no source exists, never disabled or expired data."""
    scope = 'RETAINED_RECORDS' if retained is not None else 'ALL_RECORDS'
    value = dict(key=key,coverage=scope,availability='FEATURE_DISABLED',total_count=None,latest=None,status_counts=None)
    if not enabled:
        return value
    rows = raw if retained is None else retained
    count = rows.count()
    if not count:
        value['availability'] = 'EXPIRED' if retained is not None and raw.exists() else 'NOT_STARTED'
        value['total_count'] = 0 if value['availability']=='NOT_STARTED' else None
        return value
    value.update(availability='AVAILABLE',total_count=count,latest=builder(rows.order_by(order,'-pk').first()))
    if status_field:
        value['status_counts'] = [dict(status=entry[status_field],count=entry['total'])
            for entry in rows.values(status_field).annotate(total=Count('pk')).order_by(status_field)]
    return value


def overview(request, submission_id):
    """Require exact ownership with no staff bypass; aggregate only local state and never refresh upstream.

    Queries observe their sources independently. This is navigation guidance, not
    a global repeatable-read snapshot, an action capability or completion percent.
    """
    user = intake.actor(request)
    submission = Submission.objects.filter(pk=identifier(submission_id,'submissionId'),owner=user).only('id','status','revision','created_at','updated_at').first()
    if submission is None:
        raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    p = settings.POLICY; now = timezone.now(); sections = []
    receipts = IntakeReceipt.objects.filter(submission=submission).only('id','submission_revision','unresolved_issues','created_at')
    sections.append(component('INTAKE_RECEIPT',p['grading_receipts']['enabled'],receipts,
        lambda row:record(row,'OPERATOR_RECEIPT',False,status='ISSUES_REPORTED' if row.unresolved_issues else 'RECORDED',updated_at=row.created_at)))
    members = BatchMember.objects.filter(submission=submission).select_related('batch').only('id','batch_id','batch__id','batch__status','batch__revision','batch__updated_at')
    sections.append(component('OUTBOUND_TO_GRADER',p['grading_batches']['enabled'],members,
        lambda member:record(member.batch,'OPERATOR',False,revision=member.batch.revision,updated_at=member.batch.updated_at),status_field='batch__status'))
    inbound = GradingReturnBatch.objects.filter(outbound__members__submission=submission).distinct().only('id','status','revision','updated_at','manifest','redacted_at','private_expires_at')
    def inbound_record(row):
        if not any(entry['submission_id']==submission.pk and entry['owner_id']==user.pk for entry in row.manifest):
            raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
        return record(row,'OPERATOR_MANUAL',False,revision=row.revision,updated_at=row.updated_at)
    # Return parcel reads remain available when its dispatch intake gate is off, as in the source module.
    sections.append(component('RETURN_TO_PLATFORM',True,inbound,inbound_record,
        retained=private_rows(inbound,now),status_field='status'))
    reports = GradingResult.objects.filter(submission=submission).only('id','mode','version','unresolved_issues','created_at')
    def result_record(row):
        decision = GradingResultDecision.objects.filter(result=row,owner=user).only('decision','requested_action','created_at').first()
        status = decision.decision if decision else ('ISSUES_REPORTED' if row.unresolved_issues else 'AWAITING_OWNER_REVIEW')
        return record(row,'OPERATOR_DEMO' if row.mode=='DEMO' else 'OPERATOR_MANUAL',row.mode=='DEMO',status=status,
            version=row.version,updated_at=decision.created_at if decision else row.created_at,
            requested_action=(decision.requested_action or None) if decision else None)
    sections.append(component('GRADING_RESULT',p['grading_results']['enabled'],reports,result_record,order='-version'))
    domestic = GradingReturnRequest.objects.filter(submission=submission,owner=user).only('id','status','revision','mode','last_observed_at','redacted_at','private_expires_at')
    sections.append(component('RETURN_TO_OWNER',p['grading_returns']['enabled'],domestic,
        lambda row:record(row,'GRADING_RETURN_DEMO' if row.mode=='DEMO' else 'GRADING_RETURN_MANUAL',row.mode=='DEMO',
            revision=row.revision,updated_at=row.last_observed_at),retained=private_rows(domestic,now),status_field='status'))
    holdings = Holding.objects.filter(submission=submission,owner=user).only('id','status','revision','last_observed_at','created_at','redacted_at','private_expires_at')
    sections.append(component('STORAGE',p['warehouse']['enabled'],holdings,
        lambda row:record(row,'MANUAL_WAREHOUSE',False,revision=row.revision,updated_at=row.last_observed_at or row.created_at),
        retained=private_rows(holdings,now),status_field='status'))
    listings = GradingListingRequest.objects.filter(submission=submission,owner=user).only('reference','status','revision','closed_at','created_at','redacted_at','private_expires_at')
    sections.append(component('LISTING',p['grading_listings']['enabled'],listings,
        lambda row:record(row,'MANUAL_GRADING_LISTING_REQUEST',False,revision=row.revision,updated_at=row.closed_at or row.created_at),
        retained=private_rows(listings,now),status_field='status',order='-created_at'))
    cases = GradingCase.objects.filter(submission=submission,owner=user).only('id','status','revision','updated_at','closed_at')
    retained_cases = cases.filter(Q(closed_at__isnull=True)|Q(closed_at__gte=now-timedelta(days=p['grading_cases']['closed_retention_days'])))
    sections.append(component('SUPPORT',p['grading_cases']['enabled'],cases,
        lambda row:record(row,'OWNER_SUPPORT_CASE',revision=row.revision,updated_at=row.updated_at),
        retained=retained_cases,status_field='status'))
    from . import journey
    timeline=journey.detail(request,submission.pk) if p['grading_journey']['enabled'] else None
    return dict(submission_id=submission.pk,status=submission.status,revision=submission.revision,
                created_at=submission.created_at,updated_at=submission.updated_at,observed_at=timezone.now(),components=sections,journey=timeline)
