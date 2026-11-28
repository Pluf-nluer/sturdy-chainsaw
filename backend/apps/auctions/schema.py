# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit configuration-only contract; no public auction, bid or guarantee mutation."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError, ErrorCode
from . import plans


class AuctionConfigurationInput(graphene.InputObjectType):
    title=graphene.String(required=True)
    participation_terms=graphene.String(required=True)
    fee_notice=graphene.String(required=True)
    cancellation_rules=graphene.String(required=True)
    withdrawal_rules=graphene.String(required=True)
    compensation_rules=graphene.String(required=True)
    sco_rules=graphene.String(required=True)
    currency=graphene.String(required=True)
    starting_price=graphene.String(required=True)
    bid_increment=graphene.String(required=True)
    buyer_fee=graphene.String(required=True)
    deposit_minimum=graphene.String(required=True)
    deposit_percent=graphene.String(required=True)
    settlement_mode=graphene.String(required=True)
    max_bids=graphene.Int(required=True)
    payment_hours=graphene.Int(required=True)
    starts_at=graphene.DateTime(required=True)
    ends_at=graphene.DateTime(required=True)


class AuctionConfiguration(graphene.ObjectType):
    title=graphene.String(required=True)
    participation_terms=graphene.String(required=True)
    fee_notice=graphene.String(required=True)
    cancellation_rules=graphene.String(required=True)
    withdrawal_rules=graphene.String(required=True)
    compensation_rules=graphene.String(required=True)
    sco_rules=graphene.String(required=True)
    currency=graphene.String(required=True)
    starting_price=graphene.String(required=True)
    bid_increment=graphene.String(required=True)
    buyer_fee=graphene.String(required=True)
    deposit_minimum=graphene.String(required=True)
    deposit_percent=graphene.String(required=True)
    settlement_mode=graphene.String(required=True)
    max_bids=graphene.Int(required=True)
    payment_hours=graphene.Int(required=True)
    starts_at=graphene.DateTime(required=True)
    ends_at=graphene.DateTime(required=True)


class PlanEvent(graphene.ObjectType):
    action=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    configuration=graphene.Field(AuctionConfiguration,required=True)
    product_snapshot=GenericScalar(required=True)
    message=graphene.String(required=True)
    actor_id=graphene.ID()
    created_at=graphene.DateTime(required=True)


class AuctionPlan(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    title=graphene.String(required=True)
    currency=graphene.String(required=True)
    starts_at=graphene.DateTime(required=True)
    ends_at=graphene.DateTime(required=True)
    product_id=graphene.UUID(required=True)
    product_name=graphene.String(required=True)
    owner_id=graphene.ID()
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    bidding_enabled=graphene.Boolean(required=True)
    publicly_listed=graphene.Boolean(required=True)
    inventory_reserved=graphene.Boolean(required=True)
    approval_scope=graphene.String(required=True)
    preview_reference=graphene.UUID()
    configuration=graphene.Field(AuctionConfiguration)
    product_snapshot=GenericScalar()
    events=graphene.List(graphene.NonNull(PlanEvent))
    created_at=graphene.DateTime(required=True)
    closed_at=graphene.DateTime()
    expires_at=graphene.DateTime()


class PlanPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(AuctionPlan),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AuctionPlanQuery(graphene.ObjectType):
    my_auction_plans=graphene.Field(PlanPage,before_id=graphene.ID(),status=graphene.String(),required=True)
    my_auction_plan=graphene.Field(AuctionPlan,id=graphene.ID(required=True),required=True)
    admin_auction_plans=graphene.Field(PlanPage,before_id=graphene.ID(),status=graphene.String(),required=True)
    admin_auction_plan=graphene.Field(AuctionPlan,id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_my_auction_plans(root,info,**values):return plans.listing(info.context,**values)
    @staticmethod
    def resolve_my_auction_plan(root,info,**values):return plans.detail(info.context,**values)
    @staticmethod
    def resolve_admin_auction_plans(root,info,**values):return plans.listing(info.context,staff=True,**values)
    @staticmethod
    def resolve_admin_auction_plan(root,info,**values):return plans.detail(info.context,staff=True,**values)


class PlanOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    plan=graphene.Field(AuctionPlan)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,**values):
    try:
        plan,changed=fn(**values)
        return PlanOperation(ok=True,changed=changed,plan=plan,errors=[])
    except DomainError as error:
        return PlanOperation(ok=False,changed=False,errors=[error.as_dict()])


class CreatePlan(graphene.Mutation):
    class Arguments:
        product_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        input=AuctionConfigurationInput(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):return execute(plans.create,info=info,**values)


class EditPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        input=AuctionConfigurationInput(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):return execute(plans.change,info=info,action='EDIT',**values)


class SubmitPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):return execute(plans.change,info=info,action='SUBMIT',**values)


class CancelPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):return execute(plans.change,info=info,action='CANCEL',**values)


class ReviewPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        message=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,decision,**values):
        if decision not in ('APPROVED','NEEDS_INFO','REJECTED','CANCELLED'):
            return PlanOperation(ok=False,changed=False,errors=[DomainError(ErrorCode.VALIDATION_INVALID,'decision').as_dict()])
        return execute(plans.change,info=info,action='ADMIN_CANCEL' if decision=='CANCELLED' else decision,**values)


class AuctionPlanMutation(graphene.ObjectType):
    create_my_demo_auction_plan=CreatePlan.Field()
    edit_my_demo_auction_plan=EditPlan.Field()
    submit_my_demo_auction_plan=SubmitPlan.Field()
    cancel_my_demo_auction_plan=CancelPlan.Field()
    review_demo_auction_plan=ReviewPlan.Field()
