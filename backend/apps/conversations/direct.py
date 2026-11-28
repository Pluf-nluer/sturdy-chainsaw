# SPDX-License-Identifier: AGPL-3.0-only
"""Participant-only direct messages, explicit reads and durable command identities.

Lock participants by primary key, then the conversation and its records. Store
and comment contacts are server-resolved sources, never arbitrary account IDs.
No administrator permission grants access to another pair's private messages.
"""
import hashlib
import json
import uuid
import unicodedata
from datetime import timedelta
from types import SimpleNamespace
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Max
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.core import signing
from apps.accounts.models import User
from apps.accounts.backends import LocalAwareBackend
from apps.commerce.orders import actor as account_actor
from apps.commerce.demo_shipping import reference
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store
from .models import (DirectConversation as Conversation, DirectMessage as Message,
    DirectCommand as Command, DirectAttachment as Attachment, ProductComment)


def config():return settings.POLICY['direct_messaging']


def actor(request):
    user=account_actor(request)
    if user.role not in ('CUSTOMER','SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def uuid_value(value,field='id'):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def number(value,field='id'):
    if isinstance(value,bool) or not str(value).isascii() or not str(value).isdigit() or not 0<int(value)<2**63:
        raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    return int(value)


def text(value,field='body',maximum=None,empty=True):
    maximum=maximum or config()['body_max_length']
    if not isinstance(value,str) or len(value)>maximum:raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    value=unicodedata.normalize('NFC',value.replace('\r\n','\n').replace('\r','\n')).strip()
    if len(value)>maximum or not empty and not value or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID,field)
    return value


def fingerprint(value):return hashlib.sha256(json.dumps(value,separators=(',',':'),ensure_ascii=True,sort_keys=True).encode()).hexdigest()


def scope(user):
    return salted_hmac('direct-account-scope',str(user.pk)+':'+user.password+':'+str(user.session_version),algorithm='sha256').hexdigest()


def check_scope(user,value):
    import hmac
    if not isinstance(value,str) or not hmac.compare_digest(scope(user),value):
        raise DomainError(ErrorCode.CONFLICT,'accountScope','Your account changed. Reload messages before continuing.')


def access(request):
    user=actor(request)
    return dict(account_scope=scope(user),enabled=config()['enabled'],uploads_enabled=config()['enabled'] and config()['uploads_enabled'],
        max_file_bytes=settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB']*1024*1024,
        media_retention_days=settings.EXPERIENCE['MESSAGE_MEDIA_RETENTION_DAYS'])


