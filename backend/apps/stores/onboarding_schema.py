# SPDX-License-Identifier: AGPL-3.0-only
"""Version-bound onboarding writes and owner/reviewer history, without declaration copies in action results."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import onboarding as services


class SellerApplicationState(graphene.ObjectType):
    id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    submission_version = graphene.Int(required=True)
    updated_at = graphene.DateTime(required=True)


class SellerApplicationQueuePage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(SellerApplicationState), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class SellerApplicationHistoryEvent(graphene.ObjectType):
    id = graphene.ID(required=True)
    action = graphene.String(required=True)
    previous_status = graphene.String(required=True)
    status = graphene.String(required=True)
    message = graphene.String(required=True)
    revision = graphene.Int(required=True)
    submission_version = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)


class AdminSellerApplicationHistoryEvent(SellerApplicationHistoryEvent):
    actor_id = graphene.ID(required=True)


class SellerApplicationHistory(graphene.ObjectType):
    application = graphene.Field(SellerApplicationState, required=True)
    events = graphene.List(graphene.NonNull(SellerApplicationHistoryEvent), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AdminSellerApplicationHistory(SellerApplicationHistory):
    events = graphene.List(graphene.NonNull(AdminSellerApplicationHistoryEvent), required=True)


class SellerApplicationVersionResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    application = graphene.Field(SellerApplicationState)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(operation, request, **values):
    try:
        row,changed = operation(request, **values)
        return SellerApplicationVersionResult(ok=True, changed=changed, application=services.state(row), errors=[])
    except DomainError as error:
        return SellerApplicationVersionResult(ok=False, changed=False, errors=[error.as_dict()])


class ReviewSellerApplicationVersion(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        decision = graphene.String(required=True)
        reason = graphene.String(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
    Output = SellerApplicationVersionResult

    @staticmethod
    def mutate(root, info, id, **values):
        return result(services.review, info.context, application_id=id, **values)


class SellerApplicationVersionQuery(graphene.ObjectType):
    seller_application_queue = graphene.Field(SellerApplicationQueuePage, status=graphene.String(default_value='PENDING'), first=graphene.Int(), before_id=graphene.ID(), required=True)
    my_seller_application_history = graphene.Field(SellerApplicationHistory, first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_seller_application_history = graphene.Field(AdminSellerApplicationHistory, application_id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_seller_application_queue(root, info, **values):
        return services.queue(info.context, **values)

    @staticmethod
    def resolve_my_seller_application_history(root, info, **values):
        return services.history(info.context, **values)

    @staticmethod
    def resolve_admin_seller_application_history(root, info, **values):
        return services.history(info.context, **values)


class SellerApplicationVersionMutation(graphene.ObjectType):
    review_seller_application_version = ReviewSellerApplicationVersion.Field()
