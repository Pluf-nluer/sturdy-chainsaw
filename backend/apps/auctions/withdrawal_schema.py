# SPDX-License-Identifier: AGPL-3.0-only
"""Private local simulated bid withdrawal API."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from . import withdrawals as w
from .simulation_schema import execute


class WithdrawalEvent(graphene.ObjectType):
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    session_revision=graphene.Int(required=True)
    demo_leader_alias=graphene.UUID()
    demo_amount=graphene.String()
    created_at=graphene.DateTime(required=True)
    actor_id=graphene.ID()


class BidWithdrawal(graphene.ObjectType):
    id=graphene.UUID(required=True)
    session_id=graphene.UUID(required=True)
    bid_id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    reason=graphene.String(required=True)
    details=graphene.String(required=True)
    evidence_reference=graphene.UUID()
    context=GenericScalar(required=True)
    decision_message=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    closed_at=graphene.DateTime()
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    real_bid_withdrawn=graphene.Boolean(required=True)
    real_guarantee_released=graphene.Boolean(required=True)
    demo_bid_withdrawn=graphene.Boolean(required=True)
    events=graphene.List(graphene.NonNull(WithdrawalEvent),required=True)


class AdminBidWithdrawal(BidWithdrawal):
    requester_user_id=graphene.ID(required=True)


class WithdrawalQuery(graphene.ObjectType):
    my_simulated_bid_withdrawal_requests=graphene.List(graphene.NonNull(BidWithdrawal),session_id=graphene.UUID(required=True),required=True)
    admin_simulated_bid_withdrawal_requests=graphene.List(graphene.NonNull(AdminBidWithdrawal),session_id=graphene.UUID(required=True),required=True)
    @staticmethod
    def resolve_my_simulated_bid_withdrawal_requests(root,info,**values):return w.listing(info,**values)
    @staticmethod
    def resolve_admin_simulated_bid_withdrawal_requests(root,info,**values):return w.listing(info,staff=True,**values)


class WithdrawalOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    request=graphene.Field(BidWithdrawal)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class AdminWithdrawalOperation(WithdrawalOperation):
    request=graphene.Field(AdminBidWithdrawal)


class RequestWithdrawal(graphene.Mutation):
    class Arguments:
        bid_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_session_revision=graphene.Int(required=True)
        reason=graphene.String(required=True)
        details=graphene.String(required=True)
        evidence_reference=graphene.UUID()
        demo_accepted=graphene.Boolean(required=True)
    Output=WithdrawalOperation
    @staticmethod
    def mutate(root,info,**values):return execute(w.request,WithdrawalOperation,'request',info=info,**values)


class CancelWithdrawal(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=WithdrawalOperation
    @staticmethod
    def mutate(root,info,**values):return execute(w.cancel,WithdrawalOperation,'request',info=info,**values)


class ReviewWithdrawal(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_session_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        message=graphene.String(required=True)
        policy_checked=graphene.Boolean(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=AdminWithdrawalOperation
    @staticmethod
    def mutate(root,info,**values):return execute(w.decide,AdminWithdrawalOperation,'request',info=info,**values)


class WithdrawalMutation(graphene.ObjectType):
    request_my_simulated_bid_withdrawal=RequestWithdrawal.Field()
    cancel_my_simulated_bid_withdrawal=CancelWithdrawal.Field()
    review_simulated_bid_withdrawal=ReviewWithdrawal.Field()
