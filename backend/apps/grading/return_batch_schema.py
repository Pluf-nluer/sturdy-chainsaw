# SPDX-License-Identifier: AGPL-3.0-only
"""Separate owner/admin international return parcel projections and explicit actual operator writes."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import return_batches as services


class GradingReturnBatch(graphene.ObjectType):
    id = graphene.ID(required=True)
    outbound_batch_id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    source = graphene.String(required=True)
    is_demo = graphene.Boolean(required=True)
    carrier = graphene.String(required=True)
    tracking_number = graphene.String(required=True)
    dispatched_at = graphene.DateTime(required=True)
    last_observed_at = graphene.DateTime(required=True)
    private_expires_at = graphene.DateTime()
    card_count = graphene.Int(required=True)
    submission_count = graphene.Int(required=True)
    members = GenericScalar()
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class GradingReturnBatchPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(GradingReturnBatch), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class GradingReturnBatchEvent(graphene.ObjectType):
    id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    observed_at = graphene.DateTime(required=True)
    location = graphene.String(required=True)
    public_message = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)


class AdminGradingReturnBatchEvent(GradingReturnBatchEvent):
    actor_id = graphene.ID(required=True)
    internal_note = graphene.String(required=True)
    evidence_reference = graphene.UUID()


class GradingReturnBatchHistory(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(GradingReturnBatchEvent), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AdminGradingReturnBatchHistory(GradingReturnBatchHistory):
    items = graphene.List(graphene.NonNull(AdminGradingReturnBatchEvent), required=True)


class ReturnBatchQuery(graphene.ObjectType):
    my_grading_return_batches = graphene.Field(GradingReturnBatchPage, status=graphene.String(), first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_grading_return_batches = graphene.Field(GradingReturnBatchPage, status=graphene.String(), first=graphene.Int(), before_id=graphene.ID(), required=True)
    my_grading_return_batch = graphene.Field(GradingReturnBatch, id=graphene.ID(required=True), required=True)
    admin_grading_return_batch = graphene.Field(GradingReturnBatch, id=graphene.ID(required=True), required=True)
    my_grading_return_batch_history = graphene.Field(GradingReturnBatchHistory, id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_grading_return_batch_history = graphene.Field(AdminGradingReturnBatchHistory, id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_my_grading_return_batches(root, info, **values): return services.listing(info.context, **values)
    @staticmethod
    def resolve_admin_grading_return_batches(root, info, **values): return services.listing(info.context, staff=True, **values)
    @staticmethod
    def resolve_my_grading_return_batch(root, info, **values): return services.detail(info.context, **values)
    @staticmethod
    def resolve_admin_grading_return_batch(root, info, **values): return services.detail(info.context, staff=True, **values)
    @staticmethod
    def resolve_my_grading_return_batch_history(root, info, **values): return services.history(info.context, **values)
    @staticmethod
    def resolve_admin_grading_return_batch_history(root, info, **values): return services.history(info.context, staff=True, **values)


class GradingReturnBatchResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    batch = graphene.Field(GradingReturnBatch)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(operation, request, **values):
    try:
        batch,changed = operation(request, **values)
        return GradingReturnBatchResult(ok=True, changed=changed, batch=batch, errors=[])
    except DomainError as error:
        return GradingReturnBatchResult(ok=False, changed=False, errors=[error.as_dict()])


class RecordGradingReturnDispatch(graphene.Mutation):
    class Arguments:
        outbound_batch_id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        carrier = graphene.String(required=True)
        tracking_number = graphene.String(required=True)
        dispatched_at = graphene.DateTime(required=True)
        operations_confirmed = graphene.Boolean(required=True)
        evidence_reference = graphene.UUID(required=True)
        public_message = graphene.String(required=True)
        internal_note = graphene.String(default_value='')
    Output = GradingReturnBatchResult
    @staticmethod
    def mutate(root, info, **values): return result(services.dispatch, info.context, **values)


class ReportGradingReturnBatchProgress(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        status = graphene.String(required=True)
        observed_at = graphene.DateTime(required=True)
        operations_confirmed = graphene.Boolean(required=True)
        evidence_reference = graphene.UUID(required=True)
        public_message = graphene.String(required=True)
        internal_note = graphene.String(default_value='')
        location = graphene.String(default_value='')
    Output = GradingReturnBatchResult
    @staticmethod
    def mutate(root, info, **values): return result(services.progress, info.context, **values)


class ReturnBatchMutation(graphene.ObjectType):
    record_grading_return_dispatch = RecordGradingReturnDispatch.Field()
    report_grading_return_batch_progress = ReportGradingReturnBatchProgress.Field()
