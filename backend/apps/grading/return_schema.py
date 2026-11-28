# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-bound return address snapshots and permissioned simulated journeys."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import returns


class ReturnAddress(graphene.ObjectType):
    recipient = graphene.String(required=True)
    phone_number = graphene.String(required=True)
    company = graphene.String(required=True)
    street_line1 = graphene.String(required=True)
    street_line2 = graphene.String(required=True)
    city = graphene.String(required=True)
    district = graphene.String(required=True)
    region = graphene.String(required=True)
    postal_code = graphene.String(required=True)
    country = graphene.String(required=True)
    delivery_note = graphene.String(required=True)


class ReturnEvent(graphene.ObjectType):
    evidence_reference=graphene.UUID()
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    observed_at = graphene.DateTime(required=True)
    location = graphene.String(required=True)
    message = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)
    actor_id = graphene.ID()


class GradingReturn(graphene.ObjectType):
    id = graphene.ID(required=True)
    submission_id = graphene.ID(required=True)
    result_id = graphene.ID(required=True)
    decision_id = graphene.ID(required=True)
    owner_id = graphene.ID()
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    source = graphene.String(required=True)
    is_demo = graphene.Boolean(required=True)
    real_shipment_created = graphene.Boolean(required=True)
    physical_receipt_confirmed = graphene.Boolean(required=True)
    owner_confirmed_demo = graphene.Boolean(required=True)
    card_count = graphene.Int(required=True)
    card_references = graphene.List(graphene.NonNull(graphene.String))
    address = graphene.Field(ReturnAddress)
    carrier = graphene.String()
    tracking_number = graphene.String()
    events = graphene.List(graphene.NonNull(ReturnEvent))
    created_at = graphene.DateTime(required=True)
    last_observed_at = graphene.DateTime(required=True)
    closed_at = graphene.DateTime()
    private_expires_at = graphene.DateTime()


class ReturnPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(GradingReturn), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class GradingReturnQuery(graphene.ObjectType):
    my_demo_grading_returns = graphene.Field(ReturnPage, before_id=graphene.ID(), status=graphene.String(), required=True)
    admin_demo_grading_returns = graphene.Field(ReturnPage, before_id=graphene.ID(), status=graphene.String(), required=True)
    my_demo_grading_return = graphene.Field(GradingReturn, id=graphene.ID(required=True), required=True)
    admin_demo_grading_return = graphene.Field(GradingReturn, id=graphene.ID(required=True), required=True)

    @staticmethod
    def resolve_my_demo_grading_returns(root, info, **values):
        return returns.listing(info.context, **values)

    @staticmethod
    def resolve_admin_demo_grading_returns(root, info, **values):
        return returns.listing(info.context, staff=True, **values)

    @staticmethod
    def resolve_my_demo_grading_return(root, info, **values):
        return returns.detail(info.context, **values)

    @staticmethod
    def resolve_admin_demo_grading_return(root, info, **values):
        return returns.detail(info.context, staff=True, **values)


class ReturnOperation(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    request = graphene.Field(GradingReturn)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def execute(fn, request, **values):
    try:
        value, changed = fn(request, **values)
        return ReturnOperation(ok=True, changed=changed, request=value, errors=[])
    except DomainError as error:
        return ReturnOperation(ok=False, changed=False, errors=[error.as_dict()])


class RequestReturn(graphene.Mutation):
    class Arguments:
        submission_id = graphene.ID(required=True)
        address_id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_submission_revision = graphene.Int(required=True)
        demo_accepted = graphene.Boolean(required=True)
        confirm_address = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(returns.create, info.context, **values)


class ProgressReturn(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        status = graphene.String(required=True)
        observed_at = graphene.DateTime(required=True)
        demo_accepted = graphene.Boolean(required=True)
        message = graphene.String(required=True)
        location = graphene.String(default_value='')
        carrier = graphene.String(default_value='')
        tracking_number = graphene.String(default_value='')
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(returns.update, info.context, staff=True, **values)


class CancelReturn(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        demo_accepted = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(returns.update, info.context, status='CANCELLED', **values)


class ConfirmReturn(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        demo_accepted = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(returns.update, info.context, status='OWNER_CONFIRMED', **values)


class GradingReturnMutation(graphene.ObjectType):
    request_my_demo_grading_return = RequestReturn.Field()
    admin_progress_demo_grading_return = ProgressReturn.Field()
    cancel_my_demo_grading_return = CancelReturn.Field()
    confirm_my_demo_grading_return = ConfirmReturn.Field()
