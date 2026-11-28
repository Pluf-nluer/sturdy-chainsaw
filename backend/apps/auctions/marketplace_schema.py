# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-scoped marketplace auctions, credit checkout, evidence and explicit SCO."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import marketplace as service


class MarketplaceAuctionInput(graphene.InputObjectType):
    title=graphene.String(required=True)
    terms=graphene.String(required=True)
    currency=graphene.String(required=True)
    starting_price=graphene.String(required=True)
    bid_increment=graphene.String(required=True)
    buyer_fee=graphene.String(required=True)
    guarantee_amount=graphene.String(required=True)
    starts_at=graphene.String(required=True)
    ends_at=graphene.String(required=True)
    payment_hours=graphene.Int(required=True)


class MarketplaceAuctionResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    auction=GenericScalar()
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,**kwargs):
    try: return MarketplaceAuctionResult(ok=True,auction=fn(**kwargs),errors=[])
    except DomainError as error: return MarketplaceAuctionResult(ok=False,errors=[error.as_dict()])




class CreateMarketplaceAuction(graphene.Mutation):
    class Arguments:
        product_id=graphene.UUID(required=True)
        input=MarketplaceAuctionInput(required=True)
        client_reference=graphene.UUID(required=True)
        simulation_accepted=graphene.Boolean(required=True)
    Output=MarketplaceAuctionResult
    @staticmethod
    def mutate(root,info,**kwargs): return execute(service.create,request=info.context,**kwargs)


class MarketplaceAuctionAction(graphene.Enum):
    BID='BID'
    REGISTER_LIMIT='REGISTER_LIMIT'
    RESOLVE_FAILURE='RESOLVE_FAILURE'
    INVITE_SCO='INVITE_SCO'
    CLOSE_UNSOLD='CLOSE_UNSOLD'
    ACCEPT_SCO='ACCEPT_SCO'
    DECLINE_SCO='DECLINE_SCO'
    PAY_SIMULATED='PAY_SIMULATED'
    DISPUTE_PAYMENT='DISPUTE_PAYMENT'


