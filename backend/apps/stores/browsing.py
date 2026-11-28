# SPDX-License-Identifier: AGPL-3.0-only
"""Public store discovery and owner-scoped profile editing."""
import graphene
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.utils.text import slugify
from graphene_django import DjangoObjectType
from apps.accounts.services import require_user
from apps.accounts.schema import Result, execute, IssueType
from apps.core.errors import DomainError, ErrorCode
from apps.catalog.schema import page_size
from .models import Store
from .status_schema import StoreStatusQuery, StoreStatusMutation


class StoreType(DjangoObjectType):
    """Allowlisted public store fields, excluding owner contact and onboarding evidence."""
    logo_url = graphene.String()
    seller_display_name = graphene.String(required=True)

    @staticmethod
    def resolve_seller_display_name(root, info):
        return root.owner.display_name or 'Store team'

    class Meta:
        model = Store
        fields = ('id','name','slug','description','shipping_policy','return_policy','country','is_active','is_suspended','created_at','updated_at', 'logo_revision', 'logo_alt', 'status_revision')

    @staticmethod
    def resolve_logo_url(root, info):
        from .logos import logo_url
        return logo_url(root)


class StoreLogoResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    store = graphene.Field(StoreType)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def logo_result(operation, **values):
    try:
        store, changed = operation(**values)
        return StoreLogoResult(ok=True, changed=changed, store=store, errors=[])
    except DomainError as error:
        return StoreLogoResult(ok=False, changed=False, errors=[error.as_dict()])


class UploadMyStoreLogo(graphene.Mutation):
    """Strict base64 JPEG/PNG input; no store ID or arbitrary URL accepted."""
    class Arguments:
        expected_revision = graphene.Int(required=True)
        image_base64 = graphene.String(required=True)
        alt = graphene.String(default_value='')
    Output = StoreLogoResult

    @staticmethod
    def mutate(root, info, **values):
        from .logos import upload
        return logo_result(upload, request=info.context, **values)


class DeleteMyStoreLogo(graphene.Mutation):
    class Arguments:
        expected_revision = graphene.Int(required=True)
    Output = StoreLogoResult

    @staticmethod
    def mutate(root, info, expected_revision):
        from .logos import delete
        return logo_result(delete, request=info.context, expected_revision=expected_revision)


class StoreInput(graphene.InputObjectType):
    """Optional profile patch; name is required on first creation, null is rejected."""
    name = graphene.String()
    description = graphene.String()
    shipping_policy = graphene.String()
    return_policy = graphene.String()
    country = graphene.String()
    is_active = graphene.Boolean()


def save_store(request, values):
    """Create or edit the caller's store; ownership/moderation fields are not inputs."""
    user = require_user(request)
    from apps.catalog.management import platform_admin
    if user.role != 'SELLER' and not platform_admin(user):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    with transaction.atomic():
        from apps.accounts.models import User
        user = User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active:
            raise DomainError(ErrorCode.AUTH_REQUIRED)
        if user.role != 'SELLER' and not platform_admin(user):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        store = Store.objects.select_for_update().filter(owner=user).first()
        if store and store.is_suspended:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        if store is None:
            if not values.get('name'):
                raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'name')
            store = Store(owner=user, slug=slugify(values['name']) + '-' + str(user.pk))
        if 'name' in values and (not values['name'] or not values['name'].strip() or len(values['name']) > settings.POLICY['stores']['name_max_length']):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'name')
        if 'is_active' in values and type(values['is_active']) is not bool:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'isActive')
        for key,value in values.items():
            if key == 'is_active':
                continue
            if value is None or isinstance(value,str) and len(value) > settings.POLICY['stores']['text_max_length']:
                raise DomainError(ErrorCode.VALIDATION_INVALID, key)
            setattr(store,key,value)
        try:
            store.full_clean()
            store.save()
            if 'is_active' in values:
                from .status import record
                record(user, store, 'LEGACY_PROFILE', 'USER_REQUEST', active=values['is_active'])
        except (ValidationError, IntegrityError):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'input') from None
    return True


class SaveMyStore(graphene.Mutation):
    """Owner-only profile command."""
    class Arguments:
        input = StoreInput(required=True)
    Output = Result
    @staticmethod
    def mutate(root, info, input):
        """Save only the store associated with the authenticated owner."""
        return execute(save_store, request=info.context, values=dict(input))


class SetStoreSuspended(graphene.Mutation):
    """Moderate a store separately from its owner's active toggle."""
    class Arguments:
        id = graphene.Int(required=True)
        suspended = graphene.Boolean(required=True)
    Output = Result
    @staticmethod
    def mutate(root, info, id, suspended):
        """Require platform product-management permission before changing moderation."""
        try:
            from .status import legacy_suspend
            legacy_suspend(info.context, id, suspended)
            return Result(ok=True,errors=[],warnings=[])
        except DomainError as error:
            return Result(ok=False,errors=[error.as_dict()],warnings=[])


