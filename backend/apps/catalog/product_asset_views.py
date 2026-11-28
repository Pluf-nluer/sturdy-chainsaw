# SPDX-License-Identifier: AGPL-3.0-only
"""Product media HTTP boundaries with bounded upload and CSRF enforcement."""
import json
from django.http import JsonResponse
from django.http.multipartparser import MultiPartParserError
from django.core.exceptions import RequestDataTooBig, TooManyFieldsSent, TooManyFilesSent
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from apps.accounts.services import require_user
from apps.conversations.direct_views import BoundedUpload, failure, serve_file
from apps.core.errors import DomainError, ErrorCode
from . import product_assets as service


@csrf_exempt
@never_cache
@require_http_methods(['POST'])
def upload(request):
    try:
        require_user(request)
        request.upload_handlers = [BoundedUpload(request)]
        return upload_checked(request)
    except DomainError as error:
        return failure(error)
    except (MultiPartParserError, RequestDataTooBig, TooManyFieldsSent, TooManyFilesSent):
        return failure(DomainError(ErrorCode.VALIDATION_INVALID))


@csrf_protect
def upload_checked(request):
    fields = {'productId', 'expectedRevision', 'clientReference', 'alt'}
    values = request.POST
    if (request.upload_handlers[0].rejected or set(values) - {'csrfmiddlewaretoken'} != fields
            or any(len(values.getlist(key)) != 1 for key in fields)
            or set(request.FILES) != {'file'} or len(request.FILES.getlist('file')) != 1):
        raise DomainError(ErrorCode.VALIDATION_INVALID)
    try:
        revision = int(values['expectedRevision'])
    except ValueError:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision') from None
    asset, changed = service.change(request, values['productId'], revision, values['clientReference'],
                                    'UPLOAD', uploaded=request.FILES['file'], alt=values['alt'])
    return JsonResponse({'asset': asset, 'changed': changed})


@never_cache
@require_http_methods(['POST'])
@csrf_protect
def command(request):
    try:
        values = json.loads(request.body)
        required = {'productId', 'expectedRevision', 'clientReference', 'action', 'assetId', 'alt'}
        if not isinstance(values, dict) or set(values) != required:
            raise DomainError(ErrorCode.VALIDATION_INVALID)
        asset, changed = service.change(request, values['productId'], values['expectedRevision'],
                                        values['clientReference'], values['action'],
                                        asset_id=values['assetId'], alt=values['alt'])
        return JsonResponse({'asset': asset, 'changed': changed})
    except (ValueError, TypeError, RequestDataTooBig):
        return failure(DomainError(ErrorCode.VALIDATION_INVALID))
    except DomainError as error:
        return failure(error)


@never_cache
@require_http_methods(['GET', 'HEAD'])
def media(request, id):
    try:
        asset, file = service.open_media(request, id)
        return serve_file(request, asset, file)
    except DomainError as error:
        return failure(error)


@never_cache
@require_http_methods(['GET', 'POST'])
@csrf_protect
def closure(request, store_id):
    from apps.stores.closure import request_closure, project
    from apps.stores.models import StoreClosure, Store
    try:
        user = require_user(request)
        store = Store.objects.filter(pk=store_id).first()
        if store is None or (store.owner_id != user.pk and not (
            user.role == 'ADMIN' and user.has_perm('stores.close_store')
        )):
            raise DomainError(ErrorCode.NOT_FOUND)
        if request.method == 'GET':
            row = StoreClosure.objects.filter(store=store).first()
            return JsonResponse({'closure': project(row) if row else None})
        values = json.loads(request.body)
        if not isinstance(values, dict) or set(values) != {'expectedRevision', 'clientReference', 'reason', 'confirmed'}:
            raise DomainError(ErrorCode.VALIDATION_INVALID)
        result = request_closure(request, store_id, values['expectedRevision'], values['clientReference'],
                                  values['reason'], values['confirmed'])
        return JsonResponse({'closure': result})
    except (ValueError, TypeError, RequestDataTooBig):
        return failure(DomainError(ErrorCode.VALIDATION_INVALID))
    except DomainError as error:
        return failure(error)
