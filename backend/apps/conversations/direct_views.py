# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded multipart upload and authenticated streaming with single byte ranges."""
import logging
import re
from django.core.files.uploadhandler import TemporaryFileUploadHandler, StopUpload
from django.http.multipartparser import MultiPartParserError
from django.core.exceptions import RequestDataTooBig, TooManyFieldsSent, TooManyFilesSent
from django.http import JsonResponse, StreamingHttpResponse, HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_http_methods
from django.conf import settings
from apps.core.errors import DomainError, ErrorCode, MESSAGES
from . import direct as service, direct_files

logger=logging.getLogger(__name__)


def failure(error):
    statuses={ErrorCode.AUTH_REQUIRED:401,ErrorCode.AUTH_FORBIDDEN:403,ErrorCode.NOT_FOUND:404,
        ErrorCode.CONFLICT:409,ErrorCode.FEATURE_DISABLED:403,ErrorCode.RATE_LIMITED:429,ErrorCode.PROVIDER_UNAVAILABLE:503}
    return JsonResponse({'message':error.message,'error':error.as_dict()},status=statuses.get(error.code,400))


class BoundedUpload(TemporaryFileUploadHandler):
    """Enforce one file during streaming, not only after a large body is parsed."""
    def __init__(self,request):
        super().__init__(request);self.maximum=settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB']*1024*1024;self.total=0;self.count=0;self.rejected=False
    def new_file(self,*args,**kwargs):
        self.count+=1
        if self.count>1:self.rejected=True;raise StopUpload(connection_reset=True)
        super().new_file(*args,**kwargs)
    def receive_data_chunk(self,raw_data,start):
        self.total+=len(raw_data)
        if self.total>self.maximum:self.rejected=True;raise StopUpload(connection_reset=True)
        return super().receive_data_chunk(raw_data,start)


@csrf_exempt
@never_cache
@require_http_methods(['POST'])
def upload(request):
    """Install the bounded handler before POST parsing, then enforce real CSRF.

    The outer exemption is required by Django's upload-handler contract; the
    inner csrf_protect checks the session token and origin before any write.
    """
    try:
        service.actor(request)
        if not service.config()['enabled'] or not service.config()['uploads_enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
        request.upload_handlers=[BoundedUpload(request)]
        return _upload(request)
    except DomainError as error:return failure(error)
    except (MultiPartParserError,RequestDataTooBig,TooManyFieldsSent,TooManyFilesSent):
        return failure(DomainError(ErrorCode.VALIDATION_INVALID,message='Check the file and upload information, then try again.'))
    except Exception as error:
        logger.error('Private attachment upload failed (%s)',type(error).__name__)
        return JsonResponse({'message':MESSAGES[ErrorCode.INTERNAL_ERROR],'error':{'code':'INTERNAL_ERROR','message':MESSAGES[ErrorCode.INTERNAL_ERROR]}},status=500)


@csrf_protect
def _upload(request):
    values=request.POST
    if request.upload_handlers[0].rejected:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'file','Choose one file within the upload size limit.')
    required={'conversationId','clientReference','accountScope'}
    if set(values)-{'csrfmiddlewaretoken'}!=required or any(len(values.getlist(key))!=1 for key in required) or set(request.FILES)!={'file'} or len(request.FILES.getlist('file'))!=1:
        raise DomainError(ErrorCode.VALIDATION_INVALID,message='Provide one file and the current conversation information.')
    if any(len(values[key])>128 for key in required):raise DomainError(ErrorCode.VALIDATION_INVALID)
    asset,recorded=direct_files.upload(request,values['conversationId'],values['clientReference'],values['accountScope'],request.FILES['file'])
    names={'content_type':'contentType','expires_at':'expiresAt','created_at':'createdAt'}
    return JsonResponse({'attachment':{names.get(key,key):value for key,value in asset.items()},'recorded':recorded})


def byte_range(value,size):
    match=re.fullmatch(r'bytes=([0-9]*)-([0-9]*)',value or '')
    if not match or not any(match.groups()):raise ValueError()
    left,right=match.groups()
    if len(left)>20 or len(right)>20:raise ValueError()
    if left:
        start=int(left);end=min(int(right),size-1) if right else size-1
    else:start=max(0,size-int(right));end=size-1
    if start>=size or end<start:raise ValueError()
    return start,end


@never_cache
@require_http_methods(['GET','HEAD'])
def media(request,id):
    try:asset,file=direct_files.open_media(request,id)
    except DomainError as error:return failure(error)
    return serve_file(request, asset, file)


def serve_file(request, asset, file):
    start,end=0,asset.size-1;status=200
    if request.headers.get('Range'):
        try:start,end=byte_range(request.headers['Range'],asset.size);status=206
        except ValueError:
            file.close();response=HttpResponse(status=416);response['Content-Range']='bytes */'+str(asset.size);return response
    length=end-start+1
    class LimitedFile:
        def __init__(self):self.remaining=length;file.seek(start)
        def __iter__(self):return self
        def __next__(self):
            if not self.remaining:self.close();raise StopIteration
            block=file.read(min(65536,self.remaining))
            if not block:self.close();raise StopIteration
            self.remaining-=len(block);return block
        def close(self):file.close()
    if request.method=='HEAD':file.close();response=HttpResponse(status=status,content_type=asset.content_type)
    else:response=StreamingHttpResponse(LimitedFile(),status=status,content_type=asset.content_type)
    response['Content-Length']=str(length);response['Accept-Ranges']='bytes'
    response['X-Content-Type-Options']='nosniff';response['Content-Security-Policy']="default-src 'none'; sandbox"
    response['Content-Disposition']='inline; filename="attachment.'+('jpg' if asset.content_type=='image/jpeg' else 'mp4' if asset.content_type=='video/mp4' else 'webm')+'"'
    if status==206:response['Content-Range']=f'bytes {start}-{end}/{asset.size}'
    return response
