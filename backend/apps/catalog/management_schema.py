# SPDX-License-Identifier: AGPL-3.0-only
"""Separate seller-owned and platform-wide management interfaces."""
import graphene
from graphene_django import DjangoObjectType
from django.conf import settings
from apps.accounts.services import require_user
from apps.accounts.schema import IssueType, Result, execute
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store
from .models import ManagedProduct
from .schema import page_size, Product, CatalogQuery
from .admin_client import admin_query
from . import management as services

ProductKind = graphene.Enum('ProductKind', [(value,value) for value in services.KINDS])
CardCondition = graphene.Enum('CardCondition', [(value,value) for value in services.CONDITIONS])
ProductLanguage = graphene.Enum('ProductLanguage', [(value,value) for value in services.LANGUAGES])


class ManagedProductType(DjangoObjectType):
    """Desired state and synchronization status; desiredPrice is not a checkout quote."""
    tags = graphene.List(graphene.NonNull(graphene.String),required=True)
    saleor_id = graphene.ID()
    variant_id = graphene.ID()
    desired_price = graphene.Decimal(source='price', required=True)
    expected_currency = graphene.String()
    store_id = graphene.Int(required=True)
    class Meta:
        model = ManagedProduct
        fields = ('id','saleor_id','variant_id','name','slug','description','product_type_id','category_id','sku',
                  'kind','condition','language','tags','low_stock_threshold','expected_currency','desired_published','sync_status','revision','created_at','updated_at')


    @staticmethod
    def resolve_expected_currency(root,info):return root.expected_currency or None


    @staticmethod
    def resolve_variant_id(root,info):
        """Use null rather than an empty identifier before first successful synchronization."""
        return root.variant_id or None


class ProductInput(graphene.InputObjectType):
    """Optional patch fields; create requires name, productTypeId, sku and price."""
    name = graphene.String()
    slug = graphene.String()
    description = graphene.String()
    product_type_id = graphene.ID()
    category_id = graphene.ID()
    sku = graphene.String()
    price = graphene.Decimal()
    kind = ProductKind()
    condition = CardCondition()
    language = ProductLanguage()
    tags = graphene.List(graphene.NonNull(graphene.String))
    desired_published = graphene.Boolean()
    low_stock_threshold = graphene.Int()


class ManagementResult(graphene.ObjectType):
    """An explicit desired-state save or sync result with safe errors."""
    ok = graphene.Boolean(required=True)
    product = graphene.Field(ManagedProductType)
    errors = graphene.List(graphene.NonNull(IssueType),required=True)


def run(operation, **kwargs):
    """Keep business failures in payloads; unexpected faults use the safe global formatter."""
    try:
        return ManagementResult(ok=True,product=operation(**kwargs),errors=[])
    except DomainError as error:
        return ManagementResult(ok=False,product=None,errors=[error.as_dict()])


class SaveManagedProduct(graphene.Mutation):
    """Save a draft/patch without claiming the upstream synchronization succeeded."""
    class Arguments:
        store_id = graphene.Int()
        id = graphene.UUID()
        expected_revision = graphene.Int()
        input = ProductInput(required=True)
    Output = ManagementResult
    @staticmethod
    def mutate(root, info, input, store_id=None, id=None, expected_revision=None):
        """Normalize enum values and persist caller-scoped desired state."""
        values = {key:getattr(value,'value',value) for key,value in dict(input).items()}
        return run(services.save_intent,request=info.context,store_id=store_id,values=values,product_id=id,expected_revision=expected_revision)


class SyncManagedProduct(graphene.Mutation):
    """Apply a stable desired revision to Saleor, or return an explicit failure."""
    class Arguments:
        id = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = ManagementResult
    @staticmethod
    def mutate(root, info, id, expected_revision):
        """Only the owner or a permitted platform admin can synchronize."""
        return run(services.synchronize,request=info.context,product_id=id,expected_revision=expected_revision)


class DeleteManagedProduct(SyncManagedProduct):
    """Delete an owned product and retain its local audit tombstone."""
    @staticmethod
    def mutate(root, info, id, expected_revision):
        """Deletion is explicit and revision checked."""
        return run(services.delete_product,request=info.context,product_id=id,expected_revision=expected_revision)


class SetManagedStock(graphene.Mutation):
    """Owner-scoped absolute quantity in an allowlisted shared warehouse."""
    class Arguments:
        id = graphene.UUID(required=True)
        warehouse_id = graphene.ID(required=True)
        quantity = graphene.Int(required=True)
        expected_revision = graphene.Int(required=True)
    Output = ManagementResult
    @staticmethod
    def mutate(root, info, id, warehouse_id, quantity, expected_revision):
        """Use Saleor stock APIs, never local arithmetic on inventory."""
        return run(services.set_stock,request=info.context,product_id=id,warehouse_id=warehouse_id,quantity=quantity,expected_revision=expected_revision)