def owned(user,id):
    row=Conversation.objects.select_related('low','high').filter(Q(low=user)|Q(high=user),pk=uuid_value(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return row


def lock(request,preview,account_scope):
    list(User.objects.select_for_update().filter(pk__in=[preview.low_id,preview.high_id]).order_by('pk'))
    user=actor(request);check_scope(user,account_scope)
    row=Conversation.objects.select_for_update().select_related('low','high').get(pk=preview.pk)
    if user.pk not in (row.low_id,row.high_id):raise DomainError(ErrorCode.NOT_FOUND,'id')
    return user,row


def peer(row,user):return row.high if row.low_id==user.pk else row.low


def interaction_available(row,user):
    from .models import CommentAuthorBlock
    return (not row.low_blocked and not row.high_blocked and LocalAwareBackend().user_can_authenticate(peer(row,user))
        and not CommentAuthorBlock.objects.filter(owner_id__in=[row.low_id,row.high_id],target_id__in=[row.low_id,row.high_id],status='ACTIVE').exists())


def available(row,user):
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if not interaction_available(row,user):raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)


def replay(user,ref,hashed):
    old=Command.objects.filter(actor=user,client_reference=ref).first()
    if old and old.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
    return old


def record(row,user,ref,hashed,kind,message=None):
    row.revision+=1;row.save(update_fields=['revision','updated_at'])
    return Command.objects.create(actor=user,client_reference=ref,digest=hashed,kind=kind,conversation=row,message=message,revision=row.revision)


def budget(user,kind,limit):
    # The actor lock serializes quota checks, including uploads and nonce writes.
    if Command.objects.filter(actor=user,kind=kind,created_at__gte=timezone.now()-timedelta(hours=1)).count()>=limit:
        raise DomainError(ErrorCode.RATE_LIMITED)


def contact(request,kind,source_id):
    user=actor(request)
    if kind=='STORE':
        row=Store.objects.select_related('owner').filter(pk=number(source_id),is_active=True,is_suspended=False).first()
        if row is None:raise DomainError(ErrorCode.NOT_FOUND,'sourceId')
        other=row.owner
    elif kind=='COMMENT':
        row=ProductComment.objects.select_related('product','author').filter(pk=number(source_id),status='PUBLISHED').first()
        if row is None:raise DomainError(ErrorCode.NOT_FOUND,'sourceId')
        from .services import visible_product
        visible_product(SimpleNamespace(context=request),row.product.saleor_id)
        other=row.author
    elif kind=='ORDER':
        order=OrderPlacement.objects.filter(pk=number(source_id),state='CREATED').first()
        if order is None:raise DomainError(ErrorCode.NOT_FOUND,'sourceId')
        rows=order.seller_entitlements.select_related('store','seller')
        if order.user_id==user.pk:
            bindings=list(rows[:2])
            if len(bindings)!=1:raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
            row=bindings[0];other=row.seller
        else:
            row=rows.filter(seller=user,store__owner=user).first()
            if row is None:raise DomainError(ErrorCode.NOT_FOUND,'sourceId')
            other=order.user
    else:raise DomainError(ErrorCode.VALIDATION_INVALID,'sourceKind')
    if user.pk==other.pk or not LocalAwareBackend().user_can_authenticate(other):raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
    if user.role not in ('SELLER','ADMIN') and other.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
    return user,other,row


def open_conversation(request,source_kind,source_id,client_reference,account_scope):
    ref=reference(client_reference);hashed=fingerprint(['OPEN',source_kind,str(source_id)])
    user=actor(request);check_scope(user,account_scope)
    old=replay(user,ref,hashed)
    if old:return conversation_view(owned(user,old.conversation_id),user),False
    user,other,source=contact(request,source_kind,source_id)
    with transaction.atomic():
        list(User.objects.select_for_update().filter(pk__in=[user.pk,other.pk]).order_by('pk'))
        user=actor(request);check_scope(user,account_scope)
        old=replay(user,ref,hashed)
        if old:return conversation_view(owned(user,old.conversation_id),user),False
        if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
        budget(user,'OPEN',config()['messages_per_hour'])
        # Resolve local ownership/status again after the potentially slow public read.
        if source_kind=='STORE':
            current=Store.objects.select_for_update().filter(pk=source.pk,owner=other,is_active=True,is_suspended=False).first()
            if current is None:raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
        elif source_kind=='COMMENT':
            if not ProductComment.objects.select_for_update().filter(pk=source.pk,author=other,status='PUBLISHED',product__store__is_active=True,product__store__is_suspended=False).exists():raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
        elif not OrderSellerEntitlement.objects.filter(pk=source.pk,seller_id=source.seller_id,store__owner_id=source.seller_id).exists():
            raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
        low,high=sorted([user.pk,other.pk]);existing=Conversation.objects.filter(low_id=low,high_id=high).first()
        if existing is None and Conversation.objects.filter(Q(low=user)|Q(high=user)).count()>=config()['max_conversations']:
            raise DomainError(ErrorCode.DIRECT_LIMIT)
        row,_=Conversation.objects.get_or_create(low_id=low,high_id=high)
        row=Conversation.objects.select_for_update().select_related('low','high').get(pk=row.pk)
        available(row,user)
        if user.role not in ('SELLER','ADMIN') and peer(row,user).role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.DIRECT_CONTACT_UNAVAILABLE)
        record(row,user,ref,hashed,'OPEN')
        return conversation_view(row,user),True


