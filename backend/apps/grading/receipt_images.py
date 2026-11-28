# SPDX-License-Identifier: AGPL-3.0-only
"""Small private JPEG evidence, with no external fetch or static-file bypass."""
import base64
import binascii
import hashlib
import io
import uuid
import warnings
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.urls import reverse
from PIL import Image, ImageOps, UnidentifiedImageError
from apps.core.errors import DomainError, ErrorCode
from . import services as guide
from .models import IntakeImage, IntakeImageContent

KINDS = ('PACKAGE','LABEL','PACKING_LIST','FRONT','BACK')


def image_url(id):
    return reverse('grading-intake-image',kwargs={'image_id':id})


def project(image):
    return dict(id=image.pk,kind=image.kind,card_reference=image.card_reference,url=image_url(image.pk),
                size=image.size,created_at=image.created_at)


def normalize(value,policy=None):
    """Decode bounded JPEG/PNG, orient, strip metadata and return normalized JPEG bytes."""
    p=settings.POLICY['grading_receipts'] if policy is None else policy
    limit=p['image_input_max_bytes']
    if not isinstance(value,str) or len(value)>((limit+2)//3)*4:
        guide.invalid('image_base64')
    try:
        raw=base64.b64decode(value,validate=True)
        if not raw or len(raw)>limit:raise ValueError('Invalid image length')
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in ('JPEG','PNG') or getattr(source,'n_frames',1)!=1 or source.width*source.height>p['image_max_pixels']:
                    raise ValueError('Unsupported image')
                source.load()
                oriented=ImageOps.exif_transpose(source)
                oriented.thumbnail((p['image_max_side'],p['image_max_side']),Image.Resampling.LANCZOS)
                rgba=oriented.convert('RGBA'); clean=Image.new('RGB',rgba.size,'white')
                clean.paste(rgba,mask=rgba.getchannel('A'))
                out=io.BytesIO();clean.save(out,format='JPEG',quality=90,optimize=True)
                result=out.getvalue()
                if len(result)>p['image_max_bytes']:raise ValueError('Output too large')
                return result
    except (ValueError,binascii.Error,OSError,SyntaxError,UnidentifiedImageError,Image.DecompressionBombError,Image.DecompressionBombWarning):
        guide.invalid('image_base64')


def upload(request,id,client_reference,expected_revision,kind,image_base64,card_reference=''):
    """Authenticate before decode, then recheck state/revision/quota under the submission lock."""
    from . import receipts
    _,preview=receipts.bound(request,id,staff=True)
    if kind not in KINDS:guide.invalid('kind')
    card_reference=receipts.intake.text(card_reference,'card_reference',64,empty=kind not in ('FRONT','BACK'))
    if kind not in ('FRONT','BACK') and card_reference:guide.invalid('card_reference')
    try:reference=uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):guide.invalid('client_reference')
    # A repeated committed upload may be reconciled even after owner confirmation.
    if not IntakeImage.objects.filter(submission=preview,client_reference=reference).exists():
        receipts.intake.revision(preview,expected_revision)
        receipts.writable(preview)
    data=normalize(image_base64);digest=hashlib.sha256(data).hexdigest()
    with transaction.atomic():
        user,row=receipts.bound(request,id,staff=True,lock=True)
        existing=IntakeImage.objects.filter(submission=row,client_reference=reference).first()
        if existing:
            if (existing.digest,existing.kind,existing.card_reference)!=(digest,kind,card_reference):
                raise DomainError(ErrorCode.CONFLICT,'clientReference')
            return project(existing),False
        receipts.intake.revision(row,expected_revision);receipts.writable(row)
        p=receipts.config();images=IntakeImage.objects.filter(submission=row)
        if images.count()>=p['max_images'] or (images.aggregate(total=Sum('size'))['total'] or 0)+len(data)>p['submission_max_bytes']:
            raise DomainError(ErrorCode.GRADING_RECEIPT_LIMIT)
        image=IntakeImage.objects.create(submission=row,client_reference=reference,kind=kind,card_reference=card_reference,
            digest=digest,size=len(data),uploaded_by=user)
        IntakeImageContent.objects.create(image=image,content=data)
        return project(image),True


def response(status=200,data=b'',method='GET'):
    result=HttpResponse(data if method!='HEAD' else b'',status=status,content_type='image/jpeg')
    result['Cache-Control']='private, no-store';result['X-Content-Type-Options']='nosniff'
    result['Content-Security-Policy']="default-src 'none'; sandbox"
    return result


def serve(request,image_id):
    """GET/HEAD rechecks owner attachment or warehouse permission; draft evidence stays staff-only."""
    from . import receipts
    if request.method not in ('GET','HEAD'):
        result=response(405);result['Allow']='GET, HEAD';return result
    if image_id>9223372036854775807:return response(404,method=request.method)
    try:
        user=receipts.intake.actor(request)
        receipts.gate()
    except DomainError:return response(404,method=request.method)
    from django.db.models import Q
    # One SQL snapshot binds image access and immutable bytes, including pending drafts.
    scope=Q(image__submission__owner=user,image__receipts__isnull=False)
    if user.role=='ADMIN' and user.has_perm('grading.receive_grading_cards'):
        scope=Q()
    content=IntakeImageContent.objects.filter(scope,image_id=image_id).values_list('content',flat=True).first()
    if content is None:return response(404,method=request.method)
    result=response(data=bytes(content),method=request.method)
    result['Content-Length']=str(len(content))
    return result
