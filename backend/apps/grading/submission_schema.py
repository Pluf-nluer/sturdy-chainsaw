# SPDX-License-Identifier: AGPL-3.0-only
"""Private grading registration GraphQL; actor/owner are always resolved from the session."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from .schema import GradingFeeTotal
from . import submissions as services


class SubmissionCardInput(graphene.InputObjectType):
    reference=graphene.String(required=True)
    name=graphene.String(required=True)
    declared_value=graphene.Decimal(required=True)
    set_name=graphene.String(default_value='')
    number=graphene.String(default_value='')
    language=graphene.String(default_value='')
    notes=graphene.String(default_value='')


class SubmissionCard(graphene.ObjectType):
    reference=graphene.String(required=True)
    name=graphene.String(required=True)
    declared_value=graphene.Decimal(required=True)
    set_name=graphene.String(required=True)
    number=graphene.String(required=True)
    language=graphene.String(required=True)
    notes=graphene.String(required=True)


class GradingSubmission(graphene.ObjectType):
    result_is_demo=graphene.Boolean(required=True)
    id=graphene.ID(required=True)
    cards=graphene.List(graphene.NonNull(SubmissionCard),required=True)
    package_snapshot=GenericScalar(required=True)
    policy_snapshot=GenericScalar(required=True)
    fee_total=graphene.Field(GradingFeeTotal,required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    can_cancel=graphene.Boolean(required=True)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class AdminGradingSubmission(GradingSubmission):
    owner_id=graphene.ID(required=True)


class GradingSubmissionSummary(graphene.ObjectType):
    result_is_demo=graphene.Boolean(required=True)
    id=graphene.ID(required=True)
    package_code=graphene.String(required=True)
    card_count=graphene.Int(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class AdminGradingSubmissionSummary(GradingSubmissionSummary):
    owner_id=graphene.ID(required=True)


class GradingSubmissionPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingSubmissionSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminGradingSubmissionPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(AdminGradingSubmissionSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class GradingSubmissionEvent(graphene.ObjectType):
    result_is_demo=graphene.Boolean(required=True)
    result_id=graphene.ID()
    receipt_id=graphene.ID()
    batch_id=graphene.ID()
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    reason=graphene.String(required=True)
    message=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class GradingSubmissionHistoryPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingSubmissionEvent),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class SubmissionQuery(graphene.ObjectType):
    my_grading_submissions=graphene.Field(GradingSubmissionPage,first=graphene.Int(),before_id=graphene.ID(),status=graphene.String(),required=True)
    my_grading_submission=graphene.Field(GradingSubmission,id=graphene.ID(required=True),required=True)
    my_grading_submission_history=graphene.Field(GradingSubmissionHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_submissions=graphene.Field(AdminGradingSubmissionPage,first=graphene.Int(),before_id=graphene.ID(),status=graphene.String(),required=True)
    admin_grading_submission=graphene.Field(AdminGradingSubmission,id=graphene.ID(required=True),required=True)
    admin_grading_submission_history=graphene.Field(GradingSubmissionHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)

    @staticmethod
    def resolve_my_grading_submissions(root,info,**values):
        return services.listing(info.context,**values)
    @staticmethod
    def resolve_my_grading_submission(root,info,**values):
        return services.detail(info.context,**values)
    @staticmethod
    def resolve_my_grading_submission_history(root,info,**values):
        return services.history(info.context,**values)
    @staticmethod
    def resolve_admin_grading_submissions(root,info,**values):
        return services.listing(info.context,review=True,**values)
    @staticmethod
    def resolve_admin_grading_submission(root,info,**values):
        return services.detail(info.context,review=True,**values)
    @staticmethod
    def resolve_admin_grading_submission_history(root,info,**values):
        return services.history(info.context,review=True,**values)


class SubmissionResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    submission=graphene.Field(GradingSubmission)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class AdminSubmissionResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    submission=graphene.Field(AdminGradingSubmission)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def result(operation,request,result_type=SubmissionResult,**values):
    try:
        row,changed=operation(request,**values)
        return result_type(ok=True,changed=changed,submission=row,errors=[])
    except DomainError as error:
        return result_type(ok=False,changed=False,submission=None,errors=[error.as_dict()])


class SubmitMyGradingSubmission(graphene.Mutation):
    class Arguments:
        client_reference=graphene.UUID(required=True)
        package_code=graphene.String(required=True)
        expected_package_revision=graphene.Int(required=True)
        cards=graphene.List(graphene.NonNull(SubmissionCardInput),required=True)
        terms_version=graphene.String(required=True)
        accepted_terms=graphene.Boolean(required=True)
    Output=SubmissionResult

    @staticmethod
    def mutate(root,info,**values):
        return result(services.submit,info.context,**values)


class CancelMyGradingSubmission(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
    Output=SubmissionResult

    @staticmethod
    def mutate(root,info,**values):
        return result(services.cancel,info.context,**values)


class ReviewGradingSubmission(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        reason=graphene.String(required=True)
        message=graphene.String(default_value='')
    Output=AdminSubmissionResult

    @staticmethod
    def mutate(root,info,**values):
        return result(services.review,info.context,result_type=AdminSubmissionResult,**values)


class SubmissionMutation(graphene.ObjectType):
    submit_my_grading_submission=SubmitMyGradingSubmission.Field()
    cancel_my_grading_submission=CancelMyGradingSubmission.Field()
    review_grading_submission=ReviewGradingSubmission.Field()
