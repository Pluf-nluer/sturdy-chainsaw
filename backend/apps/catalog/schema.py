# SPDX-License-Identifier: AGPL-3.0-only
"""Anonymous Saleor catalog adapter; never use a privileged app token for browsing."""
import json
import socket
from decimal import Decimal, InvalidOperation
from urllib.error import URLError, HTTPError
from urllib.request import Request, build_opener
from http.client import IncompleteRead
from .admin_client import NoRedirect
import graphene
from django.conf import settings
from apps.core.errors import DomainError, ErrorCode

# Checkout capabilities and contact data must never be forwarded to a redirect.
urlopen = build_opener(NoRedirect()).open


PRODUCT_FIELDS = '''id name slug description category { id name slug }
    media { id url alt } thumbnail { url alt } pricing { priceRange { start { gross { amount currency } }
    stop { gross { amount currency } } } } variants { id name sku quantityAvailable }'''


class Money(graphene.ObjectType):
    """Exact decimal amount and ISO currency from Saleor."""

    amount = graphene.Decimal(required=True)
    currency = graphene.String(required=True)

    @staticmethod
    def resolve_amount(root, info):
        """Accept native numeric JSON or decimal strings without float arithmetic."""
        raw = root.get('amount') if isinstance(root, dict) else getattr(root, 'amount', None)
        try:
            if isinstance(raw, bool) or raw is None:
                raise ValueError('Invalid amount')
            value = Decimal(str(raw))
            if not value.is_finite():
                raise ValueError('Invalid amount')
            return value
        except (InvalidOperation, ValueError):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None


class Category(graphene.ObjectType):
    """Optional Saleor category reference."""

    id = graphene.ID(required=True)
    name = graphene.String(required=True)
    slug = graphene.String(required=True)


class Variant(graphene.ObjectType):
    """Public variant identity; stock changes remain Saleor's responsibility."""

    id = graphene.ID(required=True)
    name = graphene.String(required=True)
    sku = graphene.String()


class ProductMedia(graphene.ObjectType):
    """Public product gallery entry, with optional accessibility text."""

    id = graphene.ID(required=True)
    url = graphene.String(required=True)
    alt = graphene.String()
    content_type = graphene.String()


class ProductSeller(graphene.ObjectType):
    """Public seller identity only; no email, phone or private account state."""
    display_name = graphene.String(required=True)
    username = graphene.String(required=True)


class ProductStore(graphene.ObjectType):
    """Authoritative active storefront attached to a published managed product."""
    id = graphene.ID(required=True)
    name = graphene.String(required=True)
    slug = graphene.String(required=True)
    description = graphene.String(required=True)
    seller = graphene.Field(ProductSeller, required=True)


AvailabilityStatus = graphene.Enum("AvailabilityStatus", [(value,value) for value in ("IN_STOCK","LOW_STOCK","OUT_OF_STOCK")])


class Product(graphene.ObjectType):
    """Published channel product with optional image, category and price range."""

    id = graphene.ID(required=True)
    name = graphene.String(required=True)
    slug = graphene.String(required=True)
    description = graphene.String()
    category = graphene.Field(Category)
    media = graphene.List(graphene.NonNull(ProductMedia))
    thumbnail_url = graphene.String()
    thumbnail_alt = graphene.String()
    price_from = graphene.Field(Money)
    price_to = graphene.Field(Money)
    variants = graphene.List(graphene.NonNull(Variant))
    availability = graphene.Field(AvailabilityStatus)
    store = graphene.Field(ProductStore)

    @staticmethod
    def resolve_availability(root, info):
        """Expose only a status from anonymous channel availability, never numeric stock."""
        from .models import ManagedProduct
        values = root.get('_available_quantities') if isinstance(root, dict) else None
        if not values or any(type(value) is not int or value < 0 for value in values):
            return None
        threshold = settings.EXPERIENCE['DEFAULT_LOW_STOCK_THRESHOLD']
        saved = ManagedProduct.objects.filter(saleor_id=root['id']).values_list('low_stock_threshold', flat=True).first()
        if saved is not None:
            threshold = saved
        quantity = sum(values)
        return 'OUT_OF_STOCK' if quantity == 0 else 'LOW_STOCK' if quantity <= threshold else 'IN_STOCK'

    @staticmethod
    def resolve_store(root, info):
        from .models import ManagedProduct
        product_id = root.get('id') if isinstance(root, dict) else root.id
        row = ManagedProduct.objects.select_related('store__owner').filter(
            saleor_id=product_id, sync_status='READY', desired_published=True,
            store__is_active=True, store__is_suspended=False, store__owner__is_active=True).first()
        if row is None:
            return None
        store = row.store
        return dict(id=store.pk, name=store.name, slug=store.slug, description=store.description,
                    seller=dict(display_name=store.owner.display_name or store.owner.username,
                                username=store.owner.username))


class ProductEdge(graphene.ObjectType):
    """Opaque Saleor cursor and normalized product."""

    cursor = graphene.String(required=True)
    node = graphene.Field(Product, required=True)