class ActOnMarketplaceAuction(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        action=MarketplaceAuctionAction(required=True)
        expected_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
        simulation_accepted=graphene.Boolean(required=True)
        value=graphene.String()
        offer_id=graphene.UUID()
        terms_digest=graphene.String()
        terms_accepted=graphene.Boolean(default_value=False)
        guarantee_accepted=graphene.Boolean(default_value=False)
        reason=graphene.String(default_value='')
    Output=MarketplaceAuctionResult
    @staticmethod
    def mutate(root,info,action,**kwargs):
        return execute(service.command,request=info.context,action=action.value,**kwargs)


class ReleaseReviewedMarketplaceOffer(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        offer_id = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
        reason = graphene.String(required=True)

    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        return execute(service.release_reviewed_offer, request=info.context, **values)




class AuctionCreditPolicy(graphene.Enum):
    PARTICIPATION = 'PARTICIPATION'
    BID_TOTAL = 'BID_TOTAL'
    PREFUNDED_LIMIT = 'PREFUNDED_LIMIT'


class PublishCreditMarketplaceAuction(graphene.Mutation):
    class Arguments:
        compensation_limit = graphene.String(default_value="0")
        product_id = graphene.UUID(required=True)
        input = MarketplaceAuctionInput(required=True)
        credit_policy = AuctionCreditPolicy(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
        accepted_terms = graphene.Boolean(required=True)
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, credit_policy, **values):
        from .stock import publish
        return execute(publish, request=info.context, credit_policy=credit_policy.value, **values)


class ReconcileMarketplaceInventory(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        cancel = graphene.Boolean(default_value=False)
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        from .stock import reconcile
        return execute(reconcile, request=info.context, **values)


class PrepareMarketplaceCheckout(graphene.Mutation):
    class Arguments:
        offer_id = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
        terms_digest = graphene.String(required=True)
        accepted_terms = graphene.Boolean(required=True)
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        from .checkout import prepare
        return execute(prepare, request=info.context, **values)


class ReconcileMarketplaceCheckout(graphene.Mutation):
    class Arguments:
        offer_id = graphene.UUID(required=True)
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        from .checkout import reconcile
        return execute(reconcile, request=info.context, **values)




class SubmitMarketplaceOfferEvidence(graphene.Mutation):
    class Arguments:
        offer_id = graphene.UUID(required=True)
        client_reference = graphene.UUID(required=True)
        statement = graphene.String(required=True)
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        from .review import submit
        return execute(submit, request=info.context, **values)


class ReviewMarketplaceOffer(graphene.Mutation):
    class Arguments:
        offer_id = graphene.UUID(required=True)
        action = graphene.String(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
        reason = graphene.String(required=True)
        evidence_ids = graphene.List(graphene.NonNull(graphene.ID), required=True)
        verified = graphene.Boolean(required=True)
        compensation_amount = graphene.String(default_value='0')
    Output = MarketplaceAuctionResult

    @staticmethod
    def mutate(root, info, **values):
        from .review import decide
        return execute(decide, request=info.context, **values)


class MarketplaceAuctionMutation(graphene.ObjectType):
    release_reviewed_marketplace_offer = ReleaseReviewedMarketplaceOffer.Field()
    create_marketplace_auction=CreateMarketplaceAuction.Field()
    act_on_marketplace_auction=ActOnMarketplaceAuction.Field()

    publish_credit_marketplace_auction = PublishCreditMarketplaceAuction.Field()
    reconcile_marketplace_inventory = ReconcileMarketplaceInventory.Field()
    prepare_marketplace_checkout = PrepareMarketplaceCheckout.Field()
    reconcile_marketplace_checkout = ReconcileMarketplaceCheckout.Field()
    submit_marketplace_offer_evidence = SubmitMarketplaceOfferEvidence.Field()
    review_marketplace_offer = ReviewMarketplaceOffer.Field()


class MarketplaceAuctionQuery(graphene.ObjectType):
    marketplace_auctions=GenericScalar(mine=graphene.Boolean(default_value=False),before=graphene.UUID(),required=True)
    marketplace_auction=GenericScalar(id=graphene.UUID(required=True),required=True)
    @staticmethod
    def resolve_marketplace_auctions(root,info,**kwargs): return service.listing(info.context,**kwargs)
    @staticmethod
    def resolve_marketplace_auction(root,info,**kwargs): return service.detail(info.context,**kwargs)


    marketplace_offer_review = GenericScalar(offer_id=graphene.UUID(required=True), before_evidence=graphene.ID(),first=graphene.Int(),required=True)

    @staticmethod
    def resolve_marketplace_offer_review(root, info, **values):
        from .review import detail
        return detail(info.context, **values)

    marketplace_product_inventory = GenericScalar(created_from=graphene.DateTime(),created_until=graphene.DateTime(),expires_before=graphene.DateTime(),product_id=graphene.UUID(required=True), warehouse_id=graphene.UUID(), kind=graphene.String(), before=graphene.String(),required=True)
    marketplace_inventory_intents = GenericScalar(search=graphene.String(),created_from=graphene.DateTime(),created_until=graphene.DateTime(),deadline_before=graphene.DateTime(),needs_review=graphene.Boolean(),product_id=graphene.UUID(), state=graphene.String(), first=graphene.Int(), before=graphene.ID(),required=True)
    marketplace_inventory_intent = GenericScalar(auction_id=graphene.UUID(required=True),before_event=graphene.ID(),required=True)

    @staticmethod
    def resolve_marketplace_product_inventory(root,info,**values):
        from .inventory import get
        return get(info.context,**values)

    @staticmethod
    def resolve_marketplace_inventory_intents(root,info,**values):
        from .inventory import intents
        return intents(info.context,**values)

    @staticmethod
    def resolve_marketplace_inventory_intent(root,info,**values):
        from .inventory import intent_detail
        return intent_detail(info.context,**values)
