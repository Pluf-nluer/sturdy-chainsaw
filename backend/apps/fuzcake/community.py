# SPDX-License-Identifier: AGPL-3.0-only
"""Public community projection and owner-bound edits with optimistic revisions."""
import json
import uuid
from datetime import timedelta
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from .models import CommunityPost, CommunityComment, PostVersion, CommentVersion


def failure(message, status=400):
    return JsonResponse({'message':message},status=status)


def user_label(user):
    return {'displayName':user.display_name,'role':user.role}


def post_view(post,user=None):
    return {'canEdit':bool(user and user.is_authenticated and user.pk==post.author_id),'id':post.pk,'title':post.title,'body':post.body,'author':user_label(post.author),'status':post.status,
        'revision':post.revision,'commentCount':post.comments.filter(hidden=False,author__is_active=True).count(),
        'createdAt':post.created_at.isoformat(),'updatedAt':post.updated_at.isoformat()}


def comment_view(comment,user=None):
    return {'canEdit':bool(user and user.is_authenticated and user.pk==comment.author_id),'id':comment.pk,'parentId':comment.parent_id,'body':comment.body,'author':user_label(comment.author),
        'revision':comment.revision,'createdAt':comment.created_at.isoformat(),'updatedAt':comment.updated_at.isoformat()}


def payload(request):
    if len(request.body)>64000:
        raise ValueError('Your message is too long.')
    values=json.loads(request.body)
    if not isinstance(values,dict):raise ValueError('Check the information you entered.')
    return values


def text(values,key,maximum):
    value=values.get(key)
    if not isinstance(value,str) or not value.strip() or len(value)>maximum or any(ord(c)<32 and c not in '\n\t\r' for c in value):
        raise ValueError('Enter a valid '+key+'.')
    return value.strip()


@never_cache
@require_http_methods(['GET','POST','PATCH'])
def posts(request, post_id=None, section=None):
    if section not in (None,'comments','history'):
        return failure('This page is unavailable.',404)
    if section=='history' and request.method!='GET':
        return failure('History cannot be changed.',405)
    if section=='comments' and request.method=='PATCH':
        return failure('Use the comment editing page.',405)
    if not settings.POLICY['buying_requests']['enabled']:
        return failure('Community is currently unavailable.',404)
    if request.method!='GET' and (not request.user.is_authenticated or not request.user.is_active):
        return failure('Sign in to join the conversation.',401)
    try:
        if request.method=='GET':
            rows=CommunityPost.objects.select_related('author').filter(hidden=False,author__is_active=True)
            if post_id is None:
                page=int(request.GET.get('page','1'))
                if not 1<=page<=10000:raise ValueError('Choose a valid page.')
                query=request.GET.get('search','').strip()
                if len(query)>200:raise ValueError('Use a shorter search.')
                if query:rows=rows.filter(Q(title__icontains=query)|Q(body__icontains=query))
                status=request.GET.get('status','')
                if status:
                    if status not in ('OPEN','CLOSED'):raise ValueError('Choose a valid status.')
                    rows=rows.filter(status=status)
                sort=request.GET.get('sort','newest')
                if sort not in ('newest','oldest'):raise ValueError('Choose a valid sort order.')
                rows=rows.order_by('-id' if sort=='newest' else 'id')
                return JsonResponse({'items':[post_view(row,request.user) for row in rows[(page-1)*10:page*10]],'total':rows.count(),'page':page,'pageSize':10})
            post=rows.filter(pk=post_id).first()
            if post is None:return failure('This post is no longer available.',404)
            if section=='history':
                return JsonResponse({'items':[{'revision':v.revision,'title':v.title,'body':v.body,'createdAt':v.created_at.isoformat()} for v in post.versions.order_by('-revision')[:100]]})
            comments=post.comments.select_related('author').filter(hidden=False,author__is_active=True).order_by('id')
            before=int(request.GET.get('afterComment','0'))
            if not 0<=before<2**63:raise ValueError('Choose a valid comment page.')
            batch=list(comments.filter(id__gt=before)[:51])
            return JsonResponse({'post':post_view(post,request.user),'comments':[comment_view(c,request.user) for c in batch[:50]],'hasMoreComments':len(batch)>50,'endComment':batch[49].id if len(batch)>50 else None})
        values=payload(request)
        with transaction.atomic():
            # Always lock the current actor before the public aggregate.
            from apps.accounts.models import User
            actor=User.objects.select_for_update().get(pk=request.user.pk)
            if not actor.is_active:return failure('Sign in to continue.',401)
            if post_id is None and request.method=='POST':
                reference=uuid.UUID(str(values.get('clientReference','')))
                title, body=text(values,'title',180),text(values,'body',10000)
                post=CommunityPost.objects.filter(author=actor,client_reference=reference).first()
                if post:
                    original=post.versions.filter(revision=1).first()
                    if not original or original.title!=title or original.body!=body:return failure('This post request was already used for different content.',409)
                    return JsonResponse({'post':post_view(post,request.user)})
                if CommunityPost.objects.filter(author=actor,created_at__gte=timezone.now()-timedelta(hours=1)).count()>=settings.EXPERIENCE['COMMUNITY_POSTS_PER_HOUR']:
                    return failure('You have shared several posts recently. Please try again later.',429)
                post=CommunityPost.objects.create(author=actor,client_reference=reference,title=title,body=body)
                PostVersion.objects.create(post=post,revision=1,title=post.title,body=post.body)
                return JsonResponse({'post':post_view(post,request.user)},status=201)
            post=CommunityPost.objects.select_for_update().filter(pk=post_id,hidden=False,author__is_active=True).first()
            if post is None:return failure('This post is no longer available.',404)
            if section=='comments' and request.method=='POST':
                if post.status!='OPEN':return failure('This post is closed. You can still read the conversation.',409)
                parent=None
                if values.get('parentId') is not None:
                    parent=CommunityComment.objects.filter(pk=values['parentId'],post=post,hidden=False,author__is_active=True).first()
                    if parent is None:return failure('The comment you are replying to is unavailable.',404)
                reference=uuid.UUID(str(values.get('clientReference','')))
                body=text(values,'body',5000)
                comment=CommunityComment.objects.filter(author=actor,client_reference=reference).first()
                if comment:
                    original=comment.versions.filter(revision=1).first()
                    if comment.post_id!=post.id or comment.parent_id!=(parent.pk if parent else None) or not original or original.body!=body:return failure('This reply request was already used for different content.',409)
                    return JsonResponse({'comment':comment_view(comment,request.user)})
                if CommunityComment.objects.filter(author=actor,created_at__gte=timezone.now()-timedelta(hours=1)).count()>=settings.EXPERIENCE['COMMUNITY_COMMENTS_PER_HOUR']:
                    return failure('You have shared several comments recently. Please try again later.',429)
                comment=CommunityComment.objects.create(post=post,author=actor,parent=parent,body=body,client_reference=reference)
                CommentVersion.objects.create(comment=comment,revision=1,body=comment.body)
                return JsonResponse({'comment':comment_view(comment,request.user)},status=201)
            if post.author_id!=actor.pk:return failure('You can only edit your own post.',403)
            if type(values.get('revision')) is not int or values['revision']!=post.revision:return failure('This post changed. Refresh it before saving.',409)
            if post.status!='OPEN':return failure('Closed posts cannot be reopened or edited.',409)
            action=values.get('action','edit')
            if action=='close':post.status='CLOSED'
            elif action=='edit':
                post.title=text(values,'title',180);post.body=text(values,'body',10000)
            else:raise ValueError('Choose a valid action.')
            post.revision+=1;post.save()
            PostVersion.objects.create(post=post,revision=post.revision,title=post.title,body=post.body)
            return JsonResponse({'post':post_view(post,request.user)})
    except (ValueError,TypeError,json.JSONDecodeError):
        return failure('Check your message and try again.')


