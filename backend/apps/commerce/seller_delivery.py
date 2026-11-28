# SPDX-License-Identifier: AGPL-3.0-only
"""Published seller arrangements and immutable checkout acceptance; carrier fees paid outside Saleor."""
import hashlib,json,re
from django.conf import settings
from django.db import transaction
from apps.accounts.services import require_user
from apps.accounts.models import User
from apps.stores.models import Store
from apps.core.errors import DomainError,ErrorCode
from .models import StoreDeliveryOption,CheckoutSellerDelivery
from . import checkout,orders
from .seller_entitlements import capture

CARRIERS={
    'GHN':{'code':'GHN','name':'Giao Hàng Nhanh (GHN)','tracking_url':'https://ghn.vn/blogs/trang-thai-don-hang'},
    'VIETTEL_POST':{'code':'VIETTEL_POST','name':'Viettel Post','tracking_url':'https://viettelpost.com.vn/tra-cuu-hanh-trinh-don/'},
}


FUZCAKE_CARRIERS = {
    'FUZCAKE_DELIVERY': {'code': 'FUZCAKE_DELIVERY', 'name': 'fuzcake Delivery', 'tracking_url': None},
    'SWEETLEMON_DELIVERY': {'code': 'SWEETLEMON_DELIVERY', 'name': 'SweetLemon Delivery', 'tracking_url': None},
    'ULTRAFAZT_DELIVERY': {'code': 'ULTRAFAZT_DELIVERY', 'name': 'UltraFazt Delivery', 'tracking_url': None},
}
HISTORICAL_CARRIERS = {**CARRIERS, **FUZCAKE_CARRIERS}


def available_carriers():
    """Select the profile's published services without rewriting accepted orders."""
    return FUZCAKE_CARRIERS if settings.FUZCAKE_ENABLED else CARRIERS


def carrier_info(code):
    """Keep retired identities readable and never invent a tracking destination."""
    return dict(HISTORICAL_CARRIERS.get(code, {'code': code, 'name': 'Unavailable delivery service', 'tracking_url': None}))


def enabled():return settings.POLICY['seller_delivery']['enabled']


def project(row):
    return dict(id=row.pk,code=row.code,name=row.name,carrier_code=row.carrier_code,carrier=carrier_info(row.carrier_code),
        fee_payer=row.fee_payer,instructions=row.instructions,active=row.active,revision=row.revision,
        fee_notice='Carrier charges are paid directly by the recipient outside checkout.' if row.fee_payer=='RECIPIENT' else 'The seller pays the carrier directly. No separate carrier fee is due from the buyer.')


def shop(request,lock=False):
    if not enabled():raise DomainError(ErrorCode.FEATURE_DISABLED)
    user=require_user(request)
    if user.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    store=(Store.objects.select_for_update(no_key=True) if lock else Store.objects).filter(owner=user).first()
    if not store:raise DomainError(ErrorCode.NOT_FOUND)
    return store


def mine(request):
    if not enabled():require_user(request);return dict(enabled=False,items=[])
    store=shop(request)
    return dict(enabled=True,items=[project(o) for o in store.delivery_options.order_by('id')])


@transaction.atomic
def save(request,code,input,expected_revision):
    store=shop(request,True)
    if not store.is_active or store.is_suspended:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',code):raise DomainError(ErrorCode.VALIDATION_INVALID,'code')
    row=StoreDeliveryOption.objects.filter(store=store,code=code).first()
    if (row.revision if row else 0)!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    if not row and store.delivery_options.count()>=20:raise DomainError(ErrorCode.RATE_LIMITED)
    values=dict(input)
    retiring = row and not values['active'] and all(values[key] == getattr(row, key) for key in ('name', 'carrier_code', 'fee_payer', 'instructions'))
    if (values['carrier_code'] not in available_carriers() and not retiring) or values['fee_payer'] not in ('RECIPIENT','SELLER') or not 1<=len(values['name'].strip())<=150 or not 1<=len(values['instructions'].strip())<=2000:
        raise DomainError(ErrorCode.VALIDATION_INVALID)
    if row:
        if all(getattr(row,k)==v for k,v in values.items()):return
        for k,v in values.items():setattr(row,k,v)
        row.revision+=1;row.save()
    else:StoreDeliveryOption.objects.create(store=store,code=code,**values)


