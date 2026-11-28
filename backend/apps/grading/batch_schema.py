# SPDX-License-Identifier: AGPL-3.0-only
"""Outbound grading batches with separate staff and owner projections."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import batches, batch_proofs


class BatchMember(graphene.ObjectType):
    submission_id=graphene.ID(required=True)
    receipt_id=graphene.ID(required=True)
    cards=GenericScalar(required=True)
    active=graphene.Boolean(required=True)


class AdminBatchMember(BatchMember):
    owner_id=graphene.ID(required=True)


class GradingBatchSummary(graphene.ObjectType):
    id=graphene.ID(required=True)
    code=graphene.String(required=True)
    organization=graphene.String(required=True)
    service_name=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class GradingBatchPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingBatchSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class GradingBatch(GradingBatchSummary):
    package_code=graphene.String(required=True)
    package_revision=graphene.Int(required=True)
    members=graphene.List(graphene.NonNull(BatchMember),required=True)
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    dispatched_at=graphene.DateTime()
    last_observed_at=graphene.DateTime()
    source=graphene.String(required=True)
    proof_url=graphene.String()


class AdminGradingBatch(GradingBatch):
    members=graphene.List(graphene.NonNull(AdminBatchMember),required=True)
    card_count=graphene.Int(required=True)
    destination=graphene.String(required=True)
    handover_note=graphene.String(required=True)
    package_snapshot=GenericScalar(required=True)


class BatchCandidate(graphene.ObjectType):
    id=graphene.ID(required=True)
    owner_id=graphene.ID(required=True)
    receipt_id=graphene.ID(required=True)
    card_count=graphene.Int(required=True)
    package_code=graphene.String(required=True)
    package_revision=graphene.Int(required=True)
    organization=graphene.String(required=True)
    currency=graphene.String(required=True)


class BatchCandidatePage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(BatchCandidate),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class BatchEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    observed_at=graphene.DateTime(required=True)
    public_message=graphene.String(required=True)
    revision=graphene.Int(required=True)
    source=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class AdminBatchEvent(BatchEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)


class BatchHistoryPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(BatchEvent),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminBatchHistoryPage(BatchHistoryPage):
    items=graphene.List(graphene.NonNull(AdminBatchEvent),required=True)


class BatchQuery(graphene.ObjectType):
    grading_batch_candidates=graphene.Field(BatchCandidatePage,package_code=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_batches=graphene.Field(GradingBatchPage,status=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_grading_batches=graphene.Field(GradingBatchPage,status=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_batch=graphene.Field(AdminGradingBatch,id=graphene.ID(required=True),required=True)
    my_grading_batch=graphene.Field(GradingBatch,id=graphene.ID(required=True),required=True)
    admin_grading_batch_history=graphene.Field(AdminBatchHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_grading_batch_history=graphene.Field(BatchHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)

    @staticmethod
    def resolve_grading_batch_candidates(root,info,**values):return batches.candidates(info.context,**values)
    @staticmethod
    def resolve_admin_grading_batches(root,info,**values):return batches.listing(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_batches(root,info,**values):return batches.listing(info.context,**values)
    @staticmethod
    def resolve_admin_grading_batch(root,info,**values):return batches.detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_batch(root,info,**values):return batches.detail(info.context,**values)
    @staticmethod
    def resolve_admin_grading_batch_history(root,info,**values):return batches.history(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_batch_history(root,info,**values):return batches.history(info.context,**values)


class BatchResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    batch=graphene.Field(AdminGradingBatch)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def result(operation,request,**values):
    try:
        row,changed=operation(request,**values)
        return BatchResult(ok=True,changed=changed,batch=row,errors=[])
    except DomainError as error:return BatchResult(ok=False,changed=False,batch=None,errors=[error.as_dict()])


class CreateGradingBatch(graphene.Mutation):
    class Arguments:
        code=graphene.String(required=True)
        submission_ids=graphene.List(graphene.NonNull(graphene.ID),required=True)
    Output=BatchResult
    @staticmethod
    def mutate(root,info,**values):return result(batches.create,info.context,**values)


class CancelGradingBatch(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        message=graphene.String(required=True)
    Output=BatchResult
    @staticmethod
    def mutate(root,info,**values):return result(batches.cancel,info.context,**values)


class DispatchGradingBatch(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        carrier=graphene.String(required=True)
        tracking_number=graphene.String(required=True)
        destination=graphene.String(required=True)
        handover_note=graphene.String(required=True)
        public_message=graphene.String(required=True)
        proof_id=graphene.ID(required=True)
        dispatched_at=graphene.DateTime(required=True)
        service_confirmed=graphene.Boolean(required=True)
    Output=BatchResult
    @staticmethod
    def mutate(root,info,**values):return result(batches.dispatch,info.context,**values)


class ReportGradingBatchProgress(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        observed_at=graphene.DateTime(required=True)
        public_message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
    Output=BatchResult
    @staticmethod
    def mutate(root,info,**values):return result(batches.progress,info.context,**values)


class BatchProof(graphene.ObjectType):
    id=graphene.ID(required=True)
    url=graphene.String(required=True)
    owner_visible=graphene.Boolean(required=True)
    size=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class UploadGradingBatchProof(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        image_base64=graphene.String(required=True)
        owner_visible=graphene.Boolean(default_value=False)
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    proof=graphene.Field(BatchProof)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            row,changed=batch_proofs.upload(info.context,**values)
            return UploadGradingBatchProof(ok=True,changed=changed,proof=row,errors=[])
        except DomainError as error:return UploadGradingBatchProof(ok=False,changed=False,proof=None,errors=[error.as_dict()])


class BatchMutation(graphene.ObjectType):
    create_grading_batch=CreateGradingBatch.Field()
    cancel_grading_batch=CancelGradingBatch.Field()
    upload_grading_batch_proof=UploadGradingBatchProof.Field()
    dispatch_grading_batch=DispatchGradingBatch.Field()
    report_grading_batch_progress=ReportGradingBatchProgress.Field()
