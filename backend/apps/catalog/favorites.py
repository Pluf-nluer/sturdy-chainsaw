# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-scoped bookmarks with keyset pagination and idempotent commands."""
import graphene
from django.conf import settings
from django.db import transaction
from django.contrib.auth import get_user_model
from apps.accounts.services import require_user
from apps.accounts.schema import Result, execute
from apps.core.errors import DomainError, ErrorCode
from .models import Favorite
from .schema import CatalogQuery, Product, page_size


class FavoriteType(graphene.ObjectType):
    """Stable bookmark identity; product is resolved against public Saleor access."""

    id = graphene.Int(required=True)
    product_id = graphene.ID(required=True)
    created_at = graphene.DateTime(required=True)
    product = graphene.Field(Product)

    @staticmethod
    def resolve_product(root, info):
        """Return null for deleted/unpublished products; propagate upstream failures."""
        return CatalogQuery.resolve_product(None, info, root.product_id)


def set_favorite(request, product_id, saved):
    """Save/remove the caller's bookmark. Required saved=false also works offline.

    Args:
        request: Authenticated Django request; ownership cannot be supplied.
        product_id: Required opaque Saleor identifier, bounded by module policy.
        saved: Required desired state; repeated operations have the same result.
    Raises:
        DomainError: AUTH_REQUIRED, VALIDATION_INVALID, NOT_FOUND, or upstream error.
    """
    user = require_user(request)
    if not product_id or len(product_id) > settings.POLICY['favorites']['product_id_max_length']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'productId')
    if not saved:
        Favorite.objects.filter(user=user, product_id=product_id).delete()
        return
    public_product=CatalogQuery.resolve_product(None, None, product_id)
    if public_product is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'productId')
    with transaction.atomic():
        # Serialize this owner's additions to enforce the per-user cap under concurrency.
        get_user_model().objects.select_for_update().get(pk=user.pk)
        owned = Favorite.objects.filter(user=user)
        if owned.filter(product_id=product_id).exists():
            return
        if owned.count() >= settings.POLICY['favorites']['max_items']:
            raise DomainError(ErrorCode.FAVORITES_LIMIT, 'productId',
                              params={'maxItems': settings.POLICY['favorites']['max_items']})
        Favorite.objects.create(user=user, product_id=product_id)
        if settings.POLICY['notifications']['enabled']:
            from apps.notifications.services import observe_product
            observe_product(product_id,public_product,baseline=True)


class SetFavorite(graphene.Mutation):
    """Set desired bookmark state; expected errors use the common Result payload."""

    class Arguments:
        product_id = graphene.ID(required=True)
        saved = graphene.Boolean(required=True)

    Output = Result

    @staticmethod
    def mutate(root, info, product_id, saved):
        """Require an active session and apply an owner-scoped command."""
        return execute(set_favorite, request=info.context, product_id=product_id, saved=saved)


class FavoriteQuery(graphene.ObjectType):
    """Private bookmarks ordered newest first with an optional exclusive id cursor."""

    is_favorite = graphene.Boolean(product_id=graphene.ID(required=True), required=True)

    @staticmethod
    def resolve_is_favorite(root, info, product_id):
        return Favorite.objects.filter(user=require_user(info.context), product_id=product_id).exists()

    favorites = graphene.List(graphene.NonNull(FavoriteType), first=graphene.Int(),
                              before_id=graphene.Int(), required=True)

    @staticmethod
    def resolve_favorites(root, info, first=None, before_id=None):
        """Read only the caller's rows; optional positive beforeId continues a page."""
        user = require_user(info.context)
        limit = page_size(first)
        rows = Favorite.objects.filter(user=user)
        if before_id is not None:
            if before_id <= 0:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'beforeId')
            rows = rows.filter(id__lt=before_id)
        return rows.order_by('-id')[:limit]


class FavoriteMutation(graphene.ObjectType):
    """Bookmark command registry."""

    set_favorite = SetFavorite.Field()
