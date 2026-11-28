# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit participant-only types; no contact IDs, filenames or filesystem keys."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import direct as service


class DirectAttachmentView(graphene.ObjectType):
    id=graphene.UUID(required=True)
    state=graphene.String(required=True)
    content_type=graphene.String(required=True)
    size=graphene.BigInt(required=True)
    width=graphene.Int(required=True)
    height=graphene.Int(required=True)
    duration=graphene.Decimal()
    expires_at=graphene.DateTime(required=True)
    url=graphene.String()
    created_at=graphene.DateTime(required=True)


class DirectQuote(graphene.ObjectType):
    id=graphene.ID(required=True)
    body=graphene.String()
    display_name=graphene.String(required=True)
    edited_at=graphene.DateTime()
    deleted_at=graphene.DateTime()


class DirectMessageView(graphene.ObjectType):
    id=graphene.ID(required=True)
    conversation_id=graphene.UUID(required=True)
    body=graphene.String()
    display_name=graphene.String(required=True)
    role=graphene.String(required=True)
    revision=graphene.Int(required=True)
    edited_at=graphene.DateTime()
    deleted_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    quote=graphene.Field(DirectQuote)
    attachments=graphene.List(graphene.NonNull(DirectAttachmentView),required=True)


class DirectConversationView(graphene.ObjectType):
    id=graphene.UUID(required=True)
    display_name=graphene.String(required=True)
    role=graphene.String(required=True)
    revision=graphene.Int(required=True)
    blocked_by_me=graphene.Boolean(required=True)
    can_send=graphene.Boolean(required=True)
    unread_count=graphene.Int(required=True)
    last_message=graphene.Field(DirectMessageView)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class DirectConversationPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(DirectConversationView),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.String()


class DirectMessagePage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(DirectMessageView),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class DirectAccess(graphene.ObjectType):
    account_scope=graphene.String(required=True)
    enabled=graphene.Boolean(required=True)
    uploads_enabled=graphene.Boolean(required=True)
    max_file_bytes=graphene.BigInt(required=True)
    media_retention_days=graphene.Int(required=True)


class DirectActionStatus(graphene.ObjectType):
    kind=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    conversation=graphene.Field(DirectConversationView,required=True)
    message=graphene.Field(DirectMessageView)
    attachment=graphene.Field(DirectAttachmentView)


class DirectUploadPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(DirectAttachmentView),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.UUID()


class DirectMessagingQuery(graphene.ObjectType):
    my_message_action=graphene.Field(DirectActionStatus,client_reference=graphene.UUID(required=True))
    my_pending_message_uploads=graphene.Field(DirectUploadPage,id=graphene.UUID(required=True),first=graphene.Int(),before_id=graphene.UUID(),required=True)
    @staticmethod
    def resolve_my_message_action(root,info,**values):return service.action_status(info.context,**values)
    @staticmethod
    def resolve_my_pending_message_uploads(root,info,**values):return service.pending_uploads(info.context,**values)

    my_messaging_access=graphene.Field(DirectAccess,required=True)
    my_conversations=graphene.Field(DirectConversationPage,first=graphene.Int(),before_id=graphene.String(),search=graphene.String(),unread_only=graphene.Boolean(),required=True)
    my_conversation=graphene.Field(DirectConversationView,id=graphene.UUID(required=True),required=True)
    my_conversation_messages=graphene.Field(DirectMessagePage,id=graphene.UUID(required=True),first=graphene.Int(),before_id=graphene.ID(),search=graphene.String(),required=True)
    @staticmethod
    def resolve_my_messaging_access(root,info):return service.access(info.context)
    @staticmethod
    def resolve_my_conversations(root,info,**values):return service.inbox(info.context,**values)
    @staticmethod
    def resolve_my_conversation(root,info,**values):return service.detail(info.context,**values)
    @staticmethod
    def resolve_my_conversation_messages(root,info,**values):return service.messages(info.context,**values)


class DirectResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    recorded=graphene.Boolean(required=True)
    conversation=graphene.Field(DirectConversationView)
    message=graphene.Field(DirectMessageView)
    attachment=graphene.Field(DirectAttachmentView)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def result(call,request,key,**values):
    try:
        value,recorded=call(request,**values)
        return DirectResult(ok=True,recorded=recorded,errors=[],**{key:value})
    except DomainError as error:return DirectResult(ok=False,recorded=False,errors=[error.as_dict()])


class OpenMyConversation(graphene.Mutation):
    class Arguments:
        source_kind=graphene.String(required=True)
        source_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        account_scope=graphene.String(required=True)
    Output=DirectResult
    @staticmethod
    def mutate(root,info,**values):return result(service.open_conversation,info.context,'conversation',**values)


class SendMyDirectMessage(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        body=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
        account_scope=graphene.String(required=True)
        reply_to_id=graphene.ID()
        attachment_ids=graphene.List(graphene.NonNull(graphene.UUID))
    Output=DirectResult
    @staticmethod
    def mutate(root,info,**values):return result(service.send,info.context,'message',**values)


class ChangeMyDirectMessage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
        account_scope=graphene.String(required=True)
        action=graphene.String(required=True)
        body=graphene.String()
    Output=DirectResult
    @staticmethod
    def mutate(root,info,**values):return result(service.change_message,info.context,'message',**values)


class SetMyConversationState(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        action=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
        account_scope=graphene.String(required=True)
        through_message_id=graphene.ID()
        expected_revision=graphene.Int()
    Output=DirectResult
    @staticmethod
    def mutate(root,info,**values):return result(service.state,info.context,'conversation',**values)


class DropMyMessageUpload(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        account_scope=graphene.String(required=True)
    Output=DirectResult
    @staticmethod
    def mutate(root,info,**values):return result(service.drop_attachment,info.context,'attachment',**values)


class DirectMessagingMutation(graphene.ObjectType):
    open_my_conversation=OpenMyConversation.Field()
    send_my_direct_message=SendMyDirectMessage.Field()
    change_my_direct_message=ChangeMyDirectMessage.Field()
    set_my_conversation_state=SetMyConversationState.Field()
    drop_my_message_upload=DropMyMessageUpload.Field()
