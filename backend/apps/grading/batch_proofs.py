# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded immutable shipment proofs, private unless an operator explicitly clears owner access."""
import hashlib
from django.db import transaction
from django.db.models import Sum, Q
from django.urls import reverse
from apps.core.errors import DomainError, ErrorCode
from . import access
from . import batches, receipt_images, services as guide
from .models import BatchProof, BatchProofContent


def url(id):return reverse('grading-batch-proof',kwargs={'proof_id':id})


def project(proof):
    return dict(id=proof.pk,url=url(proof.pk),owner_visible=proof.owner_visible,size=proof.size,created_at=proof.created_at)


def upload(request,id,client_reference,expected_revision,image_base64,owner_visible=False):
    """Validate permission before decoding and recheck quota/state with the batch lock.

    owner_visible is an explicit operator decision after reviewing/redacting the
    document. Image normalization removes metadata, not visible personal data.
    """
    _,preview=batches.bound(request,id,staff=True)
    ref=batches.reference(client_reference)
    if type(owner_visible) is not bool:guide.invalid('owner_visible')
    if not preview.proofs.filter(client_reference=ref).exists():
        batches.check_revision(preview,expected_revision)
        if preview.status!='DRAFT':raise DomainError(ErrorCode.GRADING_BATCH_STATE)
    data=receipt_images.normalize(image_base64,policy=batches.config())
    digest=hashlib.sha256(data).hexdigest()
    with transaction.atomic():
        user,batch=batches.bound(request,id,staff=True,lock=True)
        proof=batch.proofs.filter(client_reference=ref).first()
        if proof:
            if (proof.digest,proof.owner_visible)!=(digest,owner_visible):raise DomainError(ErrorCode.CONFLICT,'clientReference')
            return project(proof),False
        batches.check_revision(batch,expected_revision)
        if batch.status!='DRAFT':raise DomainError(ErrorCode.GRADING_BATCH_STATE)
        if batch.members.filter(submission__owner=user).exists() and not access.fuzcake_operator(user,user.pk):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        p=batches.config()
        if batch.proofs.count()>=p['max_proofs'] or (batch.proofs.aggregate(total=Sum('size'))['total'] or 0)+len(data)>p['proof_total_max_bytes']:
            raise DomainError(ErrorCode.GRADING_BATCH_LIMIT)
        proof=BatchProof.objects.create(batch=batch,client_reference=ref,digest=digest,owner_visible=owner_visible,size=len(data),uploaded_by=user)
        BatchProofContent.objects.create(proof=proof,content=data)
        return project(proof),True


def serve(request,proof_id):
    """Recheck active membership and publication on GET/HEAD; pending/private proofs stay staff-only."""
    response=receipt_images.response
    if request.method not in ('GET','HEAD'):
        result=response(405);result['Allow']='GET, HEAD';return result
    if proof_id>9223372036854775807:return response(404,method=request.method)
    try:user=batches.actor(request)
    except DomainError:return response(404,method=request.method)
    scope=Q(proof__owner_visible=True,proof__dispatched_batches__members__submission__owner=user)
    if user.role=='ADMIN' and user.has_perm('grading.manage_grading_batches'):scope=Q()
    content=BatchProofContent.objects.filter(scope,proof_id=proof_id).values_list('content',flat=True).first()
    if content is None:return response(404,method=request.method)
    result=response(data=bytes(content),method=request.method);result['Content-Length']=str(len(content))
    return result
