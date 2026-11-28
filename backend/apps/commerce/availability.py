# SPDX-License-Identifier: AGPL-3.0-only
"""Shared local marketplace gates; Saleor remains authoritative for native visibility, prices and stock."""
from django.db.models import Q
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode


def allowed(product):
    """Apply the same known local product/store conditions to carts and new order intents."""
    return (product.sync_status == 'READY' and product.desired_published and product.store.is_active
            and not product.store.is_suspended and product.store.owner.is_active)


def products(ids):
    """One batched ownership-registry read, never seller metadata or a privileged native request."""
    return ManagedProduct.objects.select_related('store__owner').filter(saleor_id__in=ids)


def assessment(cart):
    """Return per-product local permission; null means no marketplace ownership record, not unavailable stock."""
    ids = {line['variant']['product']['id'] for line in cart['lines']}
    result = dict.fromkeys(ids)
    result.update({product.saleor_id: bool(allowed(product)) for product in products(ids)})
    return result


def ensure_variant_allowed(variant_id, cart=None):
    """Guard additions/increases from known variant bindings and any current native cart line.

    A new unmapped variant cannot be attributed locally before Saleor responds.
    Its resulting line is assessed by native product ID; final order preparation
    checks every product again. This is not a remote publication/stock lock.
    """
    ids = {line['variant']['product']['id'] for line in (cart or {}).get('lines', []) if line['variant']['id'] == variant_id}
    rows = ManagedProduct.objects.select_related('store__owner').filter(Q(variant_id=variant_id) | Q(saleor_id__in=ids))
    if any(not allowed(product) for product in rows):
        raise DomainError(ErrorCode.CART_PRODUCT_UNAVAILABLE, 'variantId')
