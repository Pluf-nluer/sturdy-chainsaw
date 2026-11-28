# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-bound cart operations using Saleor's anonymous Checkout API.

All quantities are absolute to avoid accidentally incrementing twice after a
client retry. Saleor calculates price, taxes, shipping and stock validation.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.dateparse import parse_datetime
from django.utils.crypto import constant_time_compare, salted_hmac
from apps.accounts.services import require_user
from apps.catalog.schema import saleor_query
from apps.core.errors import DomainError, ErrorCode, WarningCode, MESSAGES
from .models import CartLink
from . import availability

UNSET = object()


def owner_scope(user):
    """Opaque account boundary for a displayed cart, never a checkout selector.

    Password changes also invalidate the boundary. Ordinary reauthentication of
    the same identity keeps it usable; no session token or contact is exposed.
    """
    return salted_hmac('fuzzy-pancake.shopping-cart.scope.v1',
                       f'{user.pk}:{user.get_session_auth_hash()}', algorithm='sha256').hexdigest()


def cart_context(request):
    """Return safe owner presentation and server limits, without creating a cart."""
    current = require_user(request)
    user = get_user_model().objects.get(pk=current.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    from .models import OrderPlacement
    return {'owner_scope': owner_scope(user), 'display_name': user.display_name,
            'max_quantity_per_line': settings.POLICY['cart']['max_quantity_per_line'],
            'max_lines': settings.POLICY['cart']['max_lines'],
            'writes_blocked': OrderPlacement.objects.filter(user=user, state__in=['SUBMITTING', 'UNKNOWN']).exists()}

CART_FIELDS = '''id channel { slug } updatedAt
    lines { id quantity variant { id name sku quantityAvailable product { id name slug thumbnail { url alt } } }
            unitPrice { net { amount currency } gross { amount currency } }
            totalPrice { net { amount currency } gross { amount currency } } }
    subtotalPrice { net { amount currency } gross { amount currency } }
    shippingPrice { net { amount currency } gross { amount currency } }
    totalPrice { net { amount currency } gross { amount currency } }'''
READ_CART = 'query($id:ID!){checkout(id:$id){' + CART_FIELDS + '}}'
CREATE_CART = 'mutation($input:CheckoutCreateInput!){checkoutCreate(input:$input){checkout{' + CART_FIELDS + '} errors{code field}}}'
ADD_LINE = 'mutation($id:ID!,$lines:[CheckoutLineInput!]!){checkoutLinesAdd(id:$id,lines:$lines){checkout{' + CART_FIELDS + '} errors{code field}}}'
UPDATE_LINE = 'mutation($id:ID!,$lines:[CheckoutLineUpdateInput!]!){checkoutLinesUpdate(id:$id,lines:$lines){checkout{' + CART_FIELDS + '} errors{code field}}}'
DELETE_LINE = 'mutation($id:ID!,$linesIds:[ID!]!){checkoutLinesDelete(id:$id,linesIds:$linesIds){checkout{' + CART_FIELDS + '} errors{code field}}}'

ERROR_MAPPING = {
    'INSUFFICIENT_STOCK': ErrorCode.STOCK_INSUFFICIENT,
    'QUANTITY_GREATER_THAN_LIMIT': ErrorCode.CART_QUANTITY_EXCEEDED,
    'PRODUCT_NOT_PUBLISHED': ErrorCode.CART_PRODUCT_UNAVAILABLE,
    'PRODUCT_UNAVAILABLE_FOR_PURCHASE': ErrorCode.CART_PRODUCT_UNAVAILABLE,
    'UNAVAILABLE_VARIANT_IN_CHANNEL': ErrorCode.CART_PRODUCT_UNAVAILABLE,
    'NOT_FOUND': ErrorCode.NOT_FOUND,
    'REQUIRED': ErrorCode.VALIDATION_REQUIRED,
    'INVALID': ErrorCode.VALIDATION_INVALID,
    'ZERO_QUANTITY': ErrorCode.VALIDATION_INVALID,
    'CHANNEL_INACTIVE': ErrorCode.CART_CHANNEL_UNAVAILABLE,
    'MISSING_CHANNEL_SLUG': ErrorCode.CART_CHANNEL_UNAVAILABLE,
}


def warning(code):
    """Create a non-fatal cart issue; messages are English and contain no IDs."""
    return {'code': code.value, 'severity': 'WARNING', 'field': None, 'message': MESSAGES[code], 'params': {}}


def check_channel(link):
    """Reject a nonempty cart bound to another deployment channel."""
    if link.checkout_id and link.channel_slug != settings.SALEOR_CHANNEL:
        raise DomainError(ErrorCode.CART_CHANNEL_MISMATCH)


def read_remote(checkout_id):
    """Read a private checkout capability; do not send an app token or local PII."""
    data = saleor_query(READ_CART, {'id': checkout_id})
    if 'checkout' not in data:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    cart = data['checkout']
    if cart is not None:
        validate_remote(cart)
        if cart['id'] != checkout_id:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return cart


def validate_remote(cart):
    """Fail closed on malformed provider data or mismatched upstream channel."""
    try:
        if cart['channel']['slug'] != settings.SALEOR_CHANNEL:
            raise DomainError(ErrorCode.CART_CHANNEL_MISMATCH)
        if not isinstance(cart['id'], str) or not cart['id'] or len(cart['id']) > 255 or not isinstance(cart['lines'], list):
            raise ValueError('Invalid checkout data')
        for line in cart['lines']:
            if type(line['quantity']) is not int or line['quantity'] < 1 or not isinstance(line['variant']['id'], str):
                raise ValueError('Invalid line data')
            product_id = line['variant']['product']['id']
            if not isinstance(product_id, str) or not 1 <= len(product_id) <= 255:
                raise ValueError('Invalid product identity')
    except (KeyError, TypeError, ValueError) as error:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error


def mutate_remote(document, operation, variables):
    """Map Saleor business errors without forwarding raw provider messages."""
    data = saleor_query(document, variables)
    try:
        payload = data[operation]
        errors = payload['errors']
        if not isinstance(errors, list):
            raise ValueError('Invalid provider errors')
        if errors:
            issue = errors[0]
            upstream = issue['code']
            # A stable platform field locates the command input; unknown codes stay generic.
            code = ERROR_MAPPING.get(upstream, ErrorCode.CART_REJECTED)
            raise DomainError(code, 'quantity' if upstream in ('INSUFFICIENT_STOCK', 'QUANTITY_GREATER_THAN_LIMIT', 'ZERO_QUANTITY') else 'variantId')
        cart = payload['checkout']
        validate_remote(cart)
        return cart
    except (KeyError, TypeError, ValueError) as error:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error


def public_cart(cart):
    """Normalize totals and public product fields, excluding checkout capabilities."""
    if cart is None:
        return None
    try:
        local = availability.assessment(cart)
        updated_at = parse_datetime(cart['updatedAt'])
        if updated_at is None or updated_at.tzinfo is None:
            raise ValueError('Invalid checkout timestamp')
        return {'lines': [{'variant_id': line['variant']['id'], 'quantity': line['quantity'],
                          'name': line['variant']['name'], 'sku': line['variant'].get('sku'),
                          'quantity_available': line['variant'].get('quantityAvailable'),
                          'local_purchase_allowed': local[line['variant']['product']['id']],
                          'product_id': line['variant']['product']['id'],
                          'product_name': line['variant']['product']['name'],
                          'product_slug': line['variant']['product']['slug'],
                          'thumbnail_url': (line['variant']['product'].get('thumbnail') or {}).get('url'),
                          'unit_price': line['unitPrice'], 'total_price': line['totalPrice']}
                         for line in cart['lines']],
                'subtotal_price': cart['subtotalPrice'], 'shipping_price': cart['shippingPrice'],
                'total_price': cart['totalPrice'], 'updated_at': updated_at}
    except (KeyError, TypeError, ValueError) as error:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error


def cart_response(cart, warnings=None):
    """Project once and add one generic local warning without disclosing store/account moderation facts."""
    value = public_cart(cart)
    issues = list(warnings or [])
    count = sum(line['local_purchase_allowed'] is False for line in value['lines']) if value else 0
    if count:
        issue = warning(WarningCode.CART_ITEMS_UNAVAILABLE)
        issue['params'] = {'unavailableLineCount': count}
        issues.append(issue)
    return value, issues


def get_cart(request):
    """Return owner cart and warnings; no link produces null without a network call.

    Expired remote checkouts are reported, not recreated by a read operation.
    """
    user = require_user(request)
    link = CartLink.objects.filter(user=user).first()
    if not link or not link.checkout_id:
        return None, []
    check_channel(link)
    cart = read_remote(link.checkout_id)
    warnings = [] if cart is not None else [warning(WarningCode.CART_EXPIRED)]
    return cart_response(cart, warnings)


def set_cart_line(request, variant_id, quantity, expected_owner_scope=None, expected_updated_at=UNSET):
    """Set one variant's absolute quantity, or remove it with zero.

    Args:
        request: Required authenticated session; owner cannot be supplied.
        variant_id: Required bounded opaque Saleor variant ID, not a product ID.
        quantity: Required integer from zero to configured maximum; zero removes.
        expected_owner_scope: Optional compatibility input; new clients supply
            the opaque owner scope obtained with their displayed cart.
        expected_updated_at: Required together with expected_owner_scope. Send
            the displayed timestamp, or explicit null for an empty/expired cart.
    Returns:
        tuple[dict | None, list[dict]]: Updated public cart and non-fatal warnings.
    Raises:
        DomainError: Validation, permission, stock, channel or upstream failure.

    The account row is locked to serialize local cart changes across workers.
    Remote operations are not part of the database transaction and cannot be
    rolled back; retry set-to-quantity after rereading instead of incrementing.
    """
    user = require_user(request)
    if not variant_id or len(variant_id) > settings.POLICY['cart']['identifier_max_length']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'variantId')
    if type(quantity) is not int or not 0 <= quantity <= settings.POLICY['cart']['max_quantity_per_line']:
        raise DomainError(ErrorCode.CART_QUANTITY_EXCEEDED, 'quantity',
                          params={'maxQuantity': settings.POLICY['cart']['max_quantity_per_line']})
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        if not user.is_active:
            raise DomainError(ErrorCode.AUTH_REQUIRED)
        if expected_owner_scope is not None:
            if not isinstance(expected_owner_scope, str) or not constant_time_compare(owner_scope(user), expected_owner_scope):
                raise DomainError(ErrorCode.CONFLICT, 'expectedOwnerScope',
                                  'Your account changed. Load your current account before updating your bag.',
                                  {'accountChanged': True})
            if expected_updated_at is UNSET:
                raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'expectedUpdatedAt')
        elif expected_updated_at is not UNSET:
            raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'expectedOwnerScope')
        from .guards import ensure_cart_mutable
        ensure_cart_mutable(user)
        link, _ = CartLink.objects.get_or_create(user=user)
        check_channel(link)
        cart = read_remote(link.checkout_id) if link.checkout_id else None
        if expected_owner_scope is not None:
            try:
                current_updated_at = parse_datetime(cart['updatedAt']) if cart is not None else None
            except (KeyError, TypeError, ValueError) as error:
                raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error
            if cart is not None and (current_updated_at is None or current_updated_at.tzinfo is None):
                raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
            if current_updated_at != expected_updated_at:
                raise DomainError(ErrorCode.CONFLICT, 'expectedUpdatedAt',
                                  'Your bag changed. Check its latest contents before applying your change.')
        expired = bool(link.checkout_id and cart is None)
        warnings = [warning(WarningCode.CART_RECREATED)] if expired and quantity else []
        if cart is None:
            if quantity == 0:
                return None, []
            availability.ensure_variant_allowed(variant_id)
            cart = mutate_remote(CREATE_CART, 'checkoutCreate', {'input': {
                'channel': settings.SALEOR_CHANNEL, 'lines': [{'variantId': variant_id, 'quantity': quantity}]}})
            link.checkout_id = cart['id']
            link.channel_slug = settings.SALEOR_CHANNEL
            link.save(update_fields=['checkout_id', 'channel_slug', 'updated_at'])
        else:
            matching = [line for line in cart['lines'] if line['variant']['id'] == variant_id]
            if len(matching) > 1:
                raise DomainError(ErrorCode.CART_REJECTED, 'variantId')
            line = matching[0] if matching else None
            if quantity > (line['quantity'] if line else 0):
                availability.ensure_variant_allowed(variant_id, cart)
            variables = {'id': link.checkout_id}
            if quantity == 0 and line:
                cart = mutate_remote(DELETE_LINE, 'checkoutLinesDelete', {**variables, 'linesIds': [line['id']]})
            elif line and quantity != line['quantity']:
                cart = mutate_remote(UPDATE_LINE, 'checkoutLinesUpdate', {**variables, 'lines': [{'lineId': line['id'], 'quantity': quantity}]})
            elif not line and quantity > 0:
                if len(cart['lines']) >= settings.POLICY['cart']['max_lines']:
                    raise DomainError(ErrorCode.CART_LINE_LIMIT, 'variantId', params={'maxLines': settings.POLICY['cart']['max_lines']})
                cart = mutate_remote(ADD_LINE, 'checkoutLinesAdd', {**variables, 'lines': [{'variantId': variant_id, 'quantity': quantity}]})
        return cart_response(cart, warnings)