def attachment_view(row):
    expired=row.expires_at<=timezone.now() or row.state in ('EXPIRED','DELETED')
    return dict(id=row.pk,state='DELETED' if row.state=='DELETED' else 'EXPIRED' if expired else row.state,
        content_type=row.content_type,size=row.size,width=row.width,height=row.height,duration=row.duration,
        expires_at=row.expires_at,url=None if expired else '/api/messages/media/'+str(row.pk)+'/',created_at=row.created_at)


def message_view(row):
    quote=row.reply_to
    return dict(id=row.pk,conversation_id=row.conversation_id,body=None if row.deleted_at else row.body,
        display_name=row.author.display_name,role=row.author.role,revision=row.revision,edited_at=row.edited_at,
        deleted_at=row.deleted_at,created_at=row.created_at,
        quote=None if quote is None else dict(id=quote.pk,body=None if quote.deleted_at else quote.body,display_name=quote.author.display_name,edited_at=quote.edited_at,deleted_at=quote.deleted_at),
        attachments=[attachment_view(a) for a in row.attachments.order_by('created_at','id')])


def messages_query(row):return row.messages.select_related('author','reply_to__author').prefetch_related('attachments')


def conversation_view(row,user):
    other=peer(row,user);read=row.low_read if row.low_id==user.pk else row.high_read
    latest=messages_query(row).order_by('-id').first()
    return dict(id=row.pk,display_name=other.display_name,role=other.role,revision=row.revision,
        blocked_by_me=row.low_blocked if row.low_id==user.pk else row.high_blocked,
        can_send=config()['enabled'] and interaction_available(row,user),
        unread_count=row.messages.filter(author=other,id__gt=read,deleted_at__isnull=True).count(),
        last_message=None if latest is None else message_view(latest),created_at=row.created_at,updated_at=row.updated_at)


def size(first):
    value=config()['page_size'] if first is None else first
    if type(value) is not int or not 1<=value<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    return value


def inbox(request,first=None,before_id=None,search=None,unread_only=False):
    user=actor(request);rows=Conversation.objects.filter(Q(low=user)|Q(high=user)).select_related('low','high')
    search='' if search is None else text(search,'search',100)
    unread_only=False if unread_only is None else unread_only
    if type(unread_only) is not bool:raise DomainError(ErrorCode.VALIDATION_INVALID,'unreadOnly')
    if search:
        query=search
        rows=rows.filter(Q(low=user,high__display_name__icontains=query)|Q(high=user,low__display_name__icontains=query))
    if unread_only:
        from django.db.models import Exists,OuterRef,F
        incoming=Message.objects.filter(conversation_id=OuterRef('pk'),deleted_at__isnull=True).exclude(author=user)
        rows=rows.annotate(unread=Exists(incoming.filter(Q(conversation__low=user,id__gt=F('conversation__low_read'))|Q(conversation__high=user,id__gt=F('conversation__high_read'))))).filter(unread=True)
    rows=rows.annotate(sort_message=Max('messages__id',default=0))
    total=rows.count();boundary=fingerprint([scope(user),search,unread_only])
    if before_id is not None:
        try:
            cursor=signing.loads(before_id,salt='direct-inbox',max_age=3600)
            if cursor['scope']!=boundary:raise ValueError()
            last=number(cursor['last'],'beforeId') if cursor['last'] else 0
            key=uuid_value(cursor['id'],'beforeId')
        except (signing.BadSignature,ValueError,TypeError,KeyError):raise DomainError(ErrorCode.VALIDATION_INVALID,'beforeId') from None
        rows=rows.filter(Q(sort_message__lt=last)|Q(sort_message=last,pk__lt=key))
    batch=list(rows.order_by('-sort_message','-id')[:size(first)+1]);visible=batch[:size(first)]
    end=signing.dumps({'scope':boundary,'last':visible[-1].sort_message,'id':str(visible[-1].pk)},salt='direct-inbox') if visible else None
    return dict(items=[conversation_view(row,user) for row in visible],total_count=total,has_next_page=len(batch)>len(visible),end_id=end)



def detail(request,id):
    user=actor(request);return conversation_view(owned(user,id),user)


