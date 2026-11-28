# SPDX-License-Identifier: AGPL-3.0-only
"""Curated highlights from a native Saleor collection, using anonymous visibility."""
import graphene
from django.conf import settings
from apps.core.errors import DomainError, ErrorCode
from .schema import ProductPage, PRODUCT_FIELDS, normalize_product, page_size, saleor_query

FEATURED_QUERY = '''query($slug:String!,$channel:String!,$first:Int!,$after:String){
 collection(slug:$slug,channel:$channel){products(first:$first,after:$after,sortBy:{field:NAME,direction:ASC}){
 pageInfo{hasNextPage endCursor} edges{cursor node{''' + PRODUCT_FIELDS + '''}}}}}'''


class FeaturedQuery(graphene.ObjectType):
    featured_products = graphene.Field(ProductPage, first=graphene.Int(), after=graphene.String(), required=True)

    @staticmethod
    def resolve_featured_products(root, info, first=None, after=None):
        """Return published, channel-visible collection products; absent means empty.

        This is editorial curation, independent of user activity or behavioral
        ranking. Clients cannot choose the collection, channel or credentials.
        """
        if not settings.POLICY['catalog']['featured_enabled']:
            raise DomainError(ErrorCode.FEATURE_DISABLED)
        size = page_size(first)
        if after is not None and len(after) > 512:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'after')
        data = saleor_query(FEATURED_QUERY, dict(slug=settings.POLICY['catalog']['featured_collection_slug'],
                                              channel=settings.SALEOR_CHANNEL, first=size, after=after))
        try:
            collection = data['collection']
            if collection is None:
                return dict(edges=[], has_next_page=False, end_cursor=None)
            page = collection['products']
            return dict(edges=[dict(cursor=edge['cursor'], node=normalize_product(edge['node'])) for edge in page['edges']],
                        has_next_page=page['pageInfo']['hasNextPage'], end_cursor=page['pageInfo']['endCursor'])
        except (KeyError, TypeError) as error:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE) from error
