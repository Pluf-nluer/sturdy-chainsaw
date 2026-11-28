# SPDX-License-Identifier: AGPL-3.0-only
"""Public policy reads never record consent; private acceptance uses the session."""
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.core.errors import DomainError, ErrorCode
from . import services as service
from .models import DocumentVersion


def failure(error):
    status = {ErrorCode.AUTH_REQUIRED:401,ErrorCode.AUTH_FORBIDDEN:403,ErrorCode.NOT_FOUND:404}.get(error.code,503)
    return JsonResponse({'message':error.message,'error':error.as_dict()},status=status)


@never_cache
@require_GET
def policies(request, slug=None, version=None):
    try:
        if slug is None:
            publication, view, revision = service.current()
            from django.conf import settings
            return JsonResponse({**view,'revision':revision,'platformName':settings.EXPERIENCE['PLATFORM_NAME']})
        if version is None:
            publication, view, revision = service.current()
            row = next((d for d in view['documents'] if d['slug']==slug),None)
        else:
            record = DocumentVersion.objects.filter(scope=service.current_scope(),slug=slug,version=version,publications__scope=service.current_scope()).distinct().first()
            row = service.document_view(record) if record else None
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND,message='This policy could not be found. Open the policy library to choose a document.')
        return JsonResponse({'document':row})
    except DomainError as error:
        return failure(error)


@never_cache
@require_GET
def my_acceptance(request):
    try:
        response = JsonResponse(service.own_acceptance(request))
        response['Cache-Control'] = 'private, no-store'
        return response
    except DomainError as error:
        return failure(error)
