# SPDX-License-Identifier: AGPL-3.0-only
"""Session-owned block controls without arbitrary user selectors or peer visibility."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import blocking


class CommentBlock(graphene.ObjectType):
    id = graphene.ID(required=True)
    source_comment_id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    author_label = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)
    withdrawn_at = graphene.DateTime()
    expires_at = graphene.DateTime()
    scope = graphene.String(required=True)
    is_account_suspension = graphene.Boolean(required=True)


class CommentBlockPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(CommentBlock), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class CommentBlockingQuery(graphene.ObjectType):
    my_product_comment_blocks = graphene.Field(CommentBlockPage, before_id=graphene.ID(),
        include_withdrawn=graphene.Boolean(default_value=False), required=True)

    @staticmethod
    def resolve_my_product_comment_blocks(root, info, **values):
        return blocking.listing(info.context, **values)


class CommentBlockOperation(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    block = graphene.Field(CommentBlock)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def execute(fn, **values):
    try:
        row, changed = fn(**values)
        return CommentBlockOperation(ok=True, changed=changed, block=row, errors=[])
    except DomainError as error:
        return CommentBlockOperation(ok=False, changed=False, errors=[error.as_dict()])


class BlockAuthor(graphene.Mutation):
    class Arguments:
        comment_id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
    Output = CommentBlockOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(blocking.block, info=info, **values)


class UnblockAuthor(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = CommentBlockOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(blocking.withdraw, request=info.context, **values)


class CommentBlockingMutation(graphene.ObjectType):
    block_product_comment_author = BlockAuthor.Field()
    unblock_product_comment_author = UnblockAuthor.Field()
