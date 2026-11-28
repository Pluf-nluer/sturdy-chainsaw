# SPDX-License-Identifier: AGPL-3.0-only
"""Session-scoped cart GraphQL contract without client-supplied checkout IDs."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import services


class TaxedAmount(graphene.ObjectType):
    """Exact Saleor net/gross amounts in the checkout channel currency."""

    net = graphene.Field(Money, required=True)
    gross = graphene.Field(Money, required=True)


class CartLine(graphene.ObjectType):
    """Public line fields; variantId identifies mutation targets, quantity is absolute."""

    variant_id = graphene.ID(required=True)
    quantity = graphene.Int(required=True)
    name = graphene.String(required=True)
    sku = graphene.String()
    quantity_available = graphene.Int()
    local_purchase_allowed = graphene.Boolean()
    product_id = graphene.ID(required=True)
    product_name = graphene.String(required=True)
    product_slug = graphene.String(required=True)
    thumbnail_url = graphene.String()
    unit_price = graphene.Field(TaxedAmount, required=True)
    total_price = graphene.Field(TaxedAmount, required=True)


class Cart(graphene.ObjectType):
    """Saleor-calculated cart snapshot; totals are estimates before final checkout."""

    lines = graphene.List(graphene.NonNull(CartLine), required=True)
    subtotal_price = graphene.Field(TaxedAmount, required=True)
    shipping_price = graphene.Field(TaxedAmount, required=True)
    total_price = graphene.Field(TaxedAmount, required=True)
    updated_at = graphene.DateTime(required=True)


class CartResult(graphene.ObjectType):
    """Business errors, optional cart and warnings; no checkout capability is exposed."""

    ok = graphene.Boolean(required=True)
    cart = graphene.Field(Cart)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)
    warnings = graphene.List(graphene.NonNull(IssueType), required=True)
    context = graphene.Field(lambda: CartContext)


class CartContext(graphene.ObjectType):
    """Private presentation boundary and limits; never authorizes a supplied owner."""

    owner_scope = graphene.String(required=True)
    display_name = graphene.String(required=True)
    max_quantity_per_line = graphene.Int(required=True)
    max_lines = graphene.Int(required=True)
    writes_blocked = graphene.Boolean(required=True)


def result(operation, **kwargs):
    """Convert expected service failures into the common issue envelope."""
    try:
        context = services.cart_context(kwargs['request'])
        cart, warnings = operation(**kwargs)
        return CartResult(ok=True, cart=cart, context=context, errors=[], warnings=warnings)
    except DomainError as error:
        return CartResult(ok=False, cart=None, errors=[error.as_dict()], warnings=[])


class SetCartLine(graphene.Mutation):
    """Add, update or remove a line with an absolute quantity; zero removes."""

    class Arguments:
        variant_id = graphene.ID(required=True)
        quantity = graphene.Int(required=True)
        expected_owner_scope = graphene.String()
        expected_updated_at = graphene.DateTime()

    Output = CartResult

    @staticmethod
    def mutate(root, info, variant_id, quantity, **values):
        """Apply only to the signed-in owner's server-bound cart."""
        return result(services.set_cart_line, request=info.context, variant_id=variant_id, quantity=quantity, **values)


class CartQuery(graphene.ObjectType):
    """Read the authenticated caller's cart; empty is represented by cart=null."""

    my_cart = graphene.Field(CartResult, required=True)

    @staticmethod
    def resolve_my_cart(root, info):
        """Read live Saleor totals or return a safe domain error payload."""
        return result(services.get_cart, request=info.context)


class CartMutation(graphene.ObjectType):
    """Cart mutation registry."""

    set_cart_line = SetCartLine.Field()
