# SPDX-License-Identifier: AGPL-3.0-only
"""GraphQL intent publishing and private proposals; no client actor/store selectors."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import services, moderation


class BuyingModerationState(graphene.ObjectType):
    is_hidden = graphene.Boolean(required=True)
    moderation_revision = graphene.Int(required=True)
    moderation_reason = graphene.String(required=True)


class BuyingPost(BuyingModerationState):
    id = graphene.ID(required=True)
    title = graphene.String(required=True)
    body = graphene.String(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class BuyingProposal(BuyingModerationState):
    id = graphene.ID(required=True)
    request_id = graphene.ID(required=True)
    store_id = graphene.ID(required=True)
    body = graphene.String()
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class BuyingPostPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(BuyingPost), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class BuyingProposalPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(BuyingProposal), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class BuyingModerationTarget(BuyingModerationState):
    id = graphene.ID(required=True)
    kind = graphene.String(required=True)
    status = graphene.String(required=True)


class BuyingModerationEvent(graphene.ObjectType):
    id = graphene.ID(required=True)
    actor_id = graphene.ID(required=True)
    previous_hidden = graphene.Boolean(required=True)
    hidden = graphene.Boolean(required=True)
    reason = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)


class BuyingModerationHistoryPage(graphene.ObjectType):
    target = graphene.Field(BuyingModerationTarget, required=True)
    items = graphene.List(graphene.NonNull(BuyingModerationEvent), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class BuyingRequestQuery(graphene.ObjectType):
    admin_buying_requests = graphene.Field(BuyingPostPage, hidden=graphene.Boolean(), first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_buying_request_moderation = graphene.Field(BuyingModerationHistoryPage, id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_reported_proposal_moderation = graphene.Field(BuyingModerationHistoryPage, report_id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)
    buying_requests = graphene.Field(BuyingPostPage, first=graphene.Int(), before_id=graphene.ID(), required=True)
    my_buying_requests = graphene.Field(BuyingPostPage, first=graphene.Int(), before_id=graphene.ID(), required=True)
    buying_request = graphene.Field(BuyingPost, id=graphene.ID(required=True), required=True)
    buying_request_proposals = graphene.Field(BuyingProposalPage, request_id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)
    my_buying_proposals = graphene.Field(BuyingProposalPage, first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_admin_buying_requests(root, info, **values):
        return moderation.listing(info.context, **values)

    @staticmethod
    def resolve_admin_buying_request_moderation(root, info, **values):
        return moderation.history(info.context, 'BUYING_REQUEST', **values)

    @staticmethod
    def resolve_admin_reported_proposal_moderation(root, info, report_id, **values):
        return moderation.history(info.context, 'SELLER_PROPOSAL', id=report_id, **values)

    @staticmethod
    def resolve_buying_requests(root, info, **values):
        return services.list_posts(info.context, **values)

    @staticmethod
    def resolve_my_buying_requests(root, info, **values):
        return services.list_posts(info.context, mine=True, **values)

    @staticmethod
    def resolve_buying_request(root, info, **values):
        return services.get_post(info.context, **values)

    @staticmethod
    def resolve_buying_request_proposals(root, info, **values):
        return services.list_proposals(info.context, **values)

    @staticmethod
    def resolve_my_buying_proposals(root, info, **values):
        return services.list_proposals(info.context, mine=True, **values)


class BuyingWriteResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    post = graphene.Field(BuyingPost)
    proposal = graphene.Field(BuyingProposal)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def execute(operation, request, field, **values):
    try:
        row, changed = operation(request, **values)
        return BuyingWriteResult(ok=True, changed=changed, errors=[], **{field: row})
    except DomainError as error:
        return BuyingWriteResult(ok=False, changed=False, errors=[error.as_dict()])


class PublishBuyingRequest(graphene.Mutation):
    class Arguments:
        title = graphene.String(required=True)
        body = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = BuyingWriteResult

    @staticmethod
    def mutate(root, info, **values):
        return execute(services.publish, info.context, 'post', **values)


class CloseBuyingRequest(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = BuyingWriteResult

    @staticmethod
    def mutate(root, info, **values):
        return execute(services.close, info.context, 'post', **values)


class SubmitBuyingProposal(graphene.Mutation):
    class Arguments:
        request_id = graphene.ID(required=True)
        body = graphene.String(required=True)
    Output = BuyingWriteResult

    @staticmethod
    def mutate(root, info, **values):
        return execute(services.propose, info.context, 'proposal', **values)


class WithdrawBuyingProposal(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = BuyingWriteResult

    @staticmethod
    def mutate(root, info, **values):
        return execute(services.withdraw, info.context, 'proposal', **values)


class BuyingModerationResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    target = graphene.Field(BuyingModerationTarget)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def moderate_result(request, kind, **values):
    try:
        target, changed = moderation.decide(request, kind, **values)
        return BuyingModerationResult(ok=True, changed=changed, target=target, errors=[])
    except DomainError as error:
        return BuyingModerationResult(ok=False, changed=False, errors=[error.as_dict()])


class ModerateBuyingRequest(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_moderation_revision = graphene.Int(required=True)
        hidden = graphene.Boolean(required=True)
        reason = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = BuyingModerationResult

    @staticmethod
    def mutate(root, info, **values):
        return moderate_result(info.context, 'BUYING_REQUEST', **values)


class ModerateReportedSellerProposal(graphene.Mutation):
    class Arguments:
        report_id = graphene.ID(required=True)
        expected_moderation_revision = graphene.Int(required=True)
        hidden = graphene.Boolean(required=True)
        reason = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = BuyingModerationResult

    @staticmethod
    def mutate(root, info, report_id, **values):
        return moderate_result(info.context, 'SELLER_PROPOSAL', id=report_id, **values)


class BuyingRequestMutation(graphene.ObjectType):
    moderate_buying_request = ModerateBuyingRequest.Field()
    moderate_reported_seller_proposal = ModerateReportedSellerProposal.Field()
    publish_buying_request = PublishBuyingRequest.Field()
    close_buying_request = CloseBuyingRequest.Field()
    submit_buying_proposal = SubmitBuyingProposal.Field()
    withdraw_buying_proposal = WithdrawBuyingProposal.Field()
