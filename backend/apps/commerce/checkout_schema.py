# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only checkout preparation; no client checkout IDs, payment or completion API."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from .schema import Cart
from . import checkout as services


class CheckoutAddress(graphene.ObjectType):
    first_name = graphene.String(required=True)
    last_name = graphene.String(required=True)
    company_name = graphene.String(required=True)
    street_address1 = graphene.String(required=True)
    street_address2 = graphene.String(required=True)
    city = graphene.String(required=True)
    city_area = graphene.String(required=True)
    postal_code = graphene.String(required=True)
    country = graphene.String(required=True)
    country_area = graphene.String(required=True)
    phone = graphene.String()


class CheckoutSnapshot(graphene.ObjectType):
    cart = graphene.Field(Cart, required=True)
    email = graphene.String()
    shipping_required = graphene.Boolean(required=True)
    shipping_address = graphene.Field(CheckoutAddress)
    billing_address = graphene.Field(CheckoutAddress)
    selected_option_id = graphene.ID()
    selected_option_name = graphene.String()
    details_complete = graphene.Boolean(required=True)
    missing_fields = graphene.List(graphene.NonNull(graphene.String), required=True)
    preparation_issues = graphene.List(graphene.NonNull(graphene.String), required=True)


class CheckoutResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    checkout = graphene.Field(CheckoutSnapshot)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)
    warnings = graphene.List(graphene.NonNull(IssueType), required=True)


class CheckoutDeliveryOption(graphene.ObjectType):
    option_id = graphene.ID(required=True)
    name = graphene.String(required=True)
    quoted_price = graphene.Field(Money, required=True)
    minimum_delivery_days = graphene.Int()
    maximum_delivery_days = graphene.Int()


class CheckoutDeliveryOptionsResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    options = graphene.List(graphene.NonNull(CheckoutDeliveryOption))
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(operation, **values):
    try:
        row, warnings = operation(**values)
        return CheckoutResult(ok=True, checkout=row, errors=[], warnings=warnings)
    except DomainError as error:
        return CheckoutResult(ok=False, checkout=None, errors=[error.as_dict()], warnings=[])


class CheckoutQuery(graphene.ObjectType):
    my_checkout = graphene.Field(CheckoutResult, auction_offer_id=graphene.UUID(), required=True)

    @staticmethod
    def resolve_my_checkout(root, info, **values):
        return result(services.get, request=info.context, **values)


class SetMyCheckoutEmail(graphene.Mutation):
    class Arguments:
        auction_offer_id = graphene.UUID()
        email = graphene.String(required=True)
        expected_updated_at = graphene.DateTime(required=True)
    Output = CheckoutResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.set_email, request=info.context, **values)


class SetMyCheckoutAddress(graphene.Mutation):
    class Arguments:
        auction_offer_id = graphene.UUID()
        kind = graphene.String(required=True)
        address_id = graphene.ID(required=True)
        first_name = graphene.String(required=True)
        last_name = graphene.String(required=True)
        expected_updated_at = graphene.DateTime(required=True)
    Output = CheckoutResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.set_address, request=info.context, **values)


class CalculateMyCheckoutDeliveryOptions(graphene.Mutation):
    class Arguments:
        auction_offer_id = graphene.UUID()

    Output = CheckoutDeliveryOptionsResult

    @staticmethod
    def mutate(root, info, **values):
        try:
            return CheckoutDeliveryOptionsResult(ok=True, options=services.calculate(info.context, **values), errors=[])
        except DomainError as error:
            return CheckoutDeliveryOptionsResult(ok=False, options=None, errors=[error.as_dict()])


class SelectMyCheckoutDelivery(graphene.Mutation):
    class Arguments:
        auction_offer_id = graphene.UUID()
        option_id = graphene.ID(required=True)
        expected_updated_at = graphene.DateTime(required=True)
    Output = CheckoutResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.select, request=info.context, **values)


class CheckoutMutation(graphene.ObjectType):
    set_my_checkout_email = SetMyCheckoutEmail.Field()
    set_my_checkout_address = SetMyCheckoutAddress.Field()
    calculate_my_checkout_delivery_options = CalculateMyCheckoutDeliveryOptions.Field()
    select_my_checkout_delivery = SelectMyCheckoutDelivery.Field()
