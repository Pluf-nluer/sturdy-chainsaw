# SPDX-License-Identifier: AGPL-3.0-only
"""Owner listing intent and actual operator draft review, separate from catalog publication."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import listings as s


class ListingCard(graphene.ObjectType):
    reference=graphene.String(required=True)
    name=graphene.String(required=True)
    outcome=graphene.String(required=True)
    grade=graphene.String(required=True)
    certificate_number=graphene.String(required=True)
    organization=graphene.String()
    certificate_verified=graphene.Boolean(required=True)
    @staticmethod
    def resolve_certificate_verified(root,info):return False


class ListingOffer(graphene.ObjectType):
    submission_id=graphene.ID(required=True)
    result_id=graphene.ID(required=True)
    submission_revision=graphene.Int(required=True)
    store_id=graphene.ID(required=True)
    currency=graphene.String(required=True)
    terms_version=graphene.String(required=True)
    terms=graphene.String(required=True)
    offer_digest=graphene.String(required=True)
    cards=graphene.List(graphene.NonNull(ListingCard),required=True)
    conditions=graphene.List(graphene.NonNull(graphene.String),required=True)
    languages=graphene.List(graphene.NonNull(graphene.String),required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    publication_performed=graphene.Boolean(required=True)


class ListingTerms(graphene.ObjectType):
    version=graphene.String(required=True)
    notice=graphene.String(required=True)


class ListingEvent(graphene.ObjectType):
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    message=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class AdminListingEvent(ListingEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)
    evidence_reference=graphene.UUID()


class GradingListingRequest(graphene.ObjectType):
    id=graphene.UUID(required=True)
    submission_id=graphene.ID(required=True)
    result_id=graphene.ID(required=True)
    source_revision=graphene.Int(required=True)
    store_id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    title=graphene.String(required=True)
    price=graphene.String(required=True)
    currency=graphene.String(required=True)
    condition=graphene.String(required=True)
    language=graphene.String(required=True)
    product_id=graphene.UUID()
    draft_created=graphene.Boolean(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    native_write_performed=graphene.Boolean(required=True)
    publication_performed=graphene.Boolean(required=True)
    inventory_reserved=graphene.Boolean(required=True)
    certificate_verified=graphene.Boolean(required=True)
    card=graphene.Field(ListingCard)
    terms=graphene.Field(ListingTerms)
    seller_note=graphene.String()
    events=graphene.List(graphene.NonNull(ListingEvent))
    created_at=graphene.DateTime(required=True)
    closed_at=graphene.DateTime()
    private_expires_at=graphene.DateTime()


class AdminGradingListingRequest(GradingListingRequest):
    owner_id=graphene.ID(required=True)
    events=graphene.List(graphene.NonNull(AdminListingEvent))


class ListingPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(GradingListingRequest),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.UUID()


class AdminListingPage(ListingPage):
    items=graphene.List(graphene.NonNull(AdminGradingListingRequest),required=True)


class GradingListingQuery(graphene.ObjectType):
    my_grading_listing_offer=graphene.Field(ListingOffer,submission_id=graphene.ID(required=True),required=True)
    my_grading_listing_request=graphene.Field(GradingListingRequest,id=graphene.UUID(required=True),required=True)
    admin_grading_listing_request=graphene.Field(AdminGradingListingRequest,id=graphene.UUID(required=True),required=True)
    my_grading_listing_requests=graphene.Field(ListingPage,before_id=graphene.UUID(),status=graphene.String(),required=True)
    admin_grading_listing_requests=graphene.Field(AdminListingPage,before_id=graphene.UUID(),status=graphene.String(),required=True)
    @staticmethod
    def resolve_my_grading_listing_offer(root,info,**values):return s.offer(info.context,**values)
    @staticmethod
    def resolve_my_grading_listing_request(root,info,**values):return s.detail(info.context,**values)
    @staticmethod
    def resolve_admin_grading_listing_request(root,info,**values):return s.detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_listing_requests(root,info,**values):return s.listing(info.context,**values)
    @staticmethod
    def resolve_admin_grading_listing_requests(root,info,**values):return s.listing(info.context,staff=True,**values)


class ListingOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    request=graphene.Field(GradingListingRequest)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class AdminListingOperation(ListingOperation):
    request=graphene.Field(AdminGradingListingRequest)


def execute(fn,info,output=ListingOperation,**values):
    try:
        value,changed=fn(info.context,**values)
        return output(ok=True,changed=changed,request=value,errors=[])
    except DomainError as error:return output(ok=False,changed=False,errors=[error.as_dict()])


class RequestListing(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        card_reference=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
        expected_submission_revision=graphene.Int(required=True)
        offer_digest=graphene.String(required=True)
        price=graphene.String(required=True)
        currency=graphene.String(required=True)
        condition=graphene.String(required=True)
        language=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        title=graphene.String(default_value='')
        seller_note=graphene.String(default_value='')
    Output=ListingOperation
    @staticmethod
    def mutate(root,info,offer_digest,price,**values):return execute(s.create,info,offer_digest_value=offer_digest,price_value=price,**values)


class WithdrawListing(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(default_value='')
    Output=ListingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.decide,info,decision='WITHDRAWN',**values)


class ReviewListing(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(required=True)
        evidence_reference=graphene.UUID(required=True)
        product_type_id=graphene.ID(default_value='')
        internal_note=graphene.String(default_value='')
    Output=AdminListingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.decide,info,output=AdminListingOperation,staff=True,**values)


class GradingListingMutation(graphene.ObjectType):
    request_my_grading_listing=RequestListing.Field()
    withdraw_my_grading_listing_request=WithdrawListing.Field()
    admin_review_grading_listing_request=ReviewListing.Field()
