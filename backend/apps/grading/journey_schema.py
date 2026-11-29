# SPDX-License-Identifier: AGPL-3.0-only
"""GradeSubmit queues, owner/staff projections and preview-bound manual operations."""
import graphene
from django.conf import settings
from graphene.types.generic import GenericScalar

from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import journey as service, journey_owner, journey_publication
from .submission_schema import SubmissionCardInput


class GradeSubmitMilestone(graphene.ObjectType):
    code=graphene.String(required=True)
    number=graphene.String(required=True)
    label=graphene.String(required=True)
    scopes=graphene.List(graphene.NonNull(graphene.String),required=True)


class GradeSubmitConfig(graphene.ObjectType):
    enabled=graphene.Boolean(required=True)
    fuzcake_delegation_enabled=graphene.Boolean(required=True)
    page_size=graphene.Int(required=True)
    max_affected=graphene.Int(required=True)
    max_events=graphene.Int(required=True)
    detail_retention_days=graphene.Int(required=True)
    lookback_days=graphene.Int(required=True)
    text_max_length=graphene.Int(required=True)
    milestones=graphene.List(graphene.NonNull(GradeSubmitMilestone),required=True)
    owner_operations=graphene.List(graphene.NonNull(graphene.String),required=True)


class GradeSubmitCard(graphene.ObjectType):
    reference=graphene.String(required=True)
    milestone=graphene.String(required=True)
    current_milestone=graphene.String(required=True)
    check_required=graphene.Boolean(required=True)
    listing_state=graphene.String()
    publication_observed_at=graphene.DateTime()


class GradeSubmitJourney(graphene.ObjectType):
    submission_id=graphene.ID(required=True)
    submission_status=graphene.String(required=True)
    submission_revision=graphene.Int(required=True)
    revision=graphene.Int(required=True)
    status=graphene.String(required=True)
    cards=graphene.List(graphene.NonNull(GradeSubmitCard),required=True)
    completed_at=graphene.DateTime()
    has_open_case=graphene.Boolean()
    source=graphene.String(required=True)
    provider_verified=graphene.Boolean(required=True)


class GradeSubmitPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradeSubmitJourney),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    next_cursor=graphene.String()


class GradeSubmitEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    kind=graphene.String(required=True)
    milestone=graphene.String(required=True)
    revision=graphene.Int(required=True)
    card_references=graphene.List(graphene.NonNull(graphene.String),required=True)
    occurred_at=graphene.DateTime(required=True)
    recorded_at=graphene.DateTime(required=True)
    public_message=graphene.String(required=True)
    is_redacted=graphene.Boolean(required=True)
    private_expires_at=graphene.DateTime(required=True)
    source_kind=graphene.String(required=True)
    source_id=graphene.ID(required=True)
    capacity=graphene.String(required=True)


class AdminGradeSubmitEvent(GradeSubmitEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)
    reason=graphene.String(required=True)
    evidence_reference=graphene.UUID()
    before=GenericScalar(required=True)
    after=GenericScalar(required=True)
    source=GenericScalar(required=True)


class GradeSubmitHistory(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradeSubmitEvent),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminGradeSubmitHistory(GradeSubmitHistory):
    items=graphene.List(graphene.NonNull(AdminGradeSubmitEvent),required=True)


class GradeSubmitAffected(graphene.ObjectType):
    can_record=graphene.Boolean(required=True)
    blockers=graphene.List(graphene.NonNull(IssueType),required=True)
    submission_id=graphene.ID(required=True)
    submission_revision=graphene.Int(required=True)
    journey_revision=graphene.Int(required=True)
    card_references=graphene.List(graphene.NonNull(graphene.String),required=True)


class GradeSubmitPreview(graphene.ObjectType):
    can_record=graphene.Boolean(required=True)
    preview_digest=graphene.String(required=True)
    scope_kind=graphene.String(required=True)
    scope_id=graphene.ID(required=True)
    milestone=graphene.String(required=True)
    affected=graphene.List(graphene.NonNull(GradeSubmitAffected),required=True)


class GradeSubmitCommandProof(graphene.ObjectType):
    command_id=graphene.ID(required=True)
    operation=graphene.String(required=True)
    capacity=graphene.String(required=True)
    affected=graphene.List(graphene.NonNull(graphene.ID),required=True)
    created_at=graphene.DateTime(required=True)