class StoreDirectoryPage(graphene.ObjectType):
    """Bounded public directory with an actual lookahead, never a guessed count."""
    stores = graphene.List(graphene.NonNull(StoreType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.Int()
    end_cursor = graphene.String()
    total_count = graphene.Int()


StoreDirectoryOrder = graphene.Enum('StoreDirectoryOrder',[(key,key) for key in ('DIRECTORY','NAME_ASC','NAME_DESC','NEWEST')])


def public_stores(search='', after_id=None):
    """The same visibility and search rules apply to old lists and new pages."""
    search = search or ''
    if len(search) > settings.CATALOG_SEARCH_MAX_LENGTH or after_id is not None and after_id < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
    rows = Store.objects.select_related('owner').filter(is_active=True,is_suspended=False,owner__is_active=True)
    if search:
        rows = rows.filter(Q(name__icontains=search)|Q(description__icontains=search))
    if after_id is not None:
        rows = rows.filter(id__gt=after_id)
    return rows.order_by('id')


class StoreQuery(StoreStatusQuery):
    """Public search plus authenticated owner access to the private store profile."""
    stores = graphene.List(graphene.NonNull(StoreType), search=graphene.String(), first=graphene.Int(), after_id=graphene.Int(), required=True)
    store_directory = graphene.Field(StoreDirectoryPage, search=graphene.String(), first=graphene.Int(), after_id=graphene.Int(),
                                    seller=graphene.String(),country=graphene.String(),order=StoreDirectoryOrder(default_value=StoreDirectoryOrder.DIRECTORY),
                                    after=graphene.String(),include_total=graphene.Boolean(default_value=False), required=True)
    store_countries = graphene.List(graphene.NonNull(graphene.String),required=True)

    @staticmethod
    def resolve_store_countries(root,info):
        from .directory import countries
        return countries()
    store = graphene.Field(StoreType, slug=graphene.String(required=True))
    my_store = graphene.Field(StoreType)
    admin_stores = graphene.List(graphene.NonNull(StoreType),first=graphene.Int(),after_id=graphene.Int(),required=True)
    @staticmethod
    def resolve_stores(root, info, search='', first=None, after_id=None):
        """Search active, unsuspended stores using bounded keyset pagination."""
        return public_stores(search, after_id)[:page_size(first)]

    @staticmethod
    def resolve_store_directory(root, info, search='', first=None, after_id=None,order=StoreDirectoryOrder.DIRECTORY,**values):
        if order is None:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'order','Choose a supported sort option.')
        from .directory import page
        return page(page_size(first),search=search,after_id=after_id,order=order.value,**values)
    @staticmethod
    def resolve_store(root, info, slug):
        """Return a public profile without exposing legal identity evidence."""
        return Store.objects.filter(slug=slug,is_active=True,is_suspended=False,owner__is_active=True).first()
    @staticmethod
    def resolve_my_store(root, info):
        """Return the caller's profile even when paused or suspended."""
        return Store.objects.filter(owner=require_user(info.context)).first()

    @staticmethod
    def resolve_admin_stores(root,info,first=None,after_id=None):
        """Read all store moderation states only with the platform permission."""
        from apps.catalog.management import require_admin
        require_admin(info.context)
        rows = Store.objects.all()
        if after_id is not None:
            if after_id < 0:
                raise DomainError(ErrorCode.VALIDATION_INVALID,'afterId')
            rows = rows.filter(id__gt=after_id)
        return rows.order_by('id')[:page_size(first)]


class StoreMutation(StoreStatusMutation):
    """Profile and moderation command registry."""
    save_my_store = SaveMyStore.Field()
    set_store_suspended = SetStoreSuspended.Field()
    upload_my_store_logo = UploadMyStoreLogo.Field()
    delete_my_store_logo = DeleteMyStoreLogo.Field()


class StoreProductPage(graphene.ObjectType):
    """Local ownership cursor with a batch of anonymously visible Saleor products."""
    from apps.catalog.schema import Product
    products = graphene.List(graphene.NonNull(Product),required=True)
    end_id = graphene.UUID()
    has_next_page = graphene.Boolean(required=True)


class StoreCatalogQuery(graphene.ObjectType):
    """Public products selected by authoritative store ownership, never metadata."""
    store_products = graphene.Field(StoreProductPage,slug=graphene.String(required=True),first=graphene.Int(),after_id=graphene.UUID(),required=True)
    @staticmethod
    def resolve_store_products(root,info,slug,first=None,after_id=None):
        """Fetch one bounded local page and batch-confirm upstream channel visibility."""
        from apps.catalog.models import ManagedProduct
        from apps.catalog.schema import saleor_query, PRODUCT_FIELDS, normalize_product
        limit = page_size(first)
        store = Store.objects.filter(slug=slug,is_active=True,is_suspended=False,owner__is_active=True).first()
        if not store:
            raise DomainError(ErrorCode.NOT_FOUND,'slug')
        rows = ManagedProduct.objects.filter(store=store,sync_status='READY',desired_published=True,saleor_id__isnull=False)
        if after_id is not None:
            rows = rows.filter(id__gt=after_id)
        batch = list(rows.order_by('id')[:limit+1])
        records = batch[:limit]
        if not records:
            return {'products':[],'end_id':None,'has_next_page':False}
        data = saleor_query('query($ids:[ID!],$first:Int!,$channel:String!){products(channel:$channel,first:$first,filter:{ids:$ids}){edges{node{'+PRODUCT_FIELDS+'}}}}',
                            {'ids':[record.saleor_id for record in records],'first':limit,'channel':settings.SALEOR_CHANNEL})
        try:
            products = {edge['node']['id']:normalize_product(edge['node']) for edge in data['products']['edges']}
            return {'products':[products[record.saleor_id] for record in records if record.saleor_id in products],
                    'end_id':records[-1].pk,'has_next_page':len(batch)>limit}
        except (TypeError,KeyError):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
