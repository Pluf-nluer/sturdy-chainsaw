# SPDX-License-Identifier: AGPL-3.0-only
"""Fictional community conversations and seller-selected delivery examples."""
import uuid
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from apps.commerce.models import StoreDeliveryOption
from apps.stores.models import Store
from .models import Persona, CommunityPost, CommunityComment, PostVersion, CommentVersion

TOPICS = (
 ('Looking for a first collection','I am starting a small collection. Which affordable cards would you recommend for someone learning to play?'),
 ('English editions in excellent condition','I am looking for English editions with clean corners. Please describe the condition and available delivery options.'),
 ('Protecting a collection during delivery','Which sleeves and rigid holders work well for a small order? I would appreciate suggestions from experienced collectors.'),
 ('Building a blue deck','I am putting together a blue deck for casual games. Looking for useful low-cost cards rather than graded copies.'),
 ('A gift for a new player','I would like a beginner-friendly selection as a birthday gift. Original packaging and clear condition photos would help.'),
 ('Comparing grading options','I am comparing turnaround times and the total cost of grading a small group of cards. What should I check before submitting?'),
 ('Looking for matching artwork','I collect cards by artwork rather than competitive value. Please share available cards with illustrated landscapes.'),
 ('Local delivery recommendations','I prefer tracked delivery with protective packaging. Which options do your stores support?'),
 ('Organizing a mixed collection','I am reorganizing a collection from several games. Looking for binder pages that fit standard-size cards.'),
 ('Trading night essentials','Our group is organizing a casual playing night. Looking for starter cards and protective sleeves for several new players.'),
 ('Replacement for a worn favorite','I would like to replace a much-played card with a clean English copy. Please share clear front and back photos before I order.'),
 ('Small collection storage','What is a practical way to store a small collection at home? Looking for supplies that protect against dust and bent corners.'),
)
RESPONSES = (
 'A clear front and back photo is a good starting point. Check the condition description before deciding.',
 'I recommend comparing the item price with packaging and delivery costs before placing the order.',
 'Our store can help you compare available options. Please send a message with your preferences.',
)
NAMESPACE = uuid.UUID('68b0f468-54cf-4f36-b027-80cb7b3efad6')


def seed_content():
    """Write only seed-owned public records; never alter a participant's later edits."""
    if not settings.FUZCAKE_ENABLED:
        raise CommandError('Fuzcake data is disabled in this deployment.')
    with transaction.atomic():
        personas=list(Persona.objects.select_related('user').order_by('index'))
        if len(personas)!=200 or any(not p.user.is_active for p in personas):
            raise CommandError('Prepare the 200 active fuzcake personas first.')
        # The same identity-first lock order is used by public community writes.
        from apps.accounts.models import User
        list(User.objects.select_for_update().filter(pk__in=[p.user_id for p in personas]).order_by('pk'))
        for i,(title,body) in enumerate(TOPICS):
            author=personas[i].user
            reference=uuid.uuid5(NAMESPACE,'post:'+str(i))
            post,created=CommunityPost.objects.get_or_create(author=author,client_reference=reference,defaults={'title':title,'body':body})
            if created:PostVersion.objects.create(post=post,revision=1,title=title,body=body)
            for j,response in enumerate(RESPONSES[:2+i%2]):
                responder=personas[160+(i+j)%39].user if j%2==0 else personas[30+i].user
                ref=uuid.uuid5(NAMESPACE,f'reply:{i}:{j}')
                comment,new=CommunityComment.objects.get_or_create(author=responder,client_reference=ref,defaults={'post':post,'body':response})
                if comment.post_id!=post.pk:raise CommandError('A fuzcake reply reference is bound to another conversation.')
                if new:CommentVersion.objects.create(comment=comment,revision=1,body=response)
        for persona in personas[160:]:
            store=Store.objects.select_for_update().get(owner=persona.user)
            from apps.commerce.seller_delivery import FUZCAKE_CARRIERS
            current_codes=set(store.delivery_options.values_list('code',flat=True))
            required_codes={code.lower().replace('_','-') for code in FUZCAKE_CARRIERS}
            if len(current_codes)+len(required_codes-current_codes)>20:
                raise CommandError('This shop has no room for the remaining fuzcake delivery options. Review its delivery options before running setup again.')
            for carrier in FUZCAKE_CARRIERS.values():
                code = carrier['code'].lower().replace('_', '-')
                StoreDeliveryOption.objects.get_or_create(store=store,code=code,defaults={
                    'name':carrier['name'],'carrier_code':carrier['code'],'fee_payer':'RECIPIENT',
                    'instructions': 'Delivery charges are paid by the recipient on arrival. Confirm the charge before dispatch.'})
    return len(TOPICS)
