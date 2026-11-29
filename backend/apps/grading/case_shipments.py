# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-consented support context for one shipment leg; never copy shared manifests or private proof."""
from django.db.models import Q
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from .models import BatchMember, GradingReturnRequest
from . import return_batches, access

LEGS = ('OUTBOUND_TO_GRADER', 'RETURN_TO_PLATFORM', 'RETURN_TO_OWNER')


def capture(user, submission, leg, shipment_id):
    """Read one owned snapshot without reversing source/submission writer lock order.

    This is context at read time, not a reservation or a global repeatable-read
    snapshot. Source addresses and operator proofs remain in their own modules.
    """
    if leg == 'OUTBOUND_TO_GRADER':
        member = BatchMember.objects.filter(submission=submission, active=True, batch_id=shipment_id).select_related('batch').first()
        if member is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'shipmentId')
        row = member.batch
        return dict(id=row.pk, outbound_batch_id=row.pk, status=row.status, revision=row.revision,
            carrier=row.carrier, tracking_number=row.tracking_number, source='OPERATOR', is_demo=False,
            last_observed_at=row.last_observed_at.isoformat() if row.last_observed_at else None)
    if leg == 'RETURN_TO_PLATFORM':
        row = return_batches.retained().filter(pk=shipment_id, outbound__members__submission=submission).first()
        if row is None or not any(entry['submission_id']==submission.pk and entry['owner_id']==access.owner(user).pk for entry in row.manifest):
            raise DomainError(ErrorCode.NOT_FOUND, 'shipmentId')
        return dict(id=row.pk, outbound_batch_id=row.outbound_id, status=row.status, revision=row.revision,
            carrier=row.carrier, tracking_number=row.tracking_number, source='OPERATOR_MANUAL', is_demo=False,
            last_observed_at=row.last_observed_at.isoformat())
    if leg == 'RETURN_TO_OWNER':
        row = GradingReturnRequest.objects.filter(pk=shipment_id, submission=submission, owner=access.owner(user),
            mode='MANUAL', redacted_at__isnull=True).filter(
            Q(private_expires_at__isnull=True)|Q(private_expires_at__gt=timezone.now())).values(
            'id','status','revision','carrier','tracking_number','last_observed_at').first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'shipmentId')
        if row['status'] in ('CANCELLED','OWNER_CONFIRMED'):
            raise DomainError(ErrorCode.GRADING_CASE_INELIGIBLE, 'shipmentId')
        return dict(id=row['id'], status=row['status'], revision=row['revision'], carrier=row['carrier'],
            tracking_number=row['tracking_number'], source='GRADING_RETURN_MANUAL', is_demo=False,
            last_observed_at=row['last_observed_at'].isoformat() if row['last_observed_at'] else None)
    raise DomainError(ErrorCode.VALIDATION_INVALID, 'shipmentLeg')