class ProductPage(graphene.ObjectType):
    """Cursor pagination without relying on expensive total counts."""

    edges = graphene.List(graphene.NonNull(ProductEdge), required=True)
    has_next_page = graphene.Boolean(required=True)
    total_count = graphene.Int()
    end_cursor = graphene.String()


class ProductOrder(graphene.Enum):
    """Allowlisted native channel sorting; no invented popularity ranking."""

    NAME_ASC = 'ASC'
    NAME_DESC = 'DESC'
    PRICE_ASC = 'PRICE_ASC'
    PRICE_DESC = 'PRICE_DESC'
    RECENTLY_PUBLISHED = 'RECENTLY_PUBLISHED'


ProductStockFilter = graphene.Enum('ProductStockFilter', [('IN_STOCK','IN_STOCK'),('OUT_OF_STOCK','OUT_OF_STOCK')])


def search_price(value, field):
    """Bound a search amount before formatting it for Saleor's Decimal input."""
    if value is None:
        return None
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount.adjusted() >= settings.CATALOG_SEARCH_PRICE_DIGITS - settings.CATALOG_SEARCH_PRICE_DECIMALS or amount.as_tuple().exponent < -settings.CATALOG_SEARCH_PRICE_DECIMALS:
            raise ValueError()
        return format(amount, 'f')
    except (InvalidOperation, ValueError, TypeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field,
                          'Enter a non-negative price within this collection’s supported limits.') from None


def saleor_query(query, variables):
    """Run a fixed public operation with bounded network time and response bytes."""
    request = Request(settings.SALEOR_API_URL,
                      data=json.dumps({'query': query, 'variables': variables}).encode(),
                      headers={'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=settings.SALEOR_TIMEOUT_SECONDS) as response:
            raw = response.read(settings.SALEOR_RESPONSE_MAX_BYTES + 1)
        if len(raw) > settings.SALEOR_RESPONSE_MAX_BYTES:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        body = json.loads(raw, parse_float=Decimal)
        if not isinstance(body, dict) or body.get('errors') or not isinstance(body.get('data'), dict):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        return body['data']
    except HTTPError as error:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error
    except (URLError, socket.timeout, TimeoutError, ConnectionError, OSError, IncompleteRead) as error:
        raise DomainError(ErrorCode.UPSTREAM_NETWORK) from error
    except (ValueError, UnicodeError) as error:
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error


def normalize_product(product):
    """Project Saleor fields without exposing privileged or internal properties."""
    from .models import ManagedProduct
    from .product_assets import gallery
    from apps.commerce.availability import allowed
    owned = ManagedProduct.objects.select_related('store__owner').filter(saleor_id=product.get('id')).first()
    local_media = gallery(owned) if owned and allowed(owned) else []
    price_range = (product.get('pricing') or {}).get('priceRange') or {}
    thumbnail = product.get('thumbnail') or {}
    variants = product.get('variants')
    if variants is not None and (not isinstance(variants,list) or any(not isinstance(row,dict) for row in variants)):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return {**{key: product.get(key) for key in ('id', 'name', 'slug', 'description', 'category', 'media')},
            'media': (product.get('media') or []) + local_media,
            'variants': None if variants is None else [{key:row.get(key) for key in ('id','name','sku')} for row in variants],
            '_available_quantities': None if variants is None else [row.get('quantityAvailable') for row in variants],
            'thumbnail_url': thumbnail.get('url'), 'thumbnail_alt': thumbnail.get('alt'),
            'price_from': (price_range.get('start') or {}).get('gross'),
            'price_to': (price_range.get('stop') or {}).get('gross')}


class CatalogQuery(graphene.ObjectType):
    """Published products only; clients cannot supply channel or permissions."""

    products = graphene.Field(ProductPage, first=graphene.Int(), after=graphene.String(),
                              search=graphene.String(), category_id=graphene.ID(),
                              minimum_price=graphene.Decimal(), maximum_price=graphene.Decimal(), stock=ProductStockFilter(),
                              order=ProductOrder(default_value=ProductOrder.NAME_ASC), include_total=graphene.Boolean(default_value=False), required=True)
    product = graphene.Field(Product, id=graphene.ID(required=True))
    catalog_search_currency = graphene.String()

    @staticmethod
    def resolve_catalog_search_currency(root, info):
        """Read only public price currency; never use staff-only channel fields.

        A bounded sample without a quoted price gives null, not an assumed VND.
        This read neither records activity nor depends on a customer session.
        """
        data = saleor_query('query($channel:String!,$first:Int!){products(channel:$channel,first:$first){edges{node{pricing{priceRange{start{gross{currency}}}}}}}}',
                            {'channel':settings.SALEOR_CHANNEL,'first':page_size(None)})
        try:
            values = set()
            for edge in data['products']['edges']:
                start = ((edge['node'].get('pricing') or {}).get('priceRange') or {}).get('start')
                if start:
                    currency = start['gross']['currency']
                    if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha() or not currency.isupper():
                        raise ValueError()
                    values.add(currency)
            if len(values)>1:raise ValueError()
            return next(iter(values),None)
        except (KeyError,TypeError,ValueError):
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from None

    @staticmethod
    def resolve_products(root, info, first=None, after=None, search=None, category_id=None,
                         order=ProductOrder.NAME_ASC, include_total=False, minimum_price=None, maximum_price=None, stock=None):
        """Read a bounded page with optional search, category and name ordering."""
        first = settings.POLICY['catalog']['default_page_size'] if first is None else first
        if not 1 <= first <= settings.POLICY['catalog']['max_page_size']:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
        if search is not None and len(search) > settings.CATALOG_SEARCH_MAX_LENGTH:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
        if order is None:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'order', 'Choose a supported sort option.')
        lower = search_price(minimum_price, 'minimumPrice')
        upper = search_price(maximum_price, 'maximumPrice')
        if lower is not None and upper is not None and Decimal(lower)>Decimal(upper):
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'maximumPrice', 'The maximum price must be at least the minimum price.')
        filters = {}
        if category_id:
            filters['category'] = {'eq':category_id}
        if lower is not None or upper is not None:
            filters['minimalPrice'] = {'range':{key:value for key,value in [('gte',lower),('lte',upper)] if value is not None}}
        if stock is not None:filters['stockAvailability'] = stock.value
        sorting = {'ASC':('NAME','ASC'),'DESC':('NAME','DESC'), 'PRICE_ASC':('MINIMAL_PRICE','ASC'),
                   'PRICE_DESC':('MINIMAL_PRICE','DESC'),'RECENTLY_PUBLISHED':('PUBLISHED_AT','DESC')}[order.value]
        data = saleor_query('''query($channel:String!,$first:Int!,$after:String,$search:String,$where:ProductWhereInput,$sort:ProductOrder) {
            products(channel:$channel,first:$first,after:$after,search:$search,where:$where,sortBy:$sort) {
                ''' + ('totalCount ' if include_total else '') + ''' pageInfo { hasNextPage endCursor } edges { cursor node { ''' + PRODUCT_FIELDS + ' } } } }',
                            {'channel':settings.SALEOR_CHANNEL, 'first':first, 'after':after,
                             'search':search or None,'where':filters, 'sort':{'field':sorting[0], 'direction':sorting[1]}})
        try:
            page = data['products']
            return dict(edges=[dict(cursor=edge['cursor'],node=normalize_product(edge['node'])) for edge in page['edges']],
                        has_next_page=page['pageInfo']['hasNextPage'], total_count=page.get('totalCount'), end_cursor=page['pageInfo']['endCursor'])
        except (TypeError, KeyError) as error:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error

    @staticmethod
    def resolve_product(root, info, id):
        """Return a channel-visible product or null when absent/unpublished."""
        data = saleor_query('query($id:ID!,$channel:String!) { product(id:$id,channel:$channel) { '+PRODUCT_FIELDS+' } }',
                            {'id':id,'channel':settings.SALEOR_CHANNEL})
        if 'product' not in data:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        return normalize_product(data['product']) if data['product'] else None


