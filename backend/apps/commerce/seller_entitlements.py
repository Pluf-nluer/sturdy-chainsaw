# SPDX-License-Identifier: AGPL-3.0-only
"""Private checkout-time ownership snapshots; never infer historical sellers from current SKU/catalog data."""
from collections import Counter
from django.utils.dateparse import parse_datetime
from apps.catalog.models import ManagedProduct
from .models import OrderSellerEntitlement


def capture(checkout):
    """Copy only server-managed exact variant bindings before the native create request."""
    products={p.saleor_id:p for p in ManagedProduct.objects.select_related('store').filter(
        saleor_id__in=[line['variant']['product']['id'] for line in checkout['lines']])}
    result=[]
    for line in checkout['lines']:
        variant=line['variant'];product=products.get(variant['product']['id'])
        if product is None or product.variant_id!=variant['id']:continue
        result.append(dict(store_id=product.store_id,seller_id=product.store.owner_id,product_id=product.saleor_id,
            variant_id=variant['id'],quantity=line['quantity']))
    return result


def prove(placement,native):
    """Fail closed for missing/deleted/changed variants; optional reputation data cannot invalidate an existing order."""
    if not placement.seller_snapshot:return
    actual=Counter()
    try:
        from .orders import native_order
        _,projection=native_order(native,placement)
        for line in native['lines']:
            variant=line['variant']
            actual[(variant['product']['id'],variant['id'])]+=line['quantity']
        expected=Counter()
        for line in placement.seller_snapshot:expected[(line['product_id'],line['variant_id'])]+=line['quantity']
        if any(actual[key]!=quantity for key,quantity in expected.items()):
            OrderSellerEntitlement.objects.filter(placement=placement).update(line_snapshot=None,line_snapshot_updated_at=None)
            return
        stores={}
        for line in placement.seller_snapshot:
            key=(line['store_id'],line['seller_id']);stores[key]=stores.get(key,0)+line['quantity']
        for (store,seller),quantity in stores.items():
            entitlement,_=OrderSellerEntitlement.objects.get_or_create(placement=placement,store_id=store,defaults={'seller_id':seller,'quantity':quantity})
            if entitlement.seller_id!=seller or entitlement.quantity!=quantity:continue
            expected_keys={(line['product_id'],line['variant_id']) for line in placement.seller_snapshot if line['store_id']==store and line['seller_id']==seller}
            lines=[item for native_line,item in zip(native['lines'],projection['lines'],strict=True)
                if (native_line['variant']['product']['id'],native_line['variant']['id']) in expected_keys]
            date=parse_datetime(projection['updated_at'])
            if entitlement.line_snapshot_updated_at is None or date>=entitlement.line_snapshot_updated_at:
                entitlement.line_snapshot=lines;entitlement.line_snapshot_updated_at=date
                entitlement.save(update_fields=['line_snapshot','line_snapshot_updated_at'])
    except (KeyError,TypeError):
        OrderSellerEntitlement.objects.filter(placement=placement).update(line_snapshot=None,line_snapshot_updated_at=None)
        return
