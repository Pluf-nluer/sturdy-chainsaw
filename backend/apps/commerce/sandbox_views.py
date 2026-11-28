# SPDX-License-Identifier: AGPL-3.0-only
"""Signed VNPAY sandbox callbacks; a browser return never commits a payment result."""
import logging
from django.http import JsonResponse
from django.db import DatabaseError
from django.views.decorators.http import require_GET
from apps.core.errors import DomainError
from . import sandbox_payments as sandbox

logger=logging.getLogger(__name__)


def json_response(data,status=200):
    response=JsonResponse(data,status=status)
    response['Cache-Control']='no-store'
    response['Referrer-Policy']='no-referrer'
    return response


@require_GET
def ipn(request):
    """Authenticate using a constant-time MAC, not browser session or caller-provided forwarding headers."""
    try:params=sandbox.verified(request)
    except DomainError:return json_response(sandbox.response('99'))
    except (ValueError,TypeError):return json_response(sandbox.response('97'))
    try:return json_response(sandbox.process_ipn(params))
    except DatabaseError:
        logger.error('Sandbox IPN persistence failed')
        return json_response(sandbox.response('99'))


@require_GET
def returned(request):
    """Verify integrity only; the owner reads persisted IPN status separately through GraphQL."""
    try:sandbox.verified(request)
    except (DomainError,ValueError,TypeError):return json_response({'isDemo':True,'signatureValid':False},status=400)
    return json_response({'isDemo':True,'signatureValid':True,'resultSource':'RETURN_ONLY',
        'message':'Read your sandbox payment history for the IPN result. This return does not update payment state.'})
