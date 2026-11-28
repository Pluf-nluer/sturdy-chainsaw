# SPDX-License-Identifier: AGPL-3.0-only
"""Pinned native checkout reservations for backend-owned marketplace obligations.

The provider retains native Checkout/Reservation objects. No marketplace tables,
buyer consent or financial state are created in the Saleor database.
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone as datetime_timezone

import graphene
import graphql
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from graphql_relay import from_global_id
from saleor.product.models import ProductVariant
from saleor.channel.models import Channel
from django.utils.dateparse import parse_datetime
from saleor.warehouse.models import Stock, Allocation
from django.utils import timezone
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from saleor.checkout.models import Checkout, CheckoutMetadata
from saleor.checkout.error_codes import CheckoutErrorCode
from saleor.graphql import api
from saleor.graphql.app.dataloaders import get_app_promise
from saleor.graphql.context import get_context_value, set_auth_on_context, clear_context
from saleor.graphql.core.doc_category import DOC_CATEGORY_CHECKOUT
from saleor.graphql.core.types import CheckoutError
from saleor.graphql.core.scalars import UUID
from saleor.graphql.checkout.types import Checkout as CheckoutType
from saleor.graphql.checkout.mutations.checkout_create import CheckoutCreate, CheckoutCreateInput
from saleor.graphql.core.federation.schema import build_federated_schema
from saleor.graphql.site.dataloaders import get_site_promise
from saleor.order.models import Order
from saleor.permission.enums import CheckoutPermissions, OrderPermissions
from saleor.warehouse.models import Reservation

END_OF_OBLIGATION = datetime(9999, 1, 1, tzinfo=datetime_timezone.utc)
MARKER = 'fuzzy_pancake.auction_reservation'


def global_id(kind, identity):
    """Encode a native identity without creating a marketplace ownership assertion."""
    return graphene.Node.to_global_id(kind, str(identity))


def fail(field, code=CheckoutErrorCode.INVALID):
    """Raise a typed native validation error without echoing private request data."""
    raise ValidationError({field: ValidationError('Auction reservation requires review.', code=code.value)})


def lock_reference(reference):
    # Native uniqueness is the existing Checkout UUID. The advisory lock also
    # serializes the absent-row case and terminal-order proof for this key.
    """Serialize native operations for the same UUID, including an absent checkout."""
    key = int.from_bytes(reference.bytes[:8], byteorder='big', signed=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [key])


def request_digest(channel, variant_id):
    """Bind the native reservation marker to one channel, variant and unit."""
    return hashlib.sha256(json.dumps([channel, variant_id, 1], separators=(',', ':')).encode()).hexdigest()


def require_settings(context):
    """Require native anonymous reservation accounting before reserving or editing a held unit."""
    site = get_site_promise(context).get()
    if not site.settings.reserve_stock_duration_anonymous_user:
        fail('reservation', CheckoutErrorCode.INVALID)
    return site.settings


def extend(checkout):
    """Verify one tracked unit and retain its native reservation until explicit discharge."""
    lines = list(checkout.lines.select_related('variant'))
    if len(lines) != 1 or lines[0].quantity != 1 or not lines[0].variant.track_inventory or lines[0].variant.is_preorder_active():
        fail('lines')
    reservations = Reservation.objects.filter(checkout_line=lines[0])
    quantity = reservations.aggregate(value=Sum('quantity_reserved'))['value'] or 0
    if quantity != 1:
        fail('reservation', CheckoutErrorCode.INSUFFICIENT_STOCK)
    reservations.update(reserved_until=END_OF_OBLIGATION)


class ReserveAuctionCheckout(CheckoutCreate):
    class Arguments:
        input = CheckoutCreateInput(required=True)
        reference = UUID(required=True)

    class Meta:
        description = 'Reserve one tracked variant for an authenticated marketplace app.'
        doc_category = DOC_CATEGORY_CHECKOUT
        model = Checkout
        object_type = CheckoutType
        return_field_name = 'checkout'
        error_type_class = CheckoutError
        error_type_field = 'checkout_errors'
        support_meta_field = False
        support_private_meta_field = False

    @classmethod
    def check_permissions(cls, context, permissions=None, **values):
        """Require both native checkout and order privileges for reservation creation."""
        return super().check_permissions(
            context, permissions or [CheckoutPermissions.HANDLE_CHECKOUTS, OrderPermissions.MANAGE_ORDERS],
            require_all_permissions=True,
        )

    @classmethod
    def get_instance(cls, info, **values):
        """Use the durable backend reference as the native checkout UUID."""
        instance = super().get_instance(info, **values)
        instance.token = info.context.auction_reservation_reference
        return instance

    @classmethod
    def perform_mutation(cls, root, info, *, input, reference):
        """Reuse native checkout validation and reserve one unit exactly once for this reference."""
        require_settings(info.context)
        lines = input.get('lines') or []
        if len(lines) != 1 or lines[0].get('quantity') != 1:
            fail('lines')
        # Only channel and one variant are accepted by the fixed HTTP operation.
        digest = request_digest(input['channel'], lines[0]['variant_id'])
        with transaction.atomic():
            lock_reference(reference)
            if Order.objects.filter(checkout_token=reference).exists():
                fail('reference')
            if Checkout.objects.filter(pk=reference).exists():
                metadata = CheckoutMetadata.objects.get(checkout_id=reference)
                record = metadata.private_metadata.get(MARKER)
                if not record or record['digest'] != digest or record['state'] != 'HELD':
                    fail('reference')
                # The HTTP endpoint returns fresh state after this mutation.
                return cls(checkout=None, errors=[])
            info.context.auction_reservation_reference = reference
            response = super().perform_mutation(root, info, input=input)
            checkout = Checkout.objects.select_for_update().get(pk=reference)
            extend(checkout)
            metadata = CheckoutMetadata.objects.get(checkout=checkout)
            metadata.private_metadata[MARKER] = {'digest': digest, 'state': 'HELD'}
            metadata.save(update_fields=['private_metadata'])
            return cls(checkout=response.checkout, errors=[])


class ReservationMutation(api.Mutation):
    reserve_auction_checkout = ReserveAuctionCheckout.Field()


schema = build_federated_schema(
    api.Query, mutation=ReservationMutation, subscription=api.Subscription,
    types=api.unit_enums + list(api.WEBHOOK_TYPES_MAP.values()) + api.PAYMENT_ADDITIONAL_TYPES + api.ASSIGNED_ATTRIBUTE_TYPES,
    directives=graphql.specified_directives + [api.GraphQLDocDirective, api.GraphQLWebhookEventsInfoDirective],
)
RESERVE = '''mutation($reference:UUID!,$input:CheckoutCreateInput!){
reserveAuctionCheckout(reference:$reference,input:$input){errors{code field}}}'''
UPDATE_FIELDS = {
    'checkoutEmailUpdate', 'checkoutShippingAddressUpdate', 'checkoutBillingAddressUpdate',
    'checkoutDeliveryMethodUpdate', 'checkoutLinesUpdate', 'deliveryOptionsCalculate',
}


def state(reference):
    """Observe native order, checkout and reservation proof for a server-bound reference."""
    orders = list(Order.objects.filter(checkout_token=reference).values_list('pk', flat=True)[:2])
    if len(orders) > 1:
        return {'state': 'REVIEW_REQUIRED'}
    if orders:
        return {'state': 'CONVERTED', 'orderId': global_id('Order', orders[0])}
    checkout = Checkout.objects.select_related('metadata_storage', 'channel').filter(pk=reference).first()
    if checkout is None:
        return {'state': 'MISSING'}
    record = checkout.metadata_storage.private_metadata.get(MARKER)
    if not record:
        raise ValueError('Not an auction checkout')
    reservations = list(Reservation.objects.filter(checkout_line__checkout=checkout).select_related('stock'))
    lines = list(checkout.lines.select_related('variant'))
    stocks = []
    for reservation in reservations:
        stock = reservation.stock
        allocated = stock.allocations.aggregate(value=Sum('quantity_allocated'))['value'] or 0
        reserved = Reservation.objects.filter(stock=stock).not_expired().aggregate(value=Sum('quantity_reserved'))['value'] or 0
        stocks.append({'stockId': global_id('Stock', stock.pk), 'warehouseId': str(stock.warehouse_id),
                       'quantity': reservation.quantity_reserved, 'onHand': stock.quantity,
                       'allocated': allocated, 'reserved': reserved,
                       'available': max(0, stock.quantity - allocated - reserved)})
    return {'state': record['state'], 'checkoutId': global_id('Checkout', reference),
            'channel': checkout.channel.slug, 'currency': checkout.currency,
            'buyerContext': record.get('buyer_context'),
            'variantId': global_id('ProductVariant', lines[0].variant_id) if len(lines) == 1 else None,
            'inventoryReserved': record['state'] == 'HELD' and len(lines) == 1 and lines[0].variant.track_inventory
            and not lines[0].variant.is_preorder_active() and sum(row.quantity_reserved for row in reservations) == 1
            and all(row.reserved_until == END_OF_OBLIGATION for row in reservations),
            'stocks': stocks}


def inventory(data):
    """Read native warehouse totals and a bounded page of real obligation sources."""
    required={'operation','reference','channel','variantId','warehouseId','kind','before'}
    if not required<=set(data) or set(data)-required-{'createdFrom','createdUntil','expiresBefore'}:
        raise ValueError()
    dates={}
    for name in ('createdFrom','createdUntil','expiresBefore'):
        value=data.get(name)
        dates[name]=parse_datetime(value) if value is not None else None
        if value is not None and (dates[name] is None or timezone.is_naive(dates[name])):raise ValueError()
    if dates['createdFrom'] and dates['createdUntil'] and dates['createdFrom']>dates['createdUntil']:raise ValueError()
    channel=Channel.objects.get(slug=data['channel'])
    kind, identity=from_global_id(data['variantId'])
    if kind!='ProductVariant':raise ValueError()
    variant=ProductVariant.objects.get(pk=identity)
    stocks=Stock.objects.filter(product_variant=variant,warehouse__channels__slug=data['channel']).distinct()
    if data['warehouseId'] is not None:stocks=stocks.filter(warehouse_id=uuid.UUID(data['warehouseId']))
    stock_rows=list(stocks.order_by('pk')[:101])
    if len(stock_rows)>100:raise ValueError()
    result=[]
    for stock in stock_rows:
        allocated=stock.allocations.aggregate(value=Sum('quantity_allocated'))['value'] or 0
        reserved=stock.reservations.not_expired().aggregate(value=Sum('quantity_reserved'))['value'] or 0
        result.append(dict(warehouseId=str(stock.warehouse_id),stockId=global_id('Stock',stock.pk),
            onHand=stock.quantity,allocated=allocated,reserved=reserved,
            available=max(0,stock.quantity-allocated-reserved) if variant.track_inventory and not variant.is_preorder_active() else None))
    allocations=Allocation.objects.filter(stock__in=stocks,quantity_allocated__gt=0).select_related('stock','order_line__order')
    reservations=Reservation.objects.filter(stock__in=stocks,quantity_reserved__gt=0).not_expired().select_related(
        'stock','checkout_line__checkout__metadata_storage')
    if dates['createdFrom'] is not None:
        allocations=allocations.filter(order_line__order__created_at__gte=dates['createdFrom'])
        reservations=reservations.filter(checkout_line__checkout__created_at__gte=dates['createdFrom'])
    if dates['createdUntil'] is not None:
        allocations=allocations.filter(order_line__order__created_at__lte=dates['createdUntil'])
        reservations=reservations.filter(checkout_line__checkout__created_at__lte=dates['createdUntil'])
    if dates['expiresBefore'] is not None:
        allocations=allocations.none()
        reservations=reservations.filter(reserved_until__lte=dates['expiresBefore'])
    source_kind=data['kind']
    if source_kind not in (None,'ORDER','AUCTION','CHECKOUT'):raise ValueError()
    if source_kind in ('AUCTION','CHECKOUT'):
        allocations=allocations.none()
        marker={'checkout_line__checkout__metadata_storage__private_metadata__has_key':MARKER}
        reservations=reservations.filter(**marker) if source_kind=='AUCTION' else reservations.exclude(**marker)
    if source_kind=='ORDER':reservations=reservations.none()
    total_count=allocations.count()+reservations.count()
    before=data['before']
    if before is not None:
        prefix,number=before.split(':')
        if prefix not in ('A','R') or not number.isdigit() or not 0<int(number)<2**63:raise ValueError()
        if prefix=='A':allocations=allocations.filter(pk__lt=int(number))
        else:
            allocations=allocations.none()
            reservations=reservations.filter(pk__lt=int(number))
    sources=[]
    for row in allocations.order_by('-pk')[:51]:
        order=row.order_line.order
        sources.append(dict(cursor='A:'+str(row.pk),kind='ORDER',state='ALLOCATED',
            warehouseId=str(row.stock.warehouse_id),quantity=row.quantity_allocated,
            sourceReference=str(order.pk),createdAt=order.created_at.isoformat(),expiresAt=None))
    if len(sources)<51:
        for row in reservations.order_by('-pk')[:51-len(sources)]:
            checkout=row.checkout_line.checkout
            record=checkout.metadata_storage.private_metadata.get(MARKER)
            sources.append(dict(cursor='R:'+str(row.pk),kind='AUCTION' if record else 'CHECKOUT',state='HELD',
                warehouseId=str(row.stock.warehouse_id),quantity=row.quantity_reserved,
                sourceReference=str(checkout.pk),createdAt=checkout.created_at.isoformat(),
                expiresAt=None if record else row.reserved_until.isoformat()))
    return dict(channel=channel.slug,currency=channel.currency_code,stocks=result,trackInventory=variant.track_inventory,preorder=variant.is_preorder_active(),observedAt=timezone.now().isoformat(),
        totalCount=total_count,sources=sources[:50],hasNextPage=len(sources)>50,
        endCursor=sources[49]['cursor'] if len(sources)>50 else None)


def execute(document, variables, context, selected_schema=api.schema):
    """Execute an internal native document with the pinned schema and authenticated context."""
    result = graphql.graphql(selected_schema, document, context_value=context, variable_values=variables)
    if result.errors:
        raise ValueError('Native operation failed')
    return result.data


@csrf_exempt
@require_POST
def endpoint(request):
    """Authorize the app and dispatch bounded fixed stock operations on the primary database."""
    context = None
    try:
        context = get_context_value(request)
        context.allow_replica = False
        context.app = get_app_promise(context).get()
        set_auth_on_context(context)
        permissions = [CheckoutPermissions.HANDLE_CHECKOUTS, OrderPermissions.MANAGE_ORDERS]
        if not context.app or not context.app.is_active or not CheckoutCreate.check_permissions(
            context, permissions, require_all_permissions=True,
        ):
            return JsonResponse({'error': 'PERMISSION_DENIED'}, status=403)
        if len(request.body) > 65536:
            return JsonResponse({'error': 'INVALID_INPUT'}, status=400)
        data = json.loads(request.body)
        reference = uuid.UUID(data['reference'])
        operation = data['operation']
        if operation=='INVENTORY':
            return JsonResponse(inventory(data))
        if operation == 'RESERVE':
            if set(data) != {'operation', 'reference', 'channel', 'variantId'}:
                raise ValueError()
            variables = {'reference': str(reference), 'input': {'channel': data['channel'],
                         'lines': [{'variantId': data['variantId'], 'quantity': 1}]}}
            result = execute(RESERVE, variables, context, schema)
            errors = result['reserveAuctionCheckout']['errors']
            if errors:
                return JsonResponse({'errors': errors}, status=409)
            return JsonResponse(state(reference))
        if operation == 'READ':
            if set(data) != {'operation', 'reference'}:
                raise ValueError()
            with transaction.atomic():
                lock_reference(reference)
                result = state(reference)
            result['reservationEnabled'] = bool(get_site_promise(context).get().settings.reserve_stock_duration_anonymous_user)
            return JsonResponse(result)
        with transaction.atomic():
            lock_reference(reference)
            checkout = Checkout.objects.select_for_update().filter(pk=reference).first()
            if checkout is None:
                outcome = state(reference)
                if operation != 'RELEASE' or outcome['state'] != 'MISSING':
                    return JsonResponse(outcome)
                if set(data) != {'operation', 'reference', 'channel', 'variantId'}:
                    raise ValueError()
                # A durable empty checkout cancels even a reserve request which
                # arrives late. Reusing the existing UUID prevents resurrection.
                context.auction_reservation_reference = reference
                info = type('NativeMutationInfo', (), {'context': context, 'schema': schema})()
                CheckoutCreate.perform_mutation.__func__(
                    ReserveAuctionCheckout, None, info, input={'channel': data['channel'], 'lines': []},
                )
                checkout = Checkout.objects.select_for_update().get(pk=reference)
                metadata = CheckoutMetadata.objects.get(checkout=checkout)
                metadata.private_metadata[MARKER] = {
                    'digest': request_digest(data['channel'], data['variantId']), 'state': 'HELD',
                }
                metadata.save(update_fields=['private_metadata'])
            metadata = CheckoutMetadata.objects.get(checkout=checkout)
            record = metadata.private_metadata.get(MARKER)
            if (operation == 'RELEASE' and record and record['state'] == 'RELEASED'
                    and set(data) == {'operation', 'reference', 'channel', 'variantId'}
                    and record['digest'] == request_digest(data['channel'], data['variantId'])):
                return JsonResponse(state(reference))
            if not record or record['state'] != 'HELD':
                raise ValueError()
            if operation == 'RELEASE':
                if (set(data) != {'operation', 'reference', 'channel', 'variantId'}
                        or record['digest'] != request_digest(data['channel'], data['variantId'])):
                    raise ValueError()
                checkout.lines.all().delete()
                record['state'] = 'RELEASED'
                metadata.private_metadata[MARKER] = record
                metadata.save(update_fields=['private_metadata'])
                return JsonResponse(state(reference))
            if operation not in ('UPDATE', 'PREPARE') or set(data) != {'operation', 'reference', 'document', 'variables', 'offerReference'}:
                raise ValueError()
            offer_reference = str(uuid.UUID(data['offerReference']))
            if operation == 'UPDATE' and record.get('buyer_context') != offer_reference:
                raise ValueError()
            variables = data['variables']
            if variables.get('id') != global_id('Checkout', reference):
                raise ValueError()
            document = graphql.parse(data['document'])
            definitions = document.definitions
            if len(definitions) != 1 or len(definitions[0].selection_set.selections) != 1:
                raise ValueError()
            field = definitions[0].selection_set.selections[0]
            if field.name.value not in UPDATE_FIELDS or field.alias is not None:
                raise ValueError()
            require_settings(context)
            if not state(reference)['inventoryReserved']:
                raise ValueError()
            if operation == 'PREPARE':
                if field.name.value != 'checkoutLinesUpdate':
                    raise ValueError()
                if record.get('buyer_context') != offer_reference:
                    retired = record.get('retired_contexts', [])
                    if offer_reference in retired:
                        raise ValueError()
                    if record.get('buyer_context'):
                        retired.append(record['buyer_context'])
                    # Native checkout contact belongs to one recipient at a time.
                    # Previously submitted addresses remain private native records.
                    checkout.email = None
                    checkout.shipping_address_id = None
                    checkout.billing_address_id = None
                    checkout.shipping_method_id = None
                    checkout.shipping_method_name = None
                    checkout.external_shipping_method_id = None
                    checkout.collection_point_id = None
                    checkout.deliveries.all().delete()
                    checkout.save(update_fields=['email', 'shipping_address', 'billing_address',
                        'shipping_method', 'shipping_method_name', 'external_shipping_method_id',
                        'collection_point', 'last_change'])
                    record.update(buyer_context=offer_reference, retired_contexts=retired)
                    metadata.private_metadata[MARKER] = record
                    metadata.save(update_fields=['private_metadata'])
            result = execute(data['document'], variables, context)
            payload = result[field.name.value]
            if payload['errors']:
                # Returning normally would commit partial native changes.
                transaction.set_rollback(True)
                return JsonResponse({'native': result})
            extend(checkout)
            return JsonResponse({'native': result})
    except (ValueError, KeyError, TypeError, ValidationError):
        return JsonResponse({'error': 'INVALID_RESERVATION_OPERATION'}, status=409)
    except Exception as error:
        import logging
        logging.getLogger(__name__).warning('Native auction reservation unavailable (%s)', type(error).__name__)
        return JsonResponse({'error': 'RESERVATION_UNAVAILABLE'}, status=503)
    finally:
        if context is not None:
            clear_context(context)
