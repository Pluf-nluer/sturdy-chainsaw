# SPDX-License-Identifier: AGPL-3.0-only
"""Observe a grading draft's anonymous visibility without publishing or mutating Saleor."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.schema import saleor_query
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from . import access, journey as j, batches
from .models import GradingListingRequest, GradeSubmitJourney as Journey, GradeSubmitCommand as Command, GradeSubmitEvent as Event

PUBLICATION = 'query GradeSubmitPublication($id:ID!,$channel:String!){product(id:$id,channel:$channel){id}}'


def observe(request, listing_id, client_reference, expected_product_revision, operations_confirmed):
    """Read anonymous native visibility, then recheck source revisions before recording the observation."""
    user=j.actor(request,True,True)
    if not settings.POLICY['grading_listings']['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if operations_confirmed is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED)
    nonce=batches.reference(client_reference);id=batches.reference(listing_id)
    if type(expected_product_revision) is not int or expected_product_revision<1:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedProductRevision')
    candidate=GradingListingRequest.objects.select_related('product','submission').filter(pk=id,status='APPROVED',product__isnull=False).first()
    if candidate is None:raise DomainError(ErrorCode.NOT_FOUND,'listingId')
    if access.self_forbidden(user,candidate.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    hashed=j.fingerprint(['PUBLICATION',str(id),expected_product_revision])
    old=Command.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return dict(command_id=old.pk,recorded=False,affected=old.affected)
    product=candidate.product
    if product.revision!=expected_product_revision:raise DomainError(ErrorCode.CONFLICT,'expectedProductRevision')
    if not product.saleor_id:raise DomainError(ErrorCode.GRADING_JOURNEY_SOURCE)
    data=saleor_query(PUBLICATION,{'id':product.saleor_id,'channel':settings.SALEOR_CHANNEL})
    if not isinstance(data,dict) or 'product' not in data:raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    node=data['product']
    if node is not None and (not isinstance(node,dict) or node.get('id')!=product.saleor_id):raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    observed=timezone.now()
    with transaction.atomic():
        list(User.objects.select_for_update().filter(pk__in={user.pk,candidate.owner_id}).order_by('pk'))
        user=j.actor(request,True,True)
        if access.self_forbidden(user,candidate.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        source,targets=j.roots('SUBMISSION',candidate.submission_id)
        j.locked_sources(source,targets)
        current=GradingListingRequest.objects.select_for_update().get(pk=id)
        product=ManagedProduct.objects.select_for_update().get(pk=current.product_id)
        if current.status!='APPROVED' or current.product_id!=candidate.product_id or product.revision!=expected_product_revision or product.saleor_id!=candidate.product.saleor_id:
            raise DomainError(ErrorCode.CONFLICT,'expectedProductRevision')
        journey=Journey.objects.select_for_update().filter(submission=current.submission).first()
        ref=next((card['declared_reference'] for receipt in current.submission.receipts.order_by('-submission_revision')[:1]
                  for card in receipt.payload['cards'] if card['reference']==current.card_snapshot['reference']),None)
        if journey is None or ref is None or journey.cards.get(ref) not in ('LISTING_HANDOFF','JOURNEY_COMPLETED'):
            raise DomainError(ErrorCode.GRADING_JOURNEY_STATE)
        old=Command.objects.filter(actor=user,client_reference=nonce).first()
        if old:
            if old.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
            return dict(command_id=old.pk,recorded=False,affected=old.affected)
        if journey.events.count()>=j.config()['max_events']:raise DomainError(ErrorCode.GRADING_JOURNEY_LIMIT)
        command=Command.objects.create(actor=user,client_reference=nonce,digest=hashed,operation='PUBLICATION_OBSERVED',capacity='OPERATOR',
            scope_kind='SUBMISSION',scope_id=current.submission_id,affected=[current.submission_id])
        before=dict(cards=journey.cards,checks=journey.checks)
        journey.revision+=1;journey.save(update_fields=['revision','updated_at'])
        event=Event.objects.create(journey=journey,command=command,revision=journey.revision,kind='PUBLICATION_OBSERVED',milestone='LISTING_HANDOFF',
            card_references=[ref],before=before,after=before,source={ref:dict(listingId=str(current.pk),productId=str(product.pk),productRevision=product.revision,publiclyVisible=node is not None)},
            occurred_at=observed,public_message='Anonymous catalog visibility was observed; this observation does not publish a product.',evidence_reference=None,private_expires_at=j.private_expiry())
        from apps.notifications.grading_events import recorded
        recorded(event,current.submission)
        return dict(command_id=command.pk,recorded=True,affected=command.affected)
