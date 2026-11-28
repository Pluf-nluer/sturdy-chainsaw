# SPDX-License-Identifier: AGPL-3.0-only
"""Private product bookmarks; commerce data remains owned by Saleor."""
import uuid
from django.conf import settings
from django.db import models


class Favorite(models.Model):
    """One owner's reference to a Saleor product, without cached prices or PII."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name='favorites')
    product_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'product_id'], name='unique_user_favorite')]
        ordering = ['-id']


class ManagedProduct(models.Model):
    """Authoritative local ownership and desired product state, not price authority.

    A stable UUID external reference lets an interrupted create resume without
    blindly creating another upstream product. No client can choose saleor_id.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    store = models.ForeignKey('stores.Store', on_delete=models.PROTECT, related_name='managed_products')
    saleor_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    variant_id = models.CharField(max_length=255, blank=True)
    name = models.CharField(max_length=250)
    slug = models.SlugField(max_length=255, unique=True)
    description = models.TextField(blank=True)
    product_type_id = models.CharField(max_length=255)
    category_id = models.CharField(max_length=255, blank=True)
    sku = models.CharField(max_length=255, unique=True)
    price = models.DecimalField(max_digits=16, decimal_places=3)
    expected_currency = models.CharField(max_length=3,blank=True,default='')
    kind = models.CharField(max_length=20, default='SINGLE')
    condition = models.CharField(max_length=20, default='NEAR_MINT')
    language = models.CharField(max_length=20, default='ENGLISH')
    tags = models.JSONField(default=list, blank=True)
    low_stock_threshold = models.PositiveIntegerField(null=True, blank=True)
    desired_published = models.BooleanField(default=False)
    sync_status = models.CharField(max_length=20, default='PENDING')
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_managed_products')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='updated_managed_products')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('manage_all_products', 'Manage all platform products')]
        constraints = [models.CheckConstraint(condition=models.Q(expected_currency__in=['','VND','USD','EUR']),name='managed_product_expected_currency')]


class SellerReview(models.Model):
    """One receipt-confirmed buyer statement per proven order/store; withdrawal keeps only a tombstone."""
    entitlement = models.OneToOneField('commerce.OrderSellerEntitlement', on_delete=models.PROTECT, related_name='seller_review')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    store = models.ForeignKey('stores.Store', on_delete=models.PROTECT, related_name='seller_reviews')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    stars = models.PositiveSmallIntegerField()
    body = models.TextField(blank=True)
    status = models.CharField(max_length=16, default='PENDING')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('moderate_seller_reviews', 'Read and moderate seller reviews and seller replies')]
        constraints = [models.UniqueConstraint(fields=['author','client_reference'],name='seller_review_author_reference'),
                       models.CheckConstraint(condition=models.Q(stars__gte=1,stars__lte=5),name='seller_review_stars'),
                       models.CheckConstraint(condition=models.Q(status__in=['PENDING','PUBLISHED','HIDDEN','WITHDRAWN']),name='seller_review_status')]


class SellerReviewReply(models.Model):
    """Single immutable seller response, moderated independently of its parent rating."""
    review = models.OneToOneField(SellerReview, on_delete=models.PROTECT, related_name='seller_reply')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    body = models.TextField()
    status = models.CharField(max_length=16, default='PENDING')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='seller_reply_actor_reference'),
                       models.CheckConstraint(condition=models.Q(status__in=['PENDING','PUBLISHED','HIDDEN','WITHDRAWN']),name='seller_reply_status')]


class SellerReviewEvent(models.Model):
    """Transactional local audit, without copying review text or order/contact data."""
    review = models.ForeignKey(SellerReview, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    kind = models.CharField(max_length=32)
    reason = models.CharField(max_length=32, blank=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='seller_review_event_reference'),
                       models.UniqueConstraint(fields=['review','revision'],name='seller_review_event_revision')]


class ProductAsset(models.Model):
    """An application-owned file retained while any product references it."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    storage_key = models.CharField(max_length=160, unique=True)
    content_type = models.CharField(max_length=40)
    size = models.PositiveBigIntegerField()
    digest = models.CharField(max_length=64)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    duration = models.DecimalField(max_digits=12, decimal_places=3, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    purged_at = models.DateTimeField(null=True)
    cleanup_attempted_at = models.DateTimeField(null=True)


class ProductAssetReference(models.Model):
    asset = models.ForeignKey(ProductAsset, on_delete=models.PROTECT, related_name='references')
    product = models.ForeignKey(ManagedProduct, on_delete=models.PROTECT, related_name='asset_references')
    alt = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['asset', 'product'], name='one_product_asset_reference')]


class ProductAssetCommand(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    asset = models.ForeignKey(ProductAsset, on_delete=models.PROTECT)
    product = models.ForeignKey(ManagedProduct, on_delete=models.PROTECT)
    action = models.CharField(max_length=12)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor', 'client_reference'], name='product_asset_actor_nonce')]
