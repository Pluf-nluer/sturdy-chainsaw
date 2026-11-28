# SPDX-License-Identifier: AGPL-3.0-only
"""Local-only simulation contract; no money, inventory or real winner claims."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from .schema import AuctionConfiguration
from . import simulation as s


class DemoAuctionSession(graphene.ObjectType):
    id=graphene.UUID(required=True)
    preview_id=graphene.UUID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    currency=graphene.String(required=True)
    configuration=graphene.Field(AuctionConfiguration,required=True)
    limits=GenericScalar(required=True)
    terms_digest=graphene.String(required=True)
    starts_at=graphene.DateTime(required=True)
    ends_at=graphene.DateTime(required=True)
    expires_at=graphene.DateTime(required=True)
    bid_count=graphene.Int(required=True)
    active_bid_count=graphene.Int(required=True)
    demo_leader_alias=graphene.UUID()
    current_demo_amount=graphene.String()
    next_minimum=graphene.String(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    real_bidding_enabled=graphene.Boolean(required=True)
    psp_verified=graphene.Boolean(required=True)
    real_funds_held=graphene.Boolean(required=True)
    inventory_reserved=graphene.Boolean(required=True)
    real_winner_selected=graphene.Boolean(required=True)
    order_created=graphene.Boolean(required=True)


class DemoGuaranteeEvent(graphene.ObjectType):
    status=graphene.String(required=True)
    amount=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class DemoAuctionParticipant(graphene.ObjectType):
    id=graphene.UUID(required=True)
    session_id=graphene.UUID(required=True)
    guarantee_revision=graphene.Int(required=True)
    guarantee_status=graphene.String(required=True)
    confirmed_demo_amount=graphene.String(required=True)
    guarantee_expires_at=graphene.DateTime()
    required_for_next_bid=graphene.String(required=True)
    sufficient_for_next_bid=graphene.Boolean(required=True)
    local_window_open=graphene.Boolean(required=True)
    bid_count=graphene.Int(required=True)
    accepted_terms_digest=graphene.String(required=True)
    source=graphene.String(required=True)
    psp_verified=graphene.Boolean(required=True)
    real_funds_held=graphene.Boolean(required=True)
    guarantee_events=graphene.List(graphene.NonNull(DemoGuaranteeEvent),required=True)


class AdminDemoAuctionParticipant(DemoAuctionParticipant):
    user_id=graphene.ID(required=True)


class DemoAuctionBid(graphene.ObjectType):
    id=graphene.ID(required=True)
    session_id=graphene.UUID(required=True)
    session_revision=graphene.Int(required=True)
    sequence=graphene.Int(required=True)
    amount=graphene.String(required=True)
    participant_alias=graphene.UUID(required=True)
    withdrawn=graphene.Boolean(required=True)
    withdrawn_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)


class AuctionSimulationQuery(graphene.ObjectType):
    demo_auction_simulation=graphene.Field(DemoAuctionSession,id=graphene.UUID(required=True),required=True)
    demo_auction_simulation_for_preview=graphene.Field(DemoAuctionSession,id=graphene.UUID(required=True))
    my_demo_auction_participation=graphene.Field(DemoAuctionParticipant,id=graphene.UUID(required=True))
    my_demo_auction_bids=graphene.List(graphene.NonNull(DemoAuctionBid),id=graphene.UUID(required=True),required=True)
    admin_demo_auction_participants=graphene.List(graphene.NonNull(AdminDemoAuctionParticipant),id=graphene.UUID(required=True),required=True)
    @staticmethod
    def resolve_demo_auction_simulation(root,info,**values):return s.detail(info,**values)
    @staticmethod
    def resolve_demo_auction_simulation_for_preview(root,info,**values):return s.for_preview(info,**values)
    @staticmethod
    def resolve_my_demo_auction_participation(root,info,**values):return s.mine(info,**values)
    @staticmethod
    def resolve_my_demo_auction_bids(root,info,**values):return s.my_bids(info,**values)
    @staticmethod
    def resolve_admin_demo_auction_participants(root,info,**values):return s.participants(info,**values)


class SessionOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    session=graphene.Field(DemoAuctionSession)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class MemberOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    participant=graphene.Field(DemoAuctionParticipant)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class BidOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    bid=graphene.Field(DemoAuctionBid)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,output,key,**values):
    try:
        value,changed=fn(**values)
        return output(ok=True,changed=changed,errors=[],**{key:value})
    except DomainError as error:return output(ok=False,changed=False,errors=[error.as_dict()])


class CreateSimulation(graphene.Mutation):
    class Arguments:
        preview_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=SessionOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.create,SessionOperation,'session',info=info,**values)


class ChangeSimulation(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=SessionOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.stage,SessionOperation,'session',info=info,**values)


class RegisterSimulation(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        terms_digest=graphene.String(required=True)
        terms_accepted=graphene.Boolean(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=MemberOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.register,MemberOperation,'participant',info=info,**values)


class RecordGuarantee(graphene.Mutation):
    class Arguments:
        participant_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        amount=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=MemberOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.guarantee,MemberOperation,'participant',info=info,**values)


class PlaceSimulatedBid(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        amount=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=BidOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.bid,BidOperation,'bid',info=info,**values)


class AuctionSimulationMutation(graphene.ObjectType):
    create_my_local_auction_simulation=CreateSimulation.Field()
    change_local_auction_simulation=ChangeSimulation.Field()
    register_my_local_auction_participation=RegisterSimulation.Field()
    record_demo_auction_guarantee=RecordGuarantee.Field()
    place_my_simulated_auction_bid=PlaceSimulatedBid.Field()