def messages(request,id,first=None,before_id=None,search=None):
    user=actor(request);row=owned(user,id);rows=messages_query(row)
    search='' if search is None else text(search,'search',100)
    if search:rows=rows.filter(body__icontains=search,deleted_at__isnull=True)
    total=rows.count()
    if before_id is not None:rows=rows.filter(pk__lt=number(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size(first)+1]);visible=batch[:size(first)]
    return dict(items=[message_view(m) for m in visible],total_count=total,has_next_page=len(batch)>len(visible),end_id=visible[-1].pk if visible else None)


def send(request,id,body,client_reference,account_scope,reply_to_id=None,attachment_ids=None):
    body=text(body);ref=reference(client_reference)
    if attachment_ids is None:attachment_ids=[]
    if not isinstance(attachment_ids,list) or len(attachment_ids)>config()['max_attachments']:raise DomainError(ErrorCode.VALIDATION_INVALID,'attachmentIds')
    ids=[uuid_value(v,'attachmentIds') for v in attachment_ids]
    if len(ids)!=len(set(ids)) or not body and not ids:raise DomainError(ErrorCode.VALIDATION_REQUIRED,'body')
    reply=None if reply_to_id is None else number(reply_to_id,'replyToId')
    user=actor(request);preview=owned(user,id)
    hashed=fingerprint(['SEND',str(preview.pk),body,reply,sorted(str(v) for v in ids)])
    with transaction.atomic():
        user,row=lock(request,preview,account_scope);old=replay(user,ref,hashed)
        if old:return message_view(messages_query(row).get(pk=old.message_id)),False
        available(row,user);budget(user,'SEND',config()['messages_per_hour'])
        parent=None if reply is None else row.messages.filter(pk=reply,deleted_at__isnull=True).first()
        if reply is not None and parent is None:raise DomainError(ErrorCode.NOT_FOUND,'replyToId')
        assets=list(Attachment.objects.select_for_update().filter(pk__in=ids,owner=user,conversation=row,state='READY',expires_at__gt=timezone.now()).order_by('pk'))
        if len(assets)!=len(ids):raise DomainError(ErrorCode.DIRECT_MEDIA_UNAVAILABLE,'attachmentIds')
        message=Message.objects.create(conversation=row,author=user,body=body,reply_to=parent)
        expiry=message.created_at+timedelta(days=settings.EXPERIENCE['MESSAGE_MEDIA_RETENTION_DAYS'])
        for asset in assets:asset.message=message;asset.state='ATTACHED';asset.expires_at=expiry;asset.save(update_fields=['message','state','expires_at'])
        command=record(row,user,ref,hashed,'SEND',message)
        from apps.notifications.services import emit
        emit('direct-message:'+str(message.pk),'MESSAGES','DIRECT_MESSAGE','New private message',
            'You have a new message. Open your inbox to read it.','/messages/'+str(row.pk),{'users':[peer(row,user).pk]})
        return message_view(messages_query(row).get(pk=message.pk)),True


def change_message(request,id,expected_revision,client_reference,account_scope,action,body=None):
    user=actor(request);message=Message.objects.select_related('conversation__low','conversation__high').filter(pk=number(id)).first()
    if message is None or message.author_id!=user.pk:raise DomainError(ErrorCode.NOT_FOUND,'id')
    if action not in ('EDIT','DELETE'):raise DomainError(ErrorCode.VALIDATION_INVALID,'action')
    if action=='DELETE' and body is not None:raise DomainError(ErrorCode.VALIDATION_INVALID,'body')
    value=text(body,empty=True) if action=='EDIT' else None
    if type(expected_revision) is not int or expected_revision<1:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    ref=reference(client_reference);hashed=fingerprint([action,message.pk,expected_revision,value])
    with transaction.atomic():
        user,row=lock(request,message.conversation,account_scope);old=replay(user,ref,hashed)
        if old:return message_view(messages_query(row).get(pk=message.pk)),False
        message=Message.objects.select_for_update().get(pk=message.pk)
        if message.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        if message.deleted_at:raise DomainError(ErrorCode.DIRECT_MESSAGE_REMOVED)
        if action=='EDIT':
            available(row,user);budget(user,'EDIT',config()['messages_per_hour'])
            if not value and not message.attachments.filter(state='ATTACHED',expires_at__gt=timezone.now()).exists():raise DomainError(ErrorCode.VALIDATION_REQUIRED,'body')
            message.body=value;message.edited_at=timezone.now()
        else:
            message.body='';message.deleted_at=timezone.now()
            message.attachments.update(state='DELETED')
        message.revision+=1;message.save(update_fields=['body','edited_at','deleted_at','revision'])
        record(row,user,ref,hashed,action,message)
        return message_view(messages_query(row).get(pk=message.pk)),True