def page_size(first):
    """Validate optional page size against the shared environment policy."""
    value = settings.POLICY['catalog']['default_page_size'] if first is None else first
    if not 1 <= value <= settings.POLICY['catalog']['max_page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    return value


class CategoryEdge(graphene.ObjectType):
    """Opaque category cursor and public identity."""

    cursor = graphene.String(required=True)
    node = graphene.Field(Category, required=True)


class CategoryPage(graphene.ObjectType):
    """Bounded category connection; root and child levels are fetched explicitly."""

    edges = graphene.List(graphene.NonNull(CategoryEdge), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_cursor = graphene.String()


class CategoryQuery(graphene.ObjectType):
    """Public category navigation, with Saleor as the sole hierarchy source."""

    categories = graphene.Field(CategoryPage, first=graphene.Int(), after=graphene.String(),
                                parent_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_categories(root, info, first=None, after=None, parent_id=None):
        """Omit parentId for roots; supply it for direct children. Missing parent fails."""
        variables = {'first': page_size(first), 'after': after}
        connection = 'pageInfo { hasNextPage endCursor } edges { cursor node { id name slug } }'
        if parent_id is None:
            query = 'query($first:Int!,$after:String){categories(first:$first,after:$after,level:0){' + connection + '}}'
        else:
            variables['id'] = parent_id
            query = 'query($id:ID!,$first:Int!,$after:String){category(id:$id){children(first:$first,after:$after){' + connection + '}}}'
        data = saleor_query(query, variables)
        try:
            if parent_id is not None and data['category'] is None:
                raise DomainError(ErrorCode.NOT_FOUND, 'parentId')
            page = data['categories'] if parent_id is None else data['category']['children']
            return {'edges': page['edges'], 'has_next_page': page['pageInfo']['hasNextPage'],
                    'end_cursor': page['pageInfo']['endCursor']}
        except (KeyError, TypeError) as error:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error
