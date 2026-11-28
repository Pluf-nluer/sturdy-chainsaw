# SPDX-License-Identifier: AGPL-3.0-only
"""Product discussion records with explicit moderation and retry identities."""
import uuid
from django.conf import settings
from django.db import models


class ProductComment(models.Model):
    """One root comment or one-level seller reply; body is always plain text."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending moderation'
        PUBLISHED = 'PUBLISHED', 'Published'
        HIDDEN = 'HIDDEN', 'Hidden'
        DELETED = 'DELETED', 'Deleted'

    product = models.ForeignKey('catalog.ManagedProduct', on_delete=models.PROTECT, related_name='comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='product_comments')
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='replies')
    client_reference = models.UUIDField()
    body = models.TextField(max_length=5000, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('moderate_product_comments', 'Review, publish, hide and redact product comments')]
        constraints = [
            models.UniqueConstraint(fields=['author', 'client_reference'], name='comment_author_retry_unique'),
            models.CheckConstraint(condition=models.Q(revision__gt=0), name='comment_revision_positive'),
            models.CheckConstraint(condition=models.Q(status__in=['PENDING', 'PUBLISHED', 'HIDDEN', 'DELETED']), name='comment_status_valid'),
            models.CheckConstraint(condition=~models.Q(status='DELETED') | models.Q(body=''), name='comment_deleted_body_empty'),
        ]
        indexes = [
            models.Index(fields=['product', 'parent', 'status', 'id'], name='comment_public_page'),
            models.Index(fields=['author', '-id'], name='comment_author_page'),
            models.Index(fields=['status', '-id'], name='comment_moderation_page'),
        ]


class CommentModerationEvent(models.Model):
    """Minimal decision history; never duplicate body, contacts or request payloads."""

    comment = models.ForeignKey(ProductComment, on_delete=models.PROTECT, related_name='moderation_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='comment_moderation_actions')
    previous_status = models.CharField(max_length=12)
    status = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    reason = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['comment', 'revision'], name='comment_decision_revision_unique')]
        indexes = [models.Index(fields=['comment', '-id'], name='comment_history_page')]


class CommentAuthorBlock(models.Model):
    """Private one-way viewing preference and bilateral direct-interaction guard.

    An unblocked row is terminal; a later block creates a new row so retry never
    restores an old preference. No comment text, contact or peer notification.
    """
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='comment_author_blocks')
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='incoming_comment_blocks')
    source_comment = models.ForeignKey(ProductComment, on_delete=models.SET_NULL, null=True)
    source_comment_id_snapshot = models.PositiveBigIntegerField()
    client_reference = models.UUIDField()
    status = models.CharField(max_length=12, default='ACTIVE')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['owner','client_reference'], name='comment_block_owner_nonce'),
            models.UniqueConstraint(fields=['owner','target'], condition=models.Q(status='ACTIVE'), name='comment_block_active_pair'),
            models.CheckConstraint(condition=~models.Q(owner=models.F('target')), name='comment_block_not_self'),
            models.CheckConstraint(condition=(models.Q(status='ACTIVE',revision=1,withdrawn_at__isnull=True,expires_at__isnull=True) | models.Q(status='WITHDRAWN',revision=2,withdrawn_at__isnull=False,expires_at__isnull=False)), name='comment_block_lifecycle'),
        ]


class DirectConversation(models.Model):
    """A private pair, never a user directory or an administrator inbox."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    low = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='direct_low')
    high = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='direct_high')
    low_read = models.PositiveBigIntegerField(default=0)
    high_read = models.PositiveBigIntegerField(default=0)
    low_blocked = models.BooleanField(default=False)
    high_blocked = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['low','high'],name='direct_unique_pair'),
            models.CheckConstraint(condition=models.Q(low__lt=models.F('high'),revision__gte=1),name='direct_pair_ordered')]


class DirectMessage(models.Model):
    conversation = models.ForeignKey(DirectConversation,on_delete=models.PROTECT,related_name='messages')
    author = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    body = models.TextField(max_length=10000,blank=True)
    reply_to = models.ForeignKey('self',null=True,on_delete=models.PROTECT)
    revision = models.PositiveIntegerField(default=1)
    edited_at = models.DateTimeField(null=True)
    deleted_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(revision__gte=1),name='direct_message_revision'),
            models.CheckConstraint(condition=models.Q(deleted_at__isnull=True)|models.Q(body=''),name='direct_deleted_redacted')]
        indexes = [models.Index(fields=['conversation','-id'],name='direct_message_page')]


class DirectCommand(models.Model):
    """Minimal retry/audit identity; never copy message text or file bytes."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    kind = models.CharField(max_length=12)
    conversation = models.ForeignKey(DirectConversation,on_delete=models.PROTECT,related_name='commands')
    message = models.ForeignKey(DirectMessage,on_delete=models.PROTECT,null=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='direct_actor_nonce'),
            models.UniqueConstraint(fields=['conversation','revision'],name='direct_command_revision'),
            models.CheckConstraint(condition=models.Q(revision__gte=1,kind__in=['OPEN','SEND','EDIT','DELETE','READ','BLOCK','UNBLOCK','UPLOAD','DROP']),name='direct_command_valid')]


class DirectAttachment(models.Model):
    """Metadata only. A private filesystem object is not a database transaction."""
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    conversation = models.ForeignKey(DirectConversation,on_delete=models.PROTECT,related_name='attachments')
    message = models.ForeignKey(DirectMessage,on_delete=models.PROTECT,null=True,related_name='attachments')
    command = models.OneToOneField(DirectCommand,on_delete=models.PROTECT,related_name='attachment')
    storage_key = models.CharField(max_length=160,unique=True)
    digest = models.CharField(max_length=64)
    content_type = models.CharField(max_length=32)
    size = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    duration = models.DecimalField(max_digits=8,decimal_places=3,null=True)
    state = models.CharField(max_length=10,default='READY')
    expires_at = models.DateTimeField(db_index=True)
    purged_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(size__gt=0,width__gt=0,height__gt=0,state__in=['READY','ATTACHED','DELETED','EXPIRED']),name='direct_file_valid'),
            models.CheckConstraint(condition=~models.Q(state='ATTACHED')|models.Q(message__isnull=False),name='direct_file_attached'),
            models.CheckConstraint(condition=~models.Q(state='READY')|models.Q(message__isnull=True),name='direct_file_staged')]


class DirectMediaSweep(models.Model):
    """Rotate through owned object names without starving files after a full batch."""
    namespace = models.CharField(max_length=32,primary_key=True)
    last_name = models.CharField(max_length=80,blank=True)
    end_name = models.CharField(max_length=80,blank=True)
