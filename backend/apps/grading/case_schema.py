# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-scoped delay/missing support and permission-separated investigation updates."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import cases


class GradingCaseSummary(graphene.ObjectType):
    id=graphene.ID(required=True)
    submission_id=graphene.ID(required=True)
    kind=graphene.String(required=True)
    shipment_leg=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    next_update_at=graphene.DateTime()
    closed_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class AdminGradingCaseSummary(GradingCaseSummary):
    owner_id=graphene.ID(required=True)


class GradingCase(GradingCaseSummary):
    details=graphene.String(required=True)
    context=GenericScalar(required=True)


class AdminGradingCase(GradingCase):
    owner_id=graphene.ID(required=True)


class GradingCasePage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingCaseSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminGradingCasePage(GradingCasePage):
    items=graphene.List(graphene.NonNull(AdminGradingCaseSummary),required=True)


class GradingCaseEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    reason=graphene.String(required=True)
    message=graphene.String(required=True)
    next_update_at=graphene.DateTime()
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class AdminGradingCaseEvent(GradingCaseEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)


class GradingCaseHistoryPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingCaseEvent),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminGradingCaseHistoryPage(GradingCaseHistoryPage):
    items=graphene.List(graphene.NonNull(AdminGradingCaseEvent),required=True)


class GradingCaseQuery(graphene.ObjectType):
    my_grading_cases=graphene.Field(GradingCasePage,status=graphene.String(),kind=graphene.String(),shipment_leg=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_cases=graphene.Field(AdminGradingCasePage,status=graphene.String(),kind=graphene.String(),shipment_leg=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_grading_case=graphene.Field(GradingCase,id=graphene.ID(required=True),required=True)
    admin_grading_case=graphene.Field(AdminGradingCase,id=graphene.ID(required=True),required=True)
    my_grading_case_history=graphene.Field(GradingCaseHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_case_history=graphene.Field(AdminGradingCaseHistoryPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)

    @staticmethod
    def resolve_my_grading_cases(root,info,**values):return cases.listing(info.context,**values)
    @staticmethod
    def resolve_admin_grading_cases(root,info,**values):return cases.listing(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_case(root,info,**values):return cases.detail(info.context,**values)
    @staticmethod
    def resolve_admin_grading_case(root,info,**values):return cases.detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_case_history(root,info,**values):return cases.history(info.context,**values)
    @staticmethod
    def resolve_admin_grading_case_history(root,info,**values):return cases.history(info.context,staff=True,**values)


class GradingCaseResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    case=graphene.Field(GradingCase)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class AdminGradingCaseResult(GradingCaseResult):
    case=graphene.Field(AdminGradingCase)


def result(operation,request,staff=False,**values):
    output=AdminGradingCaseResult if staff else GradingCaseResult
    try:
        row,changed=operation(request,**values)
        return output(ok=True,changed=changed,case=row,errors=[])
    except DomainError as error:return output(ok=False,changed=False,case=None,errors=[error.as_dict()])


class OpenMyGradingCase(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        kind=graphene.String(required=True)
        details=graphene.String(required=True)
    Output=GradingCaseResult
    @staticmethod
    def mutate(root,info,**values):return result(cases.open_case,info.context,**values)


class ReviewGradingCase(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        reason=graphene.String(required=True)
        message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
        next_update_at=graphene.DateTime()
    Output=AdminGradingCaseResult
    @staticmethod
    def mutate(root,info,**values):return result(cases.review,info.context,staff=True,**values)


class WithdrawMyGradingCase(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        message=graphene.String(default_value='')
    Output=GradingCaseResult
    @staticmethod
    def mutate(root,info,**values):return result(cases.withdraw,info.context,**values)


class AddMyGradingCaseMessage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        message=graphene.String(required=True)
    Output=GradingCaseResult
    @staticmethod
    def mutate(root,info,**values):return result(cases.reply,info.context,**values)


class OpenGradingShipmentCase(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        shipment_leg=graphene.String(required=True)
        shipment_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        kind=graphene.String(required=True)
        details=graphene.String(required=True)
        share_shipment_details=graphene.Boolean(required=True)
    Output=GradingCaseResult
    @staticmethod
    def mutate(root,info,**values):return result(cases.open_shipment_case,info.context,**values)


class GradingCaseMutation(graphene.ObjectType):
    open_grading_shipment_case=OpenGradingShipmentCase.Field()
    open_my_grading_case=OpenMyGradingCase.Field()
    review_grading_case=ReviewGradingCase.Field()
    withdraw_my_grading_case=WithdrawMyGradingCase.Field()
    add_my_grading_case_message=AddMyGradingCaseMessage.Field()
