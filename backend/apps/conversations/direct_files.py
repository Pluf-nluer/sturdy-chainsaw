# SPDX-License-Identifier: AGPL-3.0-only
"""Private filesystem media: bounded decoding, durable metadata and retryable deletion.

Only server-generated keys enter the filesystem. PostgreSQL and files do not
share a transaction: failed inserts remove new objects; an age-qualified orphan
sweep recovers crashes, serialized with publication through a filesystem lock.
"""
import hashlib
import heapq
import json
import os
import re
import stat
import subprocess
import tempfile
import uuid
import warnings
from contextlib import contextmanager, ExitStack
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_UP
from pathlib import Path
from PIL import Image, ImageOps
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from . import direct as service
from .models import DirectAttachment as Attachment, DirectConversation as Conversation, DirectMediaSweep

KEY=re.compile(r'(?:fuzcake/)?uploads/direct/[0-9a-f]{32}\.bin\Z')


def root():
    path=Path(settings.MEDIA_ROOT)
    if not path.is_absolute():raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.is_symlink() or path.resolve()!=path:raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return path


def folder(namespace):
    base=root();current=base
    for piece in namespace.split('/'):
        current=current/piece
        current.mkdir(exist_ok=True,mode=0o700)
        if current.is_symlink() or not current.is_dir():raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return current


def path_for(key):
    if not KEY.fullmatch(key):raise DomainError(ErrorCode.DIRECT_MEDIA_UNAVAILABLE)
    directory=folder(key.rsplit('/',1)[0])
    return directory/key.rsplit('/',1)[1]


@contextmanager
def publication_lock():
    import fcntl
    path=root()/'.direct-publication.lock'
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:os.close(fd)


@contextmanager
def staging(directory):
    import fcntl
    with tempfile.TemporaryDirectory(prefix='.incoming-',dir=directory) as temporary:
        with (Path(temporary)/'lease').open('xb') as lease:
            fcntl.flock(lease.fileno(),fcntl.LOCK_EX)
            yield Path(temporary)


def tool(command):
    try:
        with tempfile.TemporaryFile() as output:
            subprocess.run(command,stdout=output,stderr=subprocess.DEVNULL,timeout=20,check=True)
            if output.tell()>131072:raise ValueError()
            output.seek(0);return output.read(131073)
    except FileNotFoundError:raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE,message='Video uploads are temporarily unavailable. Try an image or contact support.') from None
    except (subprocess.SubprocessError,OSError,ValueError):raise DomainError(ErrorCode.VALIDATION_INVALID,'file','Choose a supported image or video within the upload limits.') from None


def normalize(source,target,maximum,limits=None):
    limits = service.config() if limits is None else limits
    with source.open('rb') as f:header=f.read(16)
    if header.startswith((b'\xff\xd8\xff',b'\x89PNG\r\n\x1a\n')) or header.startswith(b'RIFF') and header[8:12]==b'WEBP':
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(source) as image:
                    if image.format not in ('JPEG','PNG','WEBP') or getattr(image,'n_frames',1)!=1 or image.width*image.height>limits['image_max_pixels']:
                        raise ValueError()
                    image.load();image=ImageOps.exif_transpose(image).convert('RGBA')
                    background=Image.new('RGB',image.size,'white');background.paste(image,mask=image.getchannel('A'))
                    background.save(target,'JPEG',quality=90,optimize=True)
                    width,height=image.size
        except (OSError,ValueError,SyntaxError,Image.DecompressionBombError,Image.DecompressionBombWarning):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'file','Choose a single-frame JPEG, PNG or WebP within the image limits.') from None
        mime='image/jpeg';duration=None
    else:
        if not (len(header)>=12 and header[4:8]==b'ftyp' or header.startswith(b'\x1aE\xdf\xa3')):
            raise DomainError(ErrorCode.VALIDATION_INVALID,'file','Choose JPEG, PNG, WebP, MP4 or WebM. GIF and sticker uploads are not enabled.')
        raw=tool(['ffprobe','-v','error','-max_alloc','268435456','-max_streams','4','-protocol_whitelist','file,pipe',
            '-format_whitelist','mov,matroska,webm','-show_entries','format=format_name,duration:stream=codec_type,codec_name,width,height',
            '-of','json',str(source)])
        try:
            data=json.loads(raw);streams=data['streams'];video=[s for s in streams if s['codec_type']=='video'];audio=[s for s in streams if s['codec_type']=='audio']
            duration=Decimal(str(data['format']['duration']))
            if not duration.is_finite() or not 0<duration<=limits['video_max_seconds'] or len(video)!=1 or len(audio)>1 or len(streams)!=len(video)+len(audio):raise ValueError()
            width,height=video[0]['width'],video[0]['height']
            if type(width) is not int or type(height) is not int or width<=0 or height<=0 or width*height>limits['image_max_pixels']:raise ValueError()
            webm=header.startswith(b'\x1aE\xdf\xa3')
            if video[0]['codec_name'] not in (('vp8','vp9') if webm else ('h264',)) or any(a['codec_name'] not in (('opus','vorbis') if webm else ('aac',)) for a in audio):raise ValueError()
            duration=duration.quantize(Decimal('.001'),rounding=ROUND_UP)
        except (KeyError,ValueError,TypeError,InvalidOperation):raise DomainError(ErrorCode.VALIDATION_INVALID,'file','Choose a supported video within the duration and resolution limits.') from None
        command=['ffmpeg','-nostdin','-v','error','-max_alloc','268435456','-max_streams','4','-protocol_whitelist','file,pipe',
            '-format_whitelist','mov,matroska,webm','-i',str(source),'-map','0:v:0','-map','0:a:0?',
            '-c','copy','-map_metadata','-1','-map_metadata:s','-1','-map_chapters','-1','-sn','-dn','-fflags','+bitexact',
            '-f','webm' if webm else 'mp4']
        if not webm:command+=['-movflags','+faststart']
        tool(command+['-y',str(target)])
        mime='video/webm' if webm else 'video/mp4'
    size=target.stat().st_size
    if not 0<size<=maximum:raise DomainError(ErrorCode.VALIDATION_INVALID,'file','The processed file exceeds the upload size limit.')
    checksum=hashlib.sha256()
    with target.open('rb') as f:
        for chunk in iter(lambda:f.read(65536),b''):checksum.update(chunk)
    return dict(content_type=mime,size=size,width=width,height=height,duration=duration,digest=checksum.hexdigest())


