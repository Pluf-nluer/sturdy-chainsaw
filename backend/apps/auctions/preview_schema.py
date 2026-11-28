# SPDX-License-Identifier: AGPL-3.0-only
"""Separate public preview and private publication/follow contracts; no live bidding claims."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from .schema import AuctionConfiguration
from . import previews


class PreviewStore(graphene.ObjectType):
    id=graphene.ID(required=True)
    name=graphene.String(required=True)
    slug=graphene.String(required=True)


class PreviewProduct(graphene.ObjectType):
    id=graphene.ID(required=True)
    name=graphene.String(required=True)
    slug=graphene.String(required=True)
    thumbnail_url=graphene.String()


class PublicPreviewSummary(graphene.ObjectType):
    id=graphene.UUID(required=True)
    title=graphene.String(required=True)
    currency=graphene.String(required=True)
    starts_at=graphene.DateTime(required=True)
    ends_at=graphene.DateTime(required=True)
    store=graphene.Field(PreviewStore,required=True)
    product=graphene.Field(PreviewProduct,required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    bidding_enabled=graphene.Boolean(required=True)
    inventory_reserved=graphene.Boolean(required=True)
    guarantee_verified=graphene.Boolean(required=True)
    approval_scope=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class PublicAuctionPreview(PublicPreviewSummary):
    configuration=graphene.Field(AuctionConfiguration,required=True)


class PublicPreviewPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(PublicPreviewSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.UUID()


class PreviewHistory(graphene.ObjectType):
    status=graphene.String(required=True)
    reason=graphene.String(required=True)
    revision=graphene.Int(required=True)
    actor_id=graphene.ID()
    created_at=graphene.DateTime(required=True)


class PrivateAuctionPreview(graphene.ObjectType):
    id=graphene.UUID(required=True)
    plan_id=graphene.ID(required=True)
    plan_revision=graphene.Int(required=True)
    owner_id=graphene.ID()
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    configuration=graphene.Field(AuctionConfiguration,required=True)
    product_snapshot=GenericScalar(required=True)
    events=graphene.List(graphene.NonNull(PreviewHistory),required=True)
    is_demo=graphene.Boolean(required=True)
    bidding_enabled=graphene.Boolean(required=True)
    created_at=graphene.DateTime(required=True)


class AuctionPreviewFollow(graphene.ObjectType):
    id=graphene.ID(required=True)
    preview_id=graphene.UUID(required=True)
    active=graphene.Boolean(required=True)
    created_at=graphene.DateTime(required=True)
    withdrawn_at=graphene.DateTime()
    expires_at=graphene.DateTime()
    available=graphene.Boolean()
    preview=graphene.Field(PublicPreviewSummary)


class AuctionFollowPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(AuctionPreviewFollow),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AuctionPreviewQuery(graphene.ObjectType):
    demo_auction_previews=graphene.Field(PublicPreviewPage,before_id=graphene.UUID(),search=graphene.String(),currency=graphene.String(),required=True)
    demo_auction_preview=graphene.Field(PublicAuctionPreview,id=graphene.UUID(required=True),required=True)
    my_auction_preview_publication=graphene.Field(PrivateAuctionPreview,id=graphene.UUID(required=True),required=True)
    admin_auction_preview_publication=graphene.Field(PrivateAuctionPreview,id=graphene.UUID(required=True),required=True)
    my_demo_auction_follows=graphene.Field(AuctionFollowPage,before_id=graphene.ID(),include_unfollowed=graphene.Boolean(default_value=False),required=True)
    @staticmethod
    def resolve_demo_auction_previews(root,info,**values):return previews.listing(info,**values)
    @staticmethod
    def resolve_demo_auction_preview(root,info,**values):return previews.detail(info,**values)
    @staticmethod
    def resolve_my_auction_preview_publication(root,info,**values):return previews.private_detail(info.context,**values)
    @staticmethod
    def resolve_admin_auction_preview_publication(root,info,**values):return previews.private_detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_demo_auction_follows(root,info,**values):return previews.follows(info,**values)


class PublicationOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    publication=graphene.Field(PrivateAuctionPreview)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def publication(fn,**values):
    try:
        value,changed=fn(**values)
        return PublicationOperation(ok=True,changed=changed,publication=value,errors=[])
    except DomainError as error:return PublicationOperation(ok=False,changed=False,errors=[error.as_dict()])


class PublishPreview(graphene.Mutation):
    class Arguments:
        plan_id=graphene.ID(required=True)
        expected_plan_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
        demo_accepted=graphene.Boolean(required=True)
        public_accepted=graphene.Boolean(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):return publication(previews.publish,info=info,**values)


class WithdrawPreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):return publication(previews.remove,request=info.context,**values)


class HidePreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        demo_accepted=graphene.Boolean(required=True)
        reason=graphene.String(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):return publication(previews.remove,request=info.context,staff=True,**values)


class FollowOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    follow=graphene.Field(AuctionPreviewFollow)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def follow_result(fn,**values):
    try:
        value,changed=fn(**values)
        return FollowOperation(ok=True,changed=changed,follow=value,errors=[])
    except DomainError as error:return FollowOperation(ok=False,changed=False,errors=[error.as_dict()])


class FollowPreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=FollowOperation
    @staticmethod
    def mutate(root,info,**values):return follow_result(previews.follow,info=info,**values)


class UnfollowPreview(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=FollowOperation
    @staticmethod
    def mutate(root,info,**values):return follow_result(previews.unfollow,request=info.context,**values)


class AuctionPreviewMutation(graphene.ObjectType):
    publish_my_demo_auction_preview=PublishPreview.Field()
    withdraw_my_demo_auction_preview=WithdrawPreview.Field()
    hide_demo_auction_preview=HidePreview.Field()
    follow_demo_auction_preview=FollowPreview.Field()
    unfollow_my_demo_auction_preview=UnfollowPreview.Field()
