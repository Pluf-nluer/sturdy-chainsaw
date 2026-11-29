# SPDX-License-Identifier: AGPL-3.0-only
"""Durable domain outbox and owner-private inbox, independent of activity telemetry."""
from django.conf import settings
from django.db import models

CATEGORIES = (
    ('GRADING', 'Grading', 'Grading milestones, inspections and recorded owner actions'),
    ('MESSAGES', 'Messages', 'New private messages'),
    ('ORDERS', 'Orders', 'Order, preparation, delivery and payment status'),
    ('SELLER_NEWS', 'Shop news', 'Updates from shops you follow'),
    ('AUCTIONS', 'Auctions', 'Followed auctions, bids, results, deadlines and second chances'),
    ('PRODUCTS', 'Products', 'Changes to favorite or followed products'),
    ('ACCOUNT', 'Account & operations', 'Seller applications and shop moderation'),
)


class NotificationEvent(models.Model):
    key = models.CharField(max_length=220, unique=True)
    category = models.CharField(max_length=20, choices=[(c[0],c[1]) for c in CATEGORIES])
    kind = models.CharField(max_length=60)
    title = models.CharField(max_length=250)
    body = models.CharField(max_length=1000)
    target = models.CharField(max_length=500)
    audience = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    recipient_after = models.PositiveBigIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True, db_index=True)


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event = models.ForeignKey(NotificationEvent, on_delete=models.CASCADE)
    target = models.CharField(max_length=500)
    read_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','event'], name='notification_user_event')]
        indexes = [models.Index(fields=['user','-id'],name='notification_owner_page'),
                   models.Index(fields=['user','read_at'],name='notification_owner_unread')]


class NotificationPreference(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    category = models.CharField(max_length=20)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','category'],name='notification_category_preference')]


class Subscription(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=[(s,s) for s in ('STORE','PRODUCT','AUCTION','PREVIEW')])
    object_id = models.CharField(max_length=255)
    label = models.CharField(max_length=250)
    target = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','kind','object_id'],name='notification_subscription_unique')]
        indexes = [models.Index(fields=['kind','object_id'],name='notification_subscription_src')]


class StoreNews(models.Model):
    store = models.ForeignKey('stores.Store', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    title = models.CharField(max_length=200)
    body = models.TextField()
    published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['author','client_reference'],name='store_news_author_nonce')]


class ProductObservation(models.Model):
    product_id = models.CharField(max_length=255, primary_key=True)
    digest = models.CharField(max_length=64)
    available = models.BooleanField(default=True)
    observed_at = models.DateTimeField(auto_now=True, db_index=True)


class MaintenanceLease(models.Model):
    name = models.CharField(max_length=50, primary_key=True)
    token = models.CharField(max_length=36, blank=True)
    until = models.DateTimeField()
    cursor = models.CharField(max_length=255, blank=True)