class AdminProductInput(graphene.InputObjectType):
    """Allowlisted platform edits; no ownership, custom token or arbitrary upstream input."""
    name = graphene.String()
    description = graphene.String()
    desired_published = graphene.Boolean()
    low_stock_threshold = graphene.Int()


class AdminEditProduct(graphene.Mutation):
    """Edit any Saleor product, including products not linked to a store."""
    class Arguments:
        product_id = graphene.ID(required=True)
        input = AdminProductInput(required=True)
        expected_revision = graphene.Int()
    Output = Result
    @staticmethod
    def mutate(root, info, product_id, input, expected_revision=None):
        """Require platform permission before forwarding a fixed admin operation."""
        return execute(services.admin_edit,request=info.context,saleor_id=product_id,values=dict(input),expected_revision=expected_revision)


class AdminDeleteProduct(graphene.Mutation):
    """Delete any Saleor product with permission and linked revision checks."""
    class Arguments:
        product_id = graphene.ID(required=True)
        expected_revision = graphene.Int()
    Output = Result
    @staticmethod
    def mutate(root, info, product_id, expected_revision=None):
        """Retain a tombstone when a local ownership record exists."""
        return execute(services.admin_delete,request=info.context,saleor_id=product_id,expected_revision=expected_revision)


class ManagementAccess(graphene.ObjectType):
    """Only permitted admins receive the external staff Dashboard URL."""
    can_manage_store = graphene.Boolean(required=True)
    can_manage_platform = graphene.Boolean(required=True)
    saleor_dashboard_url = graphene.String()
    seller_publication = graphene.String(required=True)
    allowed_warehouse_ids = graphene.List(graphene.NonNull(graphene.ID),required=True)


class CatalogOption(graphene.ObjectType):
    """A global type/warehouse reference without private operational fields."""
    id = graphene.ID(required=True)
    name = graphene.String(required=True)


class ReassignManagedProduct(graphene.Mutation):
    """Explicit platform-admin ownership transfer using a local UUID and revision."""
    class Arguments:
        id = graphene.UUID(required=True)
        store_id = graphene.Int(required=True)
        expected_revision = graphene.Int(required=True)
    Output = ManagementResult
    @staticmethod
    def mutate(root,info,id,store_id,expected_revision):
        """A seller cannot use this command to capture another store's product."""
        return run(services.reassign,request=info.context,product_id=id,store_id=store_id,expected_revision=expected_revision)


class AdminProduct(graphene.ObjectType):
    """Minimal privileged catalog identity, including unassigned and draft products."""
    id = graphene.ID(required=True)
    name = graphene.String(required=True)
    slug = graphene.String(required=True)
    description = graphene.String()


class AdminProductPage(graphene.ObjectType):
    """Keyset-compatible Saleor connection projected without private metadata."""
    products = graphene.List(graphene.NonNull(AdminProduct), required=True)
    end_cursor = graphene.String()
    has_next_page = graphene.Boolean(required=True)


class UploadManagedImage(graphene.Mutation):
    """Bounded image bytes; server paths and image source URLs are not accepted."""
    class Arguments:
        id = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        image_base64 = graphene.String(required=True)
        alt = graphene.String(default_value='')
    Output = ManagementResult
    @staticmethod
    def mutate(root,info,id,expected_revision,image_base64,alt=''):
        """Resolve product ownership before sending a multipart Saleor upload."""
        return run(services.upload_image,request=info.context,product_id=id,expected_revision=expected_revision,image_base64=image_base64,alt=alt)


class DeleteManagedImage(graphene.Mutation):
    """Delete an image only after verifying product-gallery membership."""
    class Arguments:
        id = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        media_id = graphene.ID(required=True)
    Output = ManagementResult
    @staticmethod
    def mutate(root,info,id,expected_revision,media_id):
        """Apply the same ownership, revision and publication guards as image upload."""
        return run(services.delete_image,request=info.context,product_id=id,expected_revision=expected_revision,media_id=media_id)