class GradeSubmitQuery(graphene.ObjectType):
    grade_submit_config=graphene.Field(GradeSubmitConfig,required=True)
    admin_grade_submit_command=graphene.Field(GradeSubmitCommandProof,client_reference=graphene.UUID(required=True),required=True)
    my_grade_submit_journey=graphene.Field(GradeSubmitJourney,submission_id=graphene.ID(required=True),required=True)
    admin_grade_submit_journey=graphene.Field(GradeSubmitJourney,submission_id=graphene.ID(required=True),required=True)
    my_grade_submit_journeys=graphene.Field(GradeSubmitPage,first=graphene.Int(),cursor=graphene.String(),status=graphene.String(),package_code=graphene.String(),card_query=graphene.String(),milestone=graphene.String(),check_required=graphene.Boolean(),outbound_batch_id=graphene.ID(),international_return_id=graphene.ID(),owner_return_id=graphene.ID(),required=True)
    admin_grade_submit_journeys=graphene.Field(GradeSubmitPage,first=graphene.Int(),cursor=graphene.String(),status=graphene.String(),package_code=graphene.String(),card_query=graphene.String(),milestone=graphene.String(),check_required=graphene.Boolean(),outbound_batch_id=graphene.ID(),international_return_id=graphene.ID(),owner_return_id=graphene.ID(),required=True)
    my_grade_submit_history=graphene.Field(GradeSubmitHistory,submission_id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grade_submit_history=graphene.Field(AdminGradeSubmitHistory,submission_id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grade_submit_preview=graphene.Field(GradeSubmitPreview,scope_kind=graphene.String(required=True),scope_id=graphene.ID(required=True),milestone=graphene.String(required=True),kind=graphene.String(default_value='MILESTONE'),card_references=graphene.List(graphene.NonNull(graphene.String)),required=True)
    admin_grade_submit_owner_offer=GenericScalar(submission_id=graphene.ID(required=True),kind=graphene.String(required=True),required=True)

    @staticmethod
    def resolve_admin_grade_submit_command(root,info,**values):return service.command_result(info.context,**values)
    @staticmethod
    def resolve_grade_submit_config(root,info):
        p=service.config()
        value=dict(**{key:p[key] for key in ('enabled','fuzcake_delegation_enabled','page_size','max_affected','lookback_days','text_max_length','max_events','detail_retention_days')},
            milestones=[dict(code=code,number=number,label=label,scopes=scopes) for code,number,label,scopes in service.CATALOG],
            owner_operations=list(journey_owner.OPERATIONS))
        value['enabled']=p['enabled'] and settings.POLICY['grading_submissions']['enabled']
        value['fuzcake_delegation_enabled']=p['fuzcake_delegation_enabled'] and settings.FUZCAKE_ENABLED
        return value
    @staticmethod
    def resolve_my_grade_submit_journey(root,info,**values):return service.detail(info.context,**values)
    @staticmethod
    def resolve_admin_grade_submit_journey(root,info,**values):return service.detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grade_submit_journeys(root,info,**values):return service.listing(info.context,**values)
    @staticmethod
    def resolve_admin_grade_submit_journeys(root,info,**values):return service.listing(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grade_submit_history(root,info,**values):return service.history(info.context,**values)
    @staticmethod
    def resolve_admin_grade_submit_history(root,info,**values):return service.history(info.context,staff=True,**values)
    @staticmethod
    def resolve_admin_grade_submit_preview(root,info,**values):return service.preview(info.context,**values)
    @staticmethod
    def resolve_admin_grade_submit_owner_offer(root,info,**values):return journey_owner.offer(info.context,**values)


class GradeSubmitOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    recorded=graphene.Boolean(required=True)
    command_id=graphene.ID()
    affected=graphene.List(graphene.NonNull(graphene.ID))
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:return GradeSubmitOperation(ok=True,errors=[],**fn(request,**values))
    except DomainError as error:return GradeSubmitOperation(ok=False,recorded=False,errors=[error.as_dict()])


class RecordGradeSubmitMilestone(graphene.Mutation):
    class Arguments:
        scope_kind=graphene.String(required=True)
        scope_id=graphene.ID(required=True)
        milestone=graphene.String(required=True)
        preview_digest=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
        occurred_at=graphene.DateTime(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        evidence_reference=graphene.UUID(required=True)
        public_message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
        reason=graphene.String(default_value='')
        kind=graphene.String(default_value='MILESTONE')
        card_references=graphene.List(graphene.NonNull(graphene.String))
    Output=GradeSubmitOperation
    @staticmethod
    def mutate(root,info,**values):return execute(service.record,info.context,**values)


class ExecuteGradeSubmitOwnerAction(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        operation=graphene.String(required=True)
        arguments=GenericScalar(required=True)
        client_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=GradeSubmitOperation
    @staticmethod
    def mutate(root,info,**values):return execute(journey_owner.execute,info.context,**values)


class ObserveGradeSubmitPublication(graphene.Mutation):
    class Arguments:
        listing_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_product_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=GradeSubmitOperation
    @staticmethod
    def mutate(root,info,**values):return execute(journey_publication.observe,info.context,**values)


class SubmitFuzcakeGrading(graphene.Mutation):
    class Arguments:
        owner_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        package_code=graphene.String(required=True)
        expected_package_revision=graphene.Int(required=True)
        cards=graphene.List(graphene.NonNull(SubmissionCardInput),required=True)
        terms_version=graphene.String(required=True)
        accepted_terms=graphene.Boolean(required=True)
    Output=GradeSubmitOperation
    @staticmethod
    def mutate(root,info,**values):return execute(journey_owner.submit,info.context,**values)


class GradeSubmitMutation(graphene.ObjectType):
    submit_admin_fuzcake_grading=SubmitFuzcakeGrading.Field()
    record_admin_grade_submit_milestone=RecordGradeSubmitMilestone.Field()
    observe_admin_grade_submit_publication=ObserveGradeSubmitPublication.Field()
    execute_admin_grade_submit_owner_action=ExecuteGradeSubmitOwnerAction.Field()