@never_cache
@require_http_methods(['GET','PATCH'])
def comment_actions(request,post_id,comment_id,history=False):
    """Public history respects moderation; editing is private to the current author."""
    if not settings.POLICY['buying_requests']['enabled']:
        return failure('Community is currently unavailable.',404)
    source=CommunityComment.objects.select_related('author').filter(pk=comment_id,post_id=post_id,hidden=False,
        post__hidden=False,post__author__is_active=True,author__is_active=True).first()
    if source is None:return failure('This comment is no longer available.',404)
    if request.method=='GET':
        if history:
            return JsonResponse({'items':[{'revision':v.revision,'body':v.body,'createdAt':v.created_at.isoformat()} for v in source.versions.order_by('-revision')[:100]]})
        return JsonResponse({'comment':comment_view(source,request.user)})
    if history:return failure('History cannot be changed.',405)
    if not request.user.is_authenticated or not request.user.is_active:
        return failure('Sign in to edit your comment.',401)
    try:
        values=payload(request)
        with transaction.atomic():
            from apps.accounts.models import User
            actor=User.objects.select_for_update().get(pk=request.user.pk)
            if not actor.is_active:return failure('Sign in to continue.',401)
            post=CommunityPost.objects.select_for_update().get(pk=post_id)
            comment=CommunityComment.objects.select_for_update().get(pk=comment_id,post=post)
            if post.hidden or comment.hidden:return failure('This comment is no longer available.',404)
            if comment.author_id!=actor.pk:return failure('You can only edit your own comment.',403)
            if post.status!='OPEN':return failure('This conversation is closed.',409)
            if type(values.get('revision')) is not int or values['revision']!=comment.revision:
                return failure('This comment changed. Refresh it before saving.',409)
            comment.body=text(values,'body',5000);comment.revision+=1;comment.save()
            CommentVersion.objects.create(comment=comment,revision=comment.revision,body=comment.body)
            return JsonResponse({'comment':comment_view(comment,request.user)})
    except (ValueError,TypeError,json.JSONDecodeError):
        return failure('Check your comment and try again.')
