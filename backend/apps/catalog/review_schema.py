# SPDX-License-Identifier: AGPL-3.0-only
"""Seller reputation API: receipt-confirmed reviews, bounded public pages and moderated responses."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import reviews


class ReviewResponse(graphene.ObjectType):
    id=graphene.ID(required=True)
    body=graphene.String(required=True)
    status=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class TransactionSellerReview(graphene.ObjectType):
    id=graphene.ID(required=True)
    store_id=graphene.ID(required=True)
    order_id=graphene.ID()
    buyer_label=graphene.String(required=True)
    verified_purchase=graphene.Boolean(required=True)
    source=graphene.String(required=True)
    stars=graphene.Int()
    body=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    reply=graphene.Field(ReviewResponse)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class SellerReviewPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(TransactionSellerReview),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class ReputationBucket(graphene.ObjectType):
    stars=graphene.Int(required=True)
    count=graphene.Int(required=True)


class SellerReputation(graphene.ObjectType):
    store_id=graphene.ID(required=True)
    review_count=graphene.Int(required=True)
    average_stars=graphene.Decimal()
    distribution=graphene.List(graphene.NonNull(ReputationBucket),required=True)
    source=graphene.String(required=True)


class ReviewableStore(graphene.ObjectType):
    store_id=graphene.ID(required=True)
    store_name=graphene.String(required=True)
    already_reviewed=graphene.Boolean(required=True)


class SellerReviewQuery(graphene.ObjectType):
    seller_reviews=graphene.Field(SellerReviewPage,store_slug=graphene.String(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    seller_reputation=graphene.Field(SellerReputation,store_slug=graphene.String(required=True),required=True)
    my_seller_reviews=graphene.Field(SellerReviewPage,first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_store_reviews=graphene.Field(SellerReviewPage,first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_seller_reviews=graphene.Field(SellerReviewPage,status=graphene.String(default_value='PENDING'),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_reviewable_stores=graphene.List(graphene.NonNull(ReviewableStore),order_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_seller_reviews(root,info,**values):return reviews.listing(info.context,**values)
    @staticmethod
    def resolve_seller_reputation(root,info,**values):return reviews.reputation(info.context,**values)
    @staticmethod
    def resolve_my_seller_reviews(root,info,**values):return reviews.mine(info.context,**values)
    @staticmethod
    def resolve_my_store_reviews(root,info,**values):return reviews.seller(info.context,**values)
    @staticmethod
    def resolve_admin_seller_reviews(root,info,**values):return reviews.queue(info.context,**values)
    @staticmethod
    def resolve_my_reviewable_stores(root,info,**values):return reviews.reviewable(info.context,**values)


class ReviewOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    review=graphene.Field(TransactionSellerReview)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:
        review,changed=fn(request,**values)
        return ReviewOperation(ok=True,changed=changed,review=review,errors=[])
    except DomainError as error:return ReviewOperation(ok=False,changed=False,review=None,errors=[error.as_dict()])


class CreateSellerReview(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        store_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        stars=graphene.Int(required=True)
        body=graphene.String(default_value='')
    Output=ReviewOperation
    @staticmethod
    def mutate(root,info,**values):return execute(reviews.create,info.context,**values)


class ReplyToSellerReview(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        body=graphene.String(required=True)
    Output=ReviewOperation
    @staticmethod
    def mutate(root,info,**values):return execute(reviews.reply,info.context,**values)


class ModerateSellerReview(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        target=graphene.String(required=True)
        status=graphene.String(required=True)
        reason=graphene.String(required=True)
    Output=ReviewOperation
    @staticmethod
    def mutate(root,info,**values):return execute(reviews.moderate,info.context,**values)


class WithdrawSellerReview(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
    Output=ReviewOperation
    @staticmethod
    def mutate(root,info,**values):return execute(reviews.withdraw,info.context,**values)


class SellerReviewMutation(graphene.ObjectType):
    create_my_seller_review=CreateSellerReview.Field()
    reply_to_my_store_review=ReplyToSellerReview.Field()
    admin_moderate_seller_review=ModerateSellerReview.Field()
    withdraw_my_seller_review=WithdrawSellerReview.Field()