def cart_digest(row):
    lines=sorted([(line['variant']['id'],line['quantity']) for line in row['lines']])
    # Address changes require reconfirmation even if the seller's published terms are unchanged.
    return hashlib.sha256(json.dumps([lines,row.get('shippingAddress')],sort_keys=True,default=str).encode()).hexdigest()


def grouped(user,link,row):
    if not enabled():return dict(enabled=False,groups=[],complete=True)
    ids={item['store_id'] for item in capture(row)}
    digest=cart_digest(row);groups=[]
    for store in Store.objects.filter(pk__in=ids).order_by('pk'):
        options=list(StoreDeliveryOption.objects.filter(store=store,active=True,carrier_code__in=available_carriers()).order_by('pk')) if store.is_active and not store.is_suspended else []
        selected=CheckoutSellerDelivery.objects.filter(user=user,store=store,checkout_id=link.checkout_id,cart_digest=digest).first()
        match=next((o for o in options if selected and o.pk==selected.option_id and o.revision==selected.option_revision),None)
        groups.append(dict(store_id=store.pk,store_name=store.name,options=[project(o) for o in options],selected_id=match.pk if match else None))
    return dict(enabled=True,groups=groups,complete=all(g['selected_id'] is not None for g in groups))


def choices(request, auction_offer_id=None):
    user=checkout.actor(request)
    if not enabled():return dict(enabled=False,groups=[],complete=True)
    link=checkout.bound(user, auction_offer_id)
    if not link or not link.checkout_id:return dict(enabled=True,groups=[],complete=True)
    row=checkout.read(link)
    return grouped(user,link,row) if row else dict(enabled=True,groups=[],complete=True)


@transaction.atomic
def select(request,option_id,expected_revision,auction_offer_id=None):
    user=checkout.actor(request,lock=True);link,row=checkout.current(user, auction_offer_id=auction_offer_id, for_write=True)
    groups=grouped(user,link,row)
    option=StoreDeliveryOption.objects.select_for_update(of=('self',)).select_related('store').filter(pk=option_id,active=True).first()
    if not enabled():raise DomainError(ErrorCode.FEATURE_DISABLED)
    if not option or option.carrier_code not in available_carriers() or not any(g['store_id']==option.store_id for g in groups['groups']):raise DomainError(ErrorCode.NOT_FOUND)
    if option.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
    CheckoutSellerDelivery.objects.update_or_create(user=user,store=option.store,checkout_id=link.checkout_id,defaults=dict(option=option,option_revision=option.revision,cart_digest=cart_digest(row),snapshot=project(option)))


def accepted(user,link,row):
    if not enabled():return []
    list(StoreDeliveryOption.objects.select_for_update().filter(store_id__in={v['store_id'] for v in capture(row)}))
    groups=grouped(user,link,row)
    if not groups['complete']:raise DomainError(ErrorCode.ORDER_CHECKOUT_INCOMPLETE,'sellerDelivery')
    return [dict(store_id=g['store_id'],store_name=g['store_name'],**CheckoutSellerDelivery.objects.get(user=user,store_id=g['store_id'],checkout_id=link.checkout_id).snapshot) for g in groups['groups']]


def order_choices(request,order_id):
    row=orders.owned(request,id=order_id)
    from .models import OrderSellerEntitlement
    overrides = {str(e.store_id):e.delivery_override for e in OrderSellerEntitlement.objects.filter(placement=row,delivery_revision__gt=0)}
    return [overrides.get(str(o.get('store_id')),o) for o in row.terms_snapshot.get('seller_delivery',[])]


def accepted_arrangement(entitlement):
    """Read this store's buyer-approved arrangement, never current store options."""
    if entitlement.delivery_revision and entitlement.delivery_override:
        return entitlement.delivery_override
    return next((o for o in entitlement.placement.terms_snapshot.get('seller_delivery',[])
        if str(o.get('store_id'))==str(entitlement.store_id)), {})


def normalize_carrier(value):
    if not isinstance(value,str):return None
    value=value.strip()
    return next((code for code,data in HISTORICAL_CARRIERS.items()
        if value.upper()==code or value.casefold()==data['name'].casefold()),value)


def external_fee(entitlement):
    return accepted_arrangement(entitlement).get('fee_payer')=='RECIPIENT'


def tracking_url(carrier):
    if not isinstance(carrier, str):return None
    value=(carrier or '').strip().upper().replace(' ','_')
    for code,data in HISTORICAL_CARRIERS.items():
        if value==code or carrier.casefold()==data['name'].casefold():return data['tracking_url']
    return None
