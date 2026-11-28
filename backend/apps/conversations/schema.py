# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit public, owner and moderator contracts for product discussion."""
from datetime import timedelta
import graphene
from django.conf import settings
from django.utils import timezone
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError, ErrorCode
from . import services, blocking
from .models import ProductComment, CommentModerationEvent


class ProductCommentType(graphene.ObjectType):
    id = graphene.ID(required=True)
    product_id = graphene.ID(required=True)
    parent_id = graphene.ID()
    body = graphene.String()
    author_label = graphene.String(required=True)
    seller_reply = graphene.Boolean(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class ProductCommentPage(graphene.ObjectType):
    comments = graphene.List(graphene.NonNull(ProductCommentType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class ModerationEventType(graphene.ObjectType):
    id = graphene.ID(required=True)
    actor_id = graphene.ID(required=True)
    previous_status = graphene.String(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    reason = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)


class ModerationHistoryPage(graphene.ObjectType):
    events = graphene.List(graphene.NonNull(ModerationEventType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


def projected_page(rows, first, direction='before', cursor=None):
    batch, more = services.page(rows.select_related('author', 'product'), first, direction, cursor)
    return dict(comments=[services.project(row) for row in batch], has_next_page=more,
                end_id=batch[-1].pk if batch else None)


class CommentQuery(graphene.ObjectType):
    product_comments = graphene.Field(ProductCommentPage, product_id=graphene.ID(required=True), parent_id=graphene.ID(),
                                     first=graphene.Int(), after_id=graphene.ID(), required=True)
    my_product_comments = graphene.Field(ProductCommentPage, first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_product_comments = graphene.Field(ProductCommentPage, first=graphene.Int(), before_id=graphene.ID(),
                                           status=graphene.String(), product_id=graphene.ID(), required=True)
    product_comment_history = graphene.Field(ModerationHistoryPage, comment_id=graphene.ID(required=True),
                                            first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_product_comments(root, info, product_id, parent_id=None, first=None, after_id=None):
        services.enabled()
        # Validate pagination before issuing an upstream request.
        from apps.catalog.schema import page_size
        page_size(first)
        if after_id is not None:
            services.identity(after_id, 'afterId')
        if parent_id is not None:
            parent_id = services.identity(parent_id, 'parentId')
        product = services.visible_product(info, product_id)
        if parent_id is not None:
            parent = services.public_root(product, parent_id)
            if not blocking.visible_to(info.context, ProductComment.objects.filter(pk=parent.pk)).exists():
                raise DomainError(ErrorCode.NOT_FOUND, 'parentId')
        rows = ProductComment.objects.filter(product=product, parent_id=parent_id, status='PUBLISHED', author__is_active=True)
        return projected_page(blocking.visible_to(info.context, rows), first, 'after', after_id)

    @staticmethod
    def resolve_my_product_comments(root, info, first=None, before_id=None):
        actor = services.current_user(info.context)
        return projected_page(ProductComment.objects.filter(author=actor), first, cursor=before_id)

    @staticmethod
    def resolve_admin_product_comments(root, info, first=None, before_id=None, status=None, product_id=None):
        services.moderator(info.context)
        rows = ProductComment.objects.all()
        if status is not None:
            if status not in ProductComment.Status.values:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
            rows = rows.filter(status=status)
        if product_id is not None:
            rows = rows.filter(product__saleor_id=services.product_reference(product_id))
        return projected_page(rows, first, cursor=before_id)

    @staticmethod
    def resolve_product_comment_history(root, info, comment_id, first=None, before_id=None):
        services.moderator(info.context)
        if not ProductComment.objects.filter(pk=services.identity(comment_id, 'commentId')).exists():
            raise DomainError(ErrorCode.NOT_FOUND, 'commentId')
        cutoff = timezone.now() - timedelta(days=settings.POLICY['comments']['audit_retention_days'])
        rows = CommentModerationEvent.objects.filter(comment_id=comment_id, created_at__gte=cutoff)
        batch, more = services.page(rows, first, cursor=before_id)
        return dict(events=batch, has_next_page=more, end_id=batch[-1].pk if batch else None)


class CommentResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    comment = graphene.Field(ProductCommentType)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(operation, **values):
    try:
        row, changed = operation(**values)
        return CommentResult(ok=True, changed=changed, comment=services.project(row), errors=[])
    except DomainError as error:
        return CommentResult(ok=False, changed=False, errors=[error.as_dict()])


class PostProductComment(graphene.Mutation):
    """Omit parentId for a root; only the product's seller can supply a parentId."""
    class Arguments:
        product_id = graphene.ID(required=True)
        body = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
        parent_id = graphene.ID()
    Output = CommentResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.post, info=info, **values)


class DeleteMyProductComment(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = CommentResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.remove, request=info.context, **values)


class ModerateProductComment(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
        status = graphene.String(required=True)
        reason = graphene.String(required=True)
    Output = CommentResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.moderate, info=info, **values)


class CommentMutation(graphene.ObjectType):
    post_product_comment = PostProductComment.Field()
    delete_my_product_comment = DeleteMyProductComment.Field()
    moderate_product_comment = ModerateProductComment.Field()
