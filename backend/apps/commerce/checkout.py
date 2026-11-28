# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare one owner-bound checkout; never charge, complete an order or track activity."""
import hashlib
import hmac
import re
import unicodedata
import json
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from apps.accounts.models import User, Address
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode, WarningCode
from .models import CartLink
from .checkout_countries import COUNTRY_CODES
from .services import CART_FIELDS, check_channel, validate_remote, public_cart, warning
from apps.catalog.schema import saleor_query

ADDRESS_FIELDS = 'firstName lastName companyName streetAddress1 streetAddress2 city cityArea postalCode country{code} countryArea phone'
ADDRESS_MAP = dict(first_name='firstName', last_name='lastName', company_name='companyName',
    street_address1='streetAddress1', street_address2='streetAddress2', city='city', city_area='cityArea',
    postal_code='postalCode', country_area='countryArea', phone='phone')
EXTRA_FIELDS = ' email isShippingRequired shippingAddress{' + ADDRESS_FIELDS + '} billingAddress{' + ADDRESS_FIELDS + '} delivery{id shippingMethod{name active price{amount currency}}} problems{__typename}'
FIELDS = CART_FIELDS + EXTRA_FIELDS
READ = 'query($id:ID!){checkout(id:$id){' + FIELDS + '}}'
EMAIL = 'mutation($id:ID!,$email:String!){checkoutEmailUpdate(id:$id,email:$email){errors{code field} checkout{' + FIELDS + '}}}'
SHIPPING = 'mutation($id:ID!,$address:AddressInput!){checkoutShippingAddressUpdate(id:$id,shippingAddress:$address,saveAddress:false){errors{code field} checkout{' + FIELDS + '}}}'
BILLING = 'mutation($id:ID!,$address:AddressInput!){checkoutBillingAddressUpdate(id:$id,billingAddress:$address,saveAddress:false){errors{code field} checkout{' + FIELDS + '}}}'
OPTIONS = 'mutation($id:ID!){deliveryOptionsCalculate(id:$id){errors{code field} deliveries{id shippingMethod{name active price{amount currency} minimumDeliveryDays maximumDeliveryDays}}}}'
SELECT = 'mutation($id:ID!,$delivery:ID!){checkoutDeliveryMethodUpdate(id:$id,deliveryMethodId:$delivery){errors{code field} checkout{' + FIELDS + '}}}'
PROBLEMS = {
    'CheckoutProblemDeliveryMethodStale': 'DELIVERY_STALE',
    'CheckoutProblemDeliveryMethodInvalid': 'DELIVERY_INVALID',
    'CheckoutLineProblemInsufficientStock': 'INSUFFICIENT_STOCK',
    'CheckoutLineProblemVariantNotAvailable': 'VARIANT_UNAVAILABLE',
}


def actor(request, lock=False):
    """Re-read active identity; all checkout access is session-owned and feature-gated."""
    user = require_user(request)
    rows = User.objects.select_for_update() if lock else User.objects
    user = rows.get(pk=user.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if lock:
        from .guards import ensure_cart_mutable
        ensure_cart_mutable(user)
    if not settings.POLICY['checkout']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def bound(user, auction_offer_id=None, for_write=False):
    if auction_offer_id is not None:
        from apps.auctions.checkout import link_for
        return link_for(user, auction_offer_id, for_write=for_write)
    link = CartLink.objects.filter(user=user).first()
    if link:
        check_channel(link)
    return link


def invalid_provider():
    raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)


def read(link):
    """Read only the server-bound capability, with identity/channel/shape checks."""
    data = saleor_query(READ, {'id': link.checkout_id})
    if not isinstance(data, dict) or 'checkout' not in data:
        invalid_provider()
    row = data['checkout']
    if row is not None:
        validate(row, link)
    return row


