# SPDX-License-Identifier: AGPL-3.0-only
"""Address-book API. All entry reads and writes are scoped to the caller."""
import graphene
from graphene_django import DjangoObjectType
from .models import Address
from .schema import Result, execute
from . import services


class AddressType(DjangoObjectType):
    """Private address representation with explicit field exposure."""

    class Meta:
        model = Address
        fields = ('id', 'label', 'recipient', 'phone_number', 'company', 'street_line1',
                  'street_line2', 'city', 'district', 'region', 'postal_code', 'country',
                  'delivery_note', 'is_default', 'created_at', 'updated_at')


class AddressInput(graphene.InputObjectType):
    """Patch fields are optional; creation requires recipient, line1, city and country."""

    label = graphene.String()
    recipient = graphene.String()
    phone_number = graphene.String()
    company = graphene.String()
    street_line1 = graphene.String()
    street_line2 = graphene.String()
    city = graphene.String()
    district = graphene.String()
    region = graphene.String()
    postal_code = graphene.String()
    country = graphene.String()
    delivery_note = graphene.String()
    is_default = graphene.Boolean()


class SaveAddress(graphene.Mutation):
    """Create without id, or patch a private entry when id is supplied."""

    class Arguments:
        id = graphene.Int()
        input = AddressInput(required=True)
        expected_updated_at = graphene.DateTime()

    Output = Result

    @staticmethod
    def mutate(root, info, input, id=None, expected_updated_at=None):
        """Apply validated owner-scoped address changes."""
        return execute(services.save_address, request=info.context, address_id=id, expected_updated_at=expected_updated_at, **dict(input))


class DeleteAddress(graphene.Mutation):
    """Delete an owned address without exposing entries owned by other users."""

    class Arguments:
        id = graphene.Int(required=True)
        expected_updated_at = graphene.DateTime()

    Output = Result

    @staticmethod
    def mutate(root, info, id, expected_updated_at=None):
        """Return NOT_FOUND for both absent and foreign entries."""
        return execute(services.delete_address, request=info.context, address_id=id, expected_updated_at=expected_updated_at)


class SetDefaultAddress(graphene.Mutation):
    """Select an owned default; never replace a checkout or historical snapshot."""
    class Arguments:
        id = graphene.Int(required=True)
        expected_updated_at = graphene.DateTime()
    Output = Result

    @staticmethod
    def mutate(root, info, id, expected_updated_at=None):
        return execute(services.save_address, request=info.context, address_id=id, expected_updated_at=expected_updated_at, is_default=True)


AddressBookOrder = graphene.Enum('AddressBookOrder', [(key, key) for key in ('DEFAULT_FIRST', 'NEWEST', 'OLDEST')])


class AddressBookPage(graphene.ObjectType):
    addresses = graphene.List(graphene.NonNull(AddressType), required=True)
    default_address = graphene.Field(AddressType)
    total_count = graphene.Int(required=True)
    has_next_page = graphene.Boolean(required=True)
    end_cursor = graphene.String()


class AddressQuery(graphene.ObjectType):
    """Paginated private address book."""

    addresses = graphene.List(graphene.NonNull(AddressType), first=graphene.Int(), required=True)
    address_book = graphene.Field(AddressBookPage, first=graphene.Int(), after=graphene.String(), search=graphene.String(), country=graphene.String(),
                                  is_default=graphene.Boolean(), order=AddressBookOrder(default_value=AddressBookOrder.DEFAULT_FIRST), required=True)
    my_address = graphene.Field(AddressType, id=graphene.Int(required=True), required=True)

    @staticmethod
    def resolve_address_book(root, info, order=AddressBookOrder.DEFAULT_FIRST, **values):
        from .address_book import page
        return page(info.context, order=order.value if order is not None else None, **values)

    @staticmethod
    def resolve_my_address(root, info, id):
        from .address_book import get
        return get(info.context, id)

    @staticmethod
    def resolve_addresses(root, info, first=None):
        """Return a bounded list; first is an optional safe presentation setting."""
        from django.conf import settings
        from apps.core.errors import DomainError, ErrorCode
        user = services.address_owner(info.context)
        first = settings.POLICY['catalog']['default_page_size'] if first is None else first
        if not 1 <= first <= settings.POLICY['catalog']['max_page_size']:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
        return Address.objects.filter(user=user).order_by('-is_default', 'id')[:first]


class AddressMutation(graphene.ObjectType):
    """Owner-only address commands."""

    save_address = SaveAddress.Field()
    delete_address = DeleteAddress.Field()
    set_default_address = SetDefaultAddress.Field()
