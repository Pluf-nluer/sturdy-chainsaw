# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only inbox with a stable category catalog, keyset filtering and subscription APIs."""
import graphene
from apps.accounts.schema import Result, execute, IssueType
from apps.core.errors import DomainError
from . import services as s


class NotificationCategory(graphene.ObjectType):
    id=graphene.String(required=True)
    label=graphene.String(required=True)
    description=graphene.String(required=True)
    total_count=graphene.Int(required=True)
    unread_count=graphene.Int(required=True)
    enabled=graphene.Boolean(required=True)


class NotificationType(graphene.ObjectType):
    id=graphene.ID(required=True)
    category=graphene.String(required=True)
    kind=graphene.String(required=True)
    title=graphene.String(required=True)
    body=graphene.String(required=True)
    target=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    read_at=graphene.DateTime()
    @staticmethod
    def resolve_category(root,info): return root.event.category
    @staticmethod
    def resolve_kind(root,info): return root.event.kind
    @staticmethod
    def resolve_title(root,info): return root.event.title
    @staticmethod
    def resolve_body(root,info): return root.event.body
    @staticmethod
    def resolve_created_at(root,info): return root.event.created_at


class NotificationPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(NotificationType),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_cursor=graphene.String()
    latest_id=graphene.ID()


class NotificationSummary(graphene.ObjectType):
    unread_count=graphene.Int(required=True)
    latest_id=graphene.ID()
    categories=graphene.List(graphene.NonNull(NotificationCategory),required=True)


class NotificationSubscription(graphene.ObjectType):
    id=graphene.ID(required=True)
    kind=graphene.String(required=True)
    object_id=graphene.ID(required=True)
    label=graphene.String(required=True)
    target=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class SubscriptionPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(NotificationSubscription),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class StoreNewsType(graphene.ObjectType):
    published=graphene.Boolean(required=True)
    id=graphene.ID(required=True)
    title=graphene.String(required=True)
    body=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class StoreNewsPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(StoreNewsType),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class NotificationSort(graphene.Enum):
    NEWEST='NEWEST'
    OLDEST='OLDEST'
    UNREAD_FIRST='UNREAD_FIRST'


class SubscriptionKind(graphene.Enum):
    STORE='STORE'
    PRODUCT='PRODUCT'
    AUCTION='AUCTION'
    PREVIEW='PREVIEW'


def numeric(value,field='id'):
    from apps.core.errors import DomainError,ErrorCode
    try:
        v=int(value)
        if not 1<=v<=9223372036854775807: raise ValueError()
        return v
    except (ValueError,TypeError): raise DomainError(ErrorCode.VALIDATION_INVALID,field)


class NotificationQuery(graphene.ObjectType):
    notification_categories=graphene.List(graphene.NonNull(NotificationCategory),required=True)
    my_notification_summary=graphene.Field(NotificationSummary,required=True)
    my_notifications=graphene.Field(NotificationPage,category=graphene.String(),unread_only=graphene.Boolean(default_value=False),
        sort=NotificationSort(default_value=NotificationSort.NEWEST),after=graphene.String(),first=graphene.Int(default_value=20),required=True)
    my_notification_subscriptions=graphene.Field(SubscriptionPage,kind=SubscriptionKind(),before_id=graphene.ID(),first=graphene.Int(default_value=20),required=True)
    is_notification_followed=graphene.Boolean(kind=SubscriptionKind(required=True),object_id=graphene.ID(required=True),required=True)
    store_news=graphene.Field(StoreNewsPage,store_id=graphene.ID(required=True),before_id=graphene.ID(),first=graphene.Int(default_value=10),required=True)
    @staticmethod
    def resolve_notification_categories(root,info): return s.categories(info.context)
    @staticmethod
    def resolve_my_notification_summary(root,info): return s.summary(info.context)
    @staticmethod
    def resolve_my_notifications(root,info,sort,**kwargs): return s.inbox(info.context,sort=sort.value if sort else "NEWEST",**kwargs)
    @staticmethod
    def resolve_my_notification_subscriptions(root,info,kind=None,before_id=None,**kwargs):
        return s.subscriptions(info.context,kind=kind.value if kind else None,before_id=numeric(before_id) if before_id else None,**kwargs)
    @staticmethod
    def resolve_is_notification_followed(root,info,kind,**kwargs): return s.subscription_state(info.context,kind.value,**kwargs)
    @staticmethod
    def resolve_store_news(root,info,store_id,before_id=None,**kwargs):
        return s.news(info.context,numeric(store_id),before_id=numeric(before_id) if before_id else None,**kwargs)


class MarkNotificationRead(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        read=graphene.Boolean(default_value=True)
    Output=Result
    @staticmethod
    def mutate(root,info,id,read): return execute(lambda: s.mark_read(info.context,numeric(id),read))


class MarkNotificationsRead(graphene.Mutation):
    class Arguments:
        up_to_id=graphene.ID(required=True)
        category=graphene.String()
    Output=Result
    @staticmethod
    def mutate(root,info,up_to_id,category=None): return execute(lambda: s.mark_all(info.context,numeric(up_to_id,'upToId'),category))


class SetNotificationPreference(graphene.Mutation):
    class Arguments:
        category=graphene.String(required=True)
        enabled=graphene.Boolean(required=True)
    Output=Result
    @staticmethod
    def mutate(root,info,**kwargs): return execute(s.preference,request=info.context,**kwargs)


class SetNotificationSubscription(graphene.Mutation):
    class Arguments:
        kind=SubscriptionKind(required=True)
        object_id=graphene.ID(required=True)
        followed=graphene.Boolean(required=True)
    Output=Result
    @staticmethod
    def mutate(root,info,kind,**kwargs): return execute(s.set_subscription,request=info.context,kind=kind.value,**kwargs)


class PublishStoreNewsResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    news=graphene.Field(StoreNewsType)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class PublishMyStoreNews(graphene.Mutation):
    class Arguments:
        title=graphene.String(required=True)
        body=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
    Output=PublishStoreNewsResult
    @staticmethod
    def mutate(root,info,**kwargs):
        try:
            row=s.publish_news(request=info.context,**kwargs)
            return PublishStoreNewsResult(ok=True,changed=row.notification_created,news=row,errors=[])
        except DomainError as error:return PublishStoreNewsResult(ok=False,changed=False,errors=[error.as_dict()])


class WithdrawMyStoreNews(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=Result
    @staticmethod
    def mutate(root,info,id): return execute(lambda: s.withdraw_news(info.context,numeric(id)))


class NotificationMutation(graphene.ObjectType):
    mark_notification_read=MarkNotificationRead.Field()
    mark_notifications_read=MarkNotificationsRead.Field()
    set_notification_preference=SetNotificationPreference.Field()
    set_notification_subscription=SetNotificationSubscription.Field()
    publish_my_store_news=PublishMyStoreNews.Field()
    withdraw_my_store_news=WithdrawMyStoreNews.Field()