def validate(row, link):
    """Reject malformed provider data before projecting private contact or preparation state."""
    validate_remote(row)
    try:
        if row['id'] != link.checkout_id or type(row['isShippingRequired']) is not bool:
            raise ValueError('Checkout identity or shipping state differs')
        updated = parse_datetime(row['updatedAt'])
        if updated is None or timezone.is_naive(updated):
            raise ValueError('Invalid checkout timestamp')
        for amount in [row[key][part] for key in ('subtotalPrice', 'shippingPrice', 'totalPrice') for part in ('net', 'gross')]:
            value = Decimal(str(amount['amount']))
            if not value.is_finite() or value < 0 or not re.fullmatch(r'[A-Z]{3}', amount['currency']):
                raise ValueError('Invalid checkout amount')
        if row['email'] is not None and not isinstance(row['email'], str):
            raise ValueError('Invalid email')
        for key in ('shippingAddress', 'billingAddress'):
            item = row[key]
            if item is not None:
                if not isinstance(item['country']['code'], str):
                    raise ValueError('Invalid country')
                for field in ('firstName','lastName','companyName','streetAddress1','streetAddress2','city','cityArea','postalCode','countryArea'):
                    if not isinstance(item[field], str):
                        raise ValueError('Invalid address')
                if item['phone'] is not None and not isinstance(item['phone'], str):
                    raise ValueError('Invalid phone')
        delivery = row['delivery']
        if delivery is not None:
            if not isinstance(delivery['id'], str) or not delivery['id']:
                raise ValueError('Invalid delivery identity')
            method = delivery['shippingMethod']
            if method is not None and (not isinstance(method['name'], str) or type(method['active']) is not bool):
                raise ValueError('Invalid delivery')
            if method is not None:
                value = Decimal(str(method['price']['amount']))
                if not value.is_finite() or value < 0 or method['price']['currency'] != row['totalPrice']['gross']['currency']:
                    raise ValueError('Invalid delivery price')
        if not isinstance(row['problems'], list) or any(not isinstance(p, dict) or p.get('__typename') not in PROBLEMS for p in row['problems']):
            raise ValueError('Invalid checkout problems')
    except (KeyError, TypeError, ValueError, InvalidOperation):
        invalid_provider()


def handle(user, link, native_id, price=None):
    """Do not expose CheckoutDelivery IDs, which can encode private checkout context."""
    quote = None
    if price:
        value = Decimal(str(price['amount'])).as_tuple()
        digits = ''.join(str(digit) for digit in value.digits).rstrip('0')
        exponent = value.exponent + len(value.digits) - len(digits) if digits else 0
        quote = (price['currency'], value.sign if digits else 0, digits or '0', exponent)
    value = json.dumps(['cxtra.checkout.delivery.v1', user.pk, link.checkout_id, native_id, quote], separators=(',', ':'))
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def address_projection(value):
    if value is None:
        return None
    return {**{field: value[source] for field, source in ADDRESS_MAP.items()}, 'country': value['country']['code']}


def project(user, link, row):
    """Expose only owner contact and native totals, never capability/address/delivery IDs."""
    cart = public_cart(row)
    delivery = row['delivery']
    method = delivery['shippingMethod'] if delivery else None
    issues = [PROBLEMS[p['__typename']] for p in row['problems']]
    if any(line['local_purchase_allowed'] is False for line in cart['lines']):
        issues.append('LOCAL_ITEMS_UNAVAILABLE')
    missing = []
    for condition, name in ((not row['lines'], 'CART_LINES'), (not row['email'], 'EMAIL'),
                            (not row['billingAddress'], 'BILLING_ADDRESS'),
                            (row['isShippingRequired'] and not row['shippingAddress'], 'SHIPPING_ADDRESS'),
                            (row['isShippingRequired'] and delivery is None, 'DELIVERY_OPTION')):
        if condition:
            missing.append(name)
    if delivery and (method is None or not method['active']):
        issues.append('DELIVERY_UNSUPPORTED' if method is None else 'DELIVERY_INVALID')
    return dict(cart=cart, email=row['email'], shipping_required=row['isShippingRequired'],
        shipping_address=address_projection(row['shippingAddress']), billing_address=address_projection(row['billingAddress']),
        selected_option_id=handle(user, link, delivery['id'], method['price'] if method else None) if delivery else None,
        selected_option_name=method['name'] if method else None,
        details_complete=not missing and not issues, missing_fields=missing, preparation_issues=sorted(set(issues)))


def get(request, auction_offer_id=None):
    """Read without creating checkout, calculating delivery or writing activity."""
    user = actor(request)
    link = bound(user, auction_offer_id)
    if not link or not link.checkout_id:
        return None, []
    row = read(link)
    if row is None:
        return None, [warning(WarningCode.CART_EXPIRED)]
    return project(user, link, row), []