def upload(request,conversation_id,client_reference,account_scope,uploaded):
    user=service.actor(request);service.check_scope(user,account_scope);preview=service.owned(user,conversation_id)
    service.available(preview,user)
    if not service.config()['uploads_enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    ref=service.reference(client_reference);maximum=settings.EXPERIENCE['MEDIA_MAX_FILE_SIZE_MB']*1024*1024
    stage=folder('fuzcake/uploads/direct' if settings.FUZCAKE_ENABLED else 'uploads/direct')
    # A temporary directory owns every processing file even when decoding fails.
    with staging(stage) as temporary:
        source=Path(temporary)/'source';output=Path(temporary)/'processed';count=0;raw_digest=hashlib.sha256()
        with source.open('xb') as f:
            for chunk in uploaded.chunks():
                count+=len(chunk)
                if count>maximum:raise DomainError(ErrorCode.VALIDATION_INVALID,'file','The file exceeds the upload size limit.')
                raw_digest.update(chunk);f.write(chunk)
        if count==0:raise DomainError(ErrorCode.VALIDATION_REQUIRED,'file')
        hashed=service.fingerprint(['UPLOAD',str(preview.pk),raw_digest.hexdigest()])
        old=service.replay(user,ref,hashed)
        if old:return service.attachment_view(old.attachment),False
        info=normalize(source,output,maximum)
        key=('fuzcake/' if settings.FUZCAKE_ENABLED else '')+'uploads/direct/'+uuid.uuid4().hex+'.bin'
        published=False;committed=False
        try:
            with ExitStack() as locks:
                with transaction.atomic(durable=True):
                    user,row=service.lock(request,preview,account_scope);old=service.replay(user,ref,hashed)
                    if old:return service.attachment_view(old.attachment),False
                    service.available(row,user)
                    if not service.config()['uploads_enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
                    service.budget(user,'UPLOAD',service.config()['uploads_per_hour'])
                    live=Attachment.objects.filter(owner=user,purged_at__isnull=True).aggregate(total=Sum('size'))['total'] or 0
                    if live+info['size']>service.config()['max_live_bytes_mb']*1024*1024:raise DomainError(ErrorCode.DIRECT_LIMIT)
                    locks.enter_context(publication_lock())
                    with output.open('rb') as stored:os.fsync(stored.fileno())
                    destination=path_for(key);os.replace(output,destination);os.chmod(destination,0o600);published=True
                    directory_fd=os.open(destination.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:os.fsync(directory_fd)
                    finally:os.close(directory_fd)
                    command=service.record(row,user,ref,hashed,'UPLOAD')
                    asset=Attachment.objects.create(owner=user,conversation=row,command=command,storage_key=key,
                        expires_at=timezone.now()+timedelta(hours=service.config()['staging_hours']),**info)
                committed=True
        finally:
            if published and not committed:
                try:path_for(key).unlink(missing_ok=True)
                except OSError:pass  # The orphan sweep retries cleanup without hiding the original failure.
        return service.attachment_view(asset),True


def open_media(request,id):
    user=service.actor(request)
    row=Attachment.objects.select_related('conversation__low','conversation__high').filter(pk=service.uuid_value(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND)
    service.owned(user,row.conversation_id)
    if row.state=='READY' and row.owner_id!=user.pk or row.state not in ('READY','ATTACHED') or row.expires_at<=timezone.now():raise DomainError(ErrorCode.NOT_FOUND)
    try:
        fd=os.open(path_for(row.storage_key),os.O_RDONLY|os.O_NOFOLLOW)
        file=os.fdopen(fd,'rb');metadata=os.fstat(file.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size!=row.size:file.close();raise OSError()
    except (OSError,DomainError):raise DomainError(ErrorCode.NOT_FOUND) from None
    return row,file


def prune():
    """Expire access first, then retry physical deletion; feature flags do not stop cleanup."""
    now=timezone.now();result=dict(expired=0,purged=0,failed=0,orphans=0,orphan_scanned=0)
    candidates=list(Attachment.objects.filter(purged_at__isnull=True).filter(Q(state__in=['DELETED','EXPIRED'])|Q(expires_at__lte=now)).order_by('expires_at','id').values_list('pk','conversation_id')[:service.config()['cleanup_batch_size']])
    for id,conversation_id in candidates:
        try:
            with transaction.atomic():
                Conversation.objects.select_for_update().get(pk=conversation_id)
                row=Attachment.objects.select_for_update().get(pk=id)
                if row.purged_at:continue
                newly_expired=False
                if row.state not in ('DELETED','EXPIRED'):
                    if row.expires_at>now:continue
                    row.state='EXPIRED';row.save(update_fields=['state']);newly_expired=True
                # A missing object is already purged; links are never followed.
                with publication_lock():
                    path_for(row.storage_key).unlink(missing_ok=True)
                row.purged_at=now;row.save(update_fields=['purged_at'])
            result['purged']+=1;result['expired']+=int(newly_expired)
        except (OSError,DomainError):result['failed']+=1
    # Process only our generated object names. This never touches product media,
    # original datasets, backups or another subsystem's runtime files.
    with publication_lock():
        for namespace in ('uploads/direct','fuzcake/uploads/direct'):
            directory=folder(namespace)
            with transaction.atomic():
                cursor,_=DirectMediaSweep.objects.select_for_update().get_or_create(namespace=namespace)
                if cursor.last_name>=cursor.end_name:
                    cursor.last_name=''
                    with os.scandir(directory) as entries:
                        cursor.end_name=max((entry.name for entry in entries if re.fullmatch(r'[0-9a-f]{32}\.bin|\.incoming-[a-z0-9_]+',entry.name)),default='')
                # Enumerate names without materializing the directory or doing a
                # DB lookup per referenced file; inspect only one rotating batch.
                with os.scandir(directory) as entries:
                    names=heapq.nsmallest(service.config()['cleanup_batch_size'],(entry.name for entry in entries if cursor.last_name<entry.name<=cursor.end_name and (re.fullmatch(r'[0-9a-f]{32}\.bin',entry.name) or re.fullmatch(r'\.incoming-[a-z0-9_]+',entry.name))))
                cursor.last_name=names[-1] if names else cursor.end_name
                cursor.save(update_fields=['last_name','end_name'])
            for name in names:
                result['orphan_scanned']+=1;item=directory/name
                if item.is_symlink():continue
                if item.is_dir() and re.fullmatch(r'\.incoming-[a-z0-9_]+',item.name):
                    if item.stat().st_mtime>now.timestamp()-service.config()['staging_hours']*3600:continue
                    import fcntl
                    try:
                        fd=os.open(item/'lease',os.O_RDWR|os.O_NOFOLLOW)
                        try:
                            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            children=list(item.iterdir())
                            if any(child.name not in ('source','processed','lease') or child.is_dir() for child in children):continue
                            for child in children:
                                if child.name!='lease':child.unlink()
                            (item/'lease').unlink()
                            item.rmdir();result['orphans']+=1
                        finally:os.close(fd)
                    except (OSError,BlockingIOError):continue
                    continue
                if not re.fullmatch(r'[0-9a-f]{32}\.bin',item.name):continue
                if item.stat().st_mtime>now.timestamp()-service.config()['staging_hours']*3600:continue
                key=namespace+'/'+item.name
                if not Attachment.objects.filter(storage_key=key).exists():
                    item.unlink();result['orphans']+=1
    return result
