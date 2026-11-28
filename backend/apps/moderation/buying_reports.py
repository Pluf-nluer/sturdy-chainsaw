# SPDX-License-Identifier: AGPL-3.0-only
"""Resolve buying messages for reports without granting access to an entire private inbox."""
from django.conf import settings
from apps.buying_requests.models import BuyingRequest, SellerProposal
from apps.buying_requests.services import text
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store


def resolve(user, kind, reference):
    """Run inside reporting's atomic actor lock; source locks follow post, store, proposal order.

    A public post contributes only its reference/revision. A private proposal
    contributes exactly one recipient-visible message after explicit consent was
    checked by the caller. Closing the post does not revoke its owner's existing
    access to active proposals; withdrawal does, and cannot be bypassed here.
    """
    if not settings.POLICY['buying_requests']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    if kind == 'BUYING_REQUEST':
        post = BuyingRequest.objects.select_for_update(of=('self',)).filter(
            pk=reference, status='OPEN', is_hidden=False, owner__is_active=True).first()
        if post is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
        if post.owner_id == user.pk:
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        return post.owner_id, dict(source_kind=kind, source_reference=str(post.pk), source_revision=post.revision), None
    if not settings.POLICY['moderation']['proposal_reports_enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    # Unauthorized IDs have the same response as absent IDs, including the sender.
    source = SellerProposal.objects.filter(pk=reference, request__owner=user).values('request_id', 'store_id').first()
    if source is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
    post = BuyingRequest.objects.select_for_update(of=('self',)).filter(pk=source['request_id'], owner=user).first()
    store = Store.objects.select_for_update(of=('self',)).filter(pk=source['store_id'], is_active=True,
        is_suspended=False, owner__is_active=True, owner__role='SELLER').first()
    proposal = SellerProposal.objects.select_for_update(of=('self',)).filter(
        pk=reference, request=post, store=store, status='ACTIVE', is_hidden=False).first() if post and store else None
    if proposal is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
    if store.owner_id == user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    body = text(proposal.body, 'proposalBody', settings.POLICY['buying_requests']['body_max_length'])
    context = dict(source_kind=kind, proposal_id=proposal.pk, request_id=post.pk,
                   source_revision=proposal.revision, body=body, sharing_consent=True)
    return store.owner_id, context, None