def current(user, expected_updated_at=None, auction_offer_id=None, for_write=False):
    """Require a nonempty live cart and optionally reject stale client timestamps."""
    if expected_updated_at is not None and timezone.is_naive(expected_updated_at):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedUpdatedAt')
    link = bound(user, auction_offer_id, for_write)
    if not link or not link.checkout_id:
        raise DomainError(ErrorCode.CHECKOUT_REQUIRED)
    row = read(link)
    if row is None or not row['lines']:
        raise DomainError(ErrorCode.CHECKOUT_REQUIRED)
    if expected_updated_at is not None:
        actual = parse_datetime(row['updatedAt'])
        if actual is None or timezone.is_naive(actual):
            invalid_provider()
        if timezone.is_naive(expected_updated_at) or actual != expected_updated_at:
            raise DomainError(ErrorCode.CONFLICT, 'expectedUpdatedAt')
    return link, row


def payload(document, operation, variables, field, link=None):
    """Map fixed native business errors; never forward raw messages or untrusted field text."""
    if link is not None and getattr(link, "auction_reference", None):
        from apps.auctions.stock_provider import call
        data = call("UPDATE", link.auction_reference, document=document, variables=variables, offerReference=str(link.auction_offer_id)).get("native")
    else:
        data = saleor_query(document, variables)
    if not isinstance(data, dict):
        invalid_provider()
    result = data.get(operation)
    if not isinstance(result, dict) or not isinstance(result.get('errors'), list):
        invalid_provider()
    if result['errors']:
        issue = result['errors'][0]
        code = issue.get('code') if isinstance(issue, dict) else None
        mapped = {'CHANNEL_INACTIVE': ErrorCode.CART_CHANNEL_UNAVAILABLE,
                  'INSUFFICIENT_STOCK': ErrorCode.STOCK_INSUFFICIENT,
                  'INVALID_SHIPPING_METHOD': ErrorCode.CHECKOUT_DELIVERY_UNAVAILABLE,
                  'SHIPPING_METHOD_NOT_APPLICABLE': ErrorCode.CHECKOUT_DELIVERY_UNAVAILABLE,
                  'DELIVERY_METHOD_NOT_APPLICABLE': ErrorCode.CHECKOUT_DELIVERY_UNAVAILABLE}.get(code, ErrorCode.CHECKOUT_REJECTED)
        params = {}
        if field == 'addressId' and code in ('INVALID', 'REQUIRED', 'MISSING_ADDRESS_DATA'):
            mapped = ErrorCode.CHECKOUT_ADDRESS_INVALID
            if issue.get('field') in ('firstName','lastName','companyName','streetAddress1','streetAddress2','city','cityArea','postalCode','country','countryArea','phone'):
                params['addressField'] = issue['field']
        raise DomainError(mapped, field, params=params)
    return result


def update(document, operation, values, field, user, link):
    row = payload(document, operation, {'id': link.checkout_id, **values}, field, link).get('checkout')
    if not isinstance(row, dict):
        invalid_provider()
    validate(row, link)
    return project(user, link, row), []


def name(value, field, empty=False):
    maximum = settings.POLICY['checkout']['name_max_length']
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    value = unicodedata.normalize('NFC', value).strip()
    if (not value and not empty) or len(value) > maximum or any(unicodedata.category(c) in ('Cc','Cs') for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return value


@transaction.atomic
def set_email(request, email, expected_updated_at, auction_offer_id=None):
    """Set explicit checkout email only; do not change account identity or verification."""
    user = actor(request, lock=True)
    if not isinstance(email, str) or len(email) > settings.POLICY['checkout']['email_max_length'] or any(unicodedata.category(c) in ('Cc','Cs') for c in email):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'email')
    email = email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'email') from None
    link, row = current(user, expected_updated_at, auction_offer_id, for_write=True)
    if row['email'] == email:
        return project(user, link, row), []
    return update(EMAIL, 'checkoutEmailUpdate', {'email': email}, 'email', user, link)