class ManagementQuery(graphene.ObjectType):
    """Private ownership registry, admin catalog and safe management guidance."""
    from .schema import ProductMedia
    managed_product_media = graphene.List(graphene.NonNull(ProductMedia),id=graphene.UUID(required=True),required=True)
    my_managed_products = graphene.List(graphene.NonNull(ManagedProductType), first=graphene.Int(), after_id=graphene.UUID(), required=True)

    @staticmethod
    def resolve_my_managed_products(root, info, first=None, after_id=None):
        """The seller workspace always means the caller's own store, including admins."""
        user = require_user(info.context)
        if user.role not in ('SELLER','ADMIN'):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        rows = ManagedProduct.objects.filter(store__owner=user)
        if after_id is not None:
            rows = rows.filter(id__gt=after_id)
        return rows.order_by('id')[:page_size(first)]

    managed_products = graphene.List(graphene.NonNull(ManagedProductType),first=graphene.Int(),after_id=graphene.UUID(),store_id=graphene.Int(),required=True)
    management_access = graphene.Field(ManagementAccess,required=True)
    admin_products = graphene.Field(AdminProductPage,first=graphene.Int(),after=graphene.String(),search=graphene.String())
    management_product_types = graphene.List(graphene.NonNull(CatalogOption),required=True)
    management_warehouses = graphene.List(graphene.NonNull(CatalogOption),required=True)
    @staticmethod
    def resolve_managed_product_media(root,info,id):
        """Allow owned draft galleries without exposing global privileged browsing."""
        return services.media_for(info.context,id)
    @staticmethod
    def resolve_managed_products(root,info,first=None,after_id=None,store_id=None):
        """Sellers cannot widen scope with a storeId supplied by the client."""
        user = require_user(info.context)
        rows = ManagedProduct.objects.all()
        if not services.platform_admin(user):
            if user.role != 'SELLER':
                raise DomainError(ErrorCode.AUTH_FORBIDDEN)
            rows = rows.filter(store__owner=user)
        if store_id is not None:
            rows = rows.filter(store_id=store_id)
        if after_id is not None:
            rows = rows.filter(id__gt=after_id)
        return rows.order_by('id')[:page_size(first)]
    @staticmethod
    def resolve_management_access(root,info):
        """Return caller-derived flags, never app credentials or automatic staff login."""
        user = require_user(info.context)
        admin = services.platform_admin(user)
        from urllib.parse import urlsplit
        dashboard = settings.SALEOR_DASHBOARD_URL if admin else None
        if dashboard and settings.NGROK_ENDPOINT and urlsplit(dashboard).hostname in ('localhost','127.0.0.1'):
            dashboard = None
        return {'can_manage_store':user.role=='SELLER' or admin,'can_manage_platform':admin,
                'saleor_dashboard_url':dashboard,
                'seller_publication':settings.POLICY['products']['seller_publication'],
                'allowed_warehouse_ids':[value.strip() for value in settings.POLICY['products']['warehouse_ids'].split(',') if value.strip()]}
    @staticmethod
    def resolve_admin_products(root,info,first=None,after=None,search=''):
        """Read all upstream products using the server integration token, without channel filtering."""
        services.require_admin(info.context)
        if search is None:
            search = ''
        if len(search)>settings.CATALOG_SEARCH_MAX_LENGTH:
            raise DomainError(ErrorCode.VALIDATION_INVALID,'search')
        data = admin_query('query($first:Int!,$after:String,$search:String){products(first:$first,after:$after,filter:{search:$search}){edges{node{id name slug description}} pageInfo{endCursor hasNextPage}}}',
                           {'first':page_size(first),'after':after,'search':search})
        try:
            page = data['products']
            return {'products':[edge['node'] for edge in page['edges']], 'end_cursor':page['pageInfo']['endCursor'],'has_next_page':page['pageInfo']['hasNextPage']}
        except (KeyError,TypeError):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None
    @staticmethod
    def resolve_management_product_types(root,info):
        """Return product type ID/name pairs for operator setup without exposing permissions."""
        user = require_user(info.context)
        if user.role != 'SELLER' and not services.platform_admin(user):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        page = admin_query('{productTypes(first:100){edges{node{id name}}}}',{})
        return [edge['node'] for edge in page['productTypes']['edges']]

    @staticmethod
    def resolve_management_warehouses(root,info):
        """Only admins see all options; sellers see configured warehouse identities."""
        user = require_user(info.context)
        admin = services.platform_admin(user)
        if user.role != 'SELLER' and not admin:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        allowed = [value.strip() for value in settings.POLICY['products']['warehouse_ids'].split(',') if value.strip()]
        if not admin and not allowed:
            return []
        data = admin_query('{warehouses(first:100){edges{node{id name}}}}',{})
        return [edge['node'] for edge in data['warehouses']['edges'] if admin or edge['node']['id'] in allowed]


class ManagementMutation(graphene.ObjectType):
    """Separate owner commands and platform admin commands."""
    upload_managed_image = UploadManagedImage.Field()
    delete_managed_image = DeleteManagedImage.Field()
    save_managed_product = SaveManagedProduct.Field()
    sync_managed_product = SyncManagedProduct.Field()
    delete_managed_product = DeleteManagedProduct.Field()
    set_managed_stock = SetManagedStock.Field()
    reassign_managed_product = ReassignManagedProduct.Field()
    admin_edit_product = AdminEditProduct.Field()
    admin_delete_product = AdminDeleteProduct.Field()