def state(request,id,action,client_reference,account_scope,through_message_id=None,expected_revision=None):
    user=actor(request);preview=owned(user,id);ref=reference(client_reference)
    if action not in ('READ','BLOCK','UNBLOCK'):raise DomainError(ErrorCode.VALIDATION_INVALID,'action')
    if action=='READ' and expected_revision is not None:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    if action!='READ' and through_message_id is not None:raise DomainError(ErrorCode.VALIDATION_INVALID,'throughMessageId')
    through=number(through_message_id,'throughMessageId') if action=='READ' else None
    if action!='READ' and (type(expected_revision) is not int or expected_revision<1):raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    hashed=fingerprint([action,str(preview.pk),through,expected_revision])
    with transaction.atomic():
        user,row=lock(request,preview,account_scope);old=replay(user,ref,hashed)
        if old:return conversation_view(row,user),False
        budget(user,action,config()['messages_per_hour'])
        prefix='low' if row.low_id==user.pk else 'high'
        if action=='READ':
            if not row.messages.filter(pk=through).exists():raise DomainError(ErrorCode.NOT_FOUND,'throughMessageId')
            setattr(row,prefix+'_read',max(getattr(row,prefix+'_read'),through));row.save(update_fields=[prefix+'_read'])
        else:
            if row.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
            setattr(row,prefix+'_blocked',action=='BLOCK');row.save(update_fields=[prefix+'_blocked'])
        record(row,user,ref,hashed,action)
        return conversation_view(row,user),True


def drop_attachment(request,id,client_reference,account_scope):
    user=actor(request);asset=Attachment.objects.select_related('conversation__low','conversation__high').filter(pk=uuid_value(id),owner=user).first()
    if asset is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    ref=reference(client_reference);hashed=fingerprint(['DROP',str(asset.pk)])
    with transaction.atomic():
        user,row=lock(request,asset.conversation,account_scope);old=replay(user,ref,hashed)
        if old:return attachment_view(Attachment.objects.get(pk=asset.pk)),False
        asset=Attachment.objects.select_for_update().get(pk=asset.pk)
        if asset.message_id is not None:raise DomainError(ErrorCode.CONFLICT,'id','Remove the message to remove a sent attachment.')
        budget(user,'DROP',config()['uploads_per_hour'])
        asset.state='DELETED';asset.save(update_fields=['state']);record(row,user,ref,hashed,'DROP')
        return attachment_view(asset),True


def action_status(request,client_reference):
    """Read an owner's committed outcome without replaying a mutation or file."""
    user=actor(request)
    command=Command.objects.filter(actor=user,client_reference=reference(client_reference)).select_related('conversation__low','conversation__high').first()
    if command is None:return None
    row=owned(user,command.conversation_id)
    attachment=Attachment.objects.filter(command=command).first()
    return dict(kind=command.kind,created_at=command.created_at,conversation=conversation_view(row,user),
        message=message_view(messages_query(row).get(pk=command.message_id)) if command.message_id else None,
        attachment=attachment_view(attachment) if attachment else None)


def pending_uploads(request,id,first=None,before_id=None):
    user=actor(request);row=owned(user,id)
    rows=Attachment.objects.filter(conversation=row,owner=user,state='READY',expires_at__gt=timezone.now())
    total=rows.count()
    if before_id is not None:rows=rows.filter(pk__lt=uuid_value(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size(first)+1]);visible=batch[:size(first)]
    return dict(items=[attachment_view(a) for a in visible],total_count=total,has_next_page=len(batch)>len(visible),end_id=visible[-1].pk if visible else None)