@transaction.atomic
def set_address(request, kind, address_id, first_name, last_name, expected_updated_at, auction_offer_id=None):
    """Copy an owned address with explicit names, preserving native validation and source data."""
    user = actor(request, lock=True)
    if kind not in ('SHIPPING', 'BILLING'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'kind')
    if not re.fullmatch(r'[0-9]{1,19}', str(address_id)) or not 0 < int(address_id) <= 9223372036854775807:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'addressId')
    # Resolve all private local data before any provider request.
    address = Address.objects.filter(user=user, pk=int(address_id)).first()
    if address is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'addressId')
    country = address.country.strip().upper()
    if country not in COUNTRY_CODES:
        raise DomainError(ErrorCode.CHECKOUT_ADDRESS_INVALID, 'addressId', params={'addressField': 'country'})
    values = dict(firstName=name(first_name, 'firstName'), lastName=name(last_name, 'lastName', empty=True),
        companyName=address.company, streetAddress1=address.street_line1, streetAddress2=address.street_line2,
        city=address.city, cityArea=address.district, postalCode=address.postal_code,
        country=country, countryArea=address.region, phone=address.phone_number)
    link, row = current(user, expected_updated_at, auction_offer_id, for_write=True)
    if kind == 'SHIPPING' and not row['isShippingRequired']:
        raise DomainError(ErrorCode.CHECKOUT_REJECTED, 'kind')
    return update(SHIPPING if kind == 'SHIPPING' else BILLING,
        'checkoutShippingAddressUpdate' if kind == 'SHIPPING' else 'checkoutBillingAddressUpdate',
        {'address': values}, 'addressId', user, link)


def options_for(user, link, expected_currency):
    """Calculate bounded active shipping options and bind public handles to the live quote."""
    rows = payload(OPTIONS, 'deliveryOptionsCalculate', {'id': link.checkout_id}, 'deliveryOption', link).get('deliveries')
    if not isinstance(rows, list) or len(rows) > settings.POLICY['checkout']['max_delivery_options']:
        invalid_provider()
    options = []
    identities = set()
    try:
        for item in rows:
            native_id = item['id']
            if not isinstance(native_id, str) or not native_id or native_id in identities:
                raise ValueError('Invalid delivery identity')
            identities.add(native_id)
            method = item['shippingMethod']
            if method is None:
                continue
            if type(method['active']) is not bool or not isinstance(method['name'], str):
                raise ValueError('Invalid delivery method')
            if not method['active']:
                continue
            amount = Decimal(str(method['price']['amount']))
            currency = method['price']['currency']
            if not amount.is_finite() or amount < 0 or not isinstance(currency, str) or currency != expected_currency:
                raise ValueError('Invalid delivery price')
            for key in ('minimumDeliveryDays', 'maximumDeliveryDays'):
                if method[key] is not None and (type(method[key]) is not int or method[key] < 0):
                    raise ValueError('Invalid delivery estimate')
            options.append((native_id, dict(option_id=handle(user, link, native_id, method['price']), name=method['name'], quoted_price=method['price'],
                minimum_delivery_days=method['minimumDeliveryDays'], maximum_delivery_days=method['maximumDeliveryDays'])))
    except (KeyError, TypeError, ValueError, InvalidOperation):
        invalid_provider()
    return options


@transaction.atomic
def calculate(request, auction_offer_id=None):
    """Explicit calculation may trigger native shipping webhooks; it never selects a method."""
    user = actor(request, lock=True)
    link, row = current(user, auction_offer_id=auction_offer_id, for_write=True)
    if row['isShippingRequired'] and row['shippingAddress'] is None:
        raise DomainError(ErrorCode.CHECKOUT_ADDRESS_INVALID, 'shippingAddress')
    return [option for native_id, option in options_for(user, link, row['totalPrice']['gross']['currency'])] if row['isShippingRequired'] else []


@transaction.atomic
def select(request, option_id, expected_updated_at, auction_offer_id=None):
    """Reconcile the live quote and timestamp before selecting, without automatic write retry."""
    user = actor(request, lock=True)
    if not isinstance(option_id, str) or not re.fullmatch(r'[a-f0-9]{64}', option_id):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'optionId')
    link, row = current(user, expected_updated_at, auction_offer_id, for_write=True)
    if not row['isShippingRequired'] or row['shippingAddress'] is None:
        raise DomainError(ErrorCode.CHECKOUT_DELIVERY_UNAVAILABLE, 'optionId')
    options = options_for(user, link, row['totalPrice']['gross']['currency'])
    identity = next((native for native, item in options if hmac.compare_digest(item['option_id'], option_id)), None)
    if identity is None:
        raise DomainError(ErrorCode.CHECKOUT_DELIVERY_UNAVAILABLE, 'optionId')
    # Recalculation can affect the checkout; recheck its live timestamp before selection.
    current(user, expected_updated_at, auction_offer_id, for_write=True)
    return update(SELECT, 'checkoutDeliveryMethodUpdate', {'delivery': identity}, 'optionId', user, link)
