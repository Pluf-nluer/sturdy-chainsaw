# SPDX-License-Identifier: AGPL-3.0-only
from django.db import migrations


def copy_follows(apps,schema_editor):
    Follow=apps.get_model('auctions','AuctionPreviewFollow')
    Subscription=apps.get_model('notifications','Subscription')
    for follow in Follow.objects.filter(active=True).select_related('preview').iterator(chunk_size=500):
        Subscription.objects.get_or_create(user_id=follow.owner_id,kind='PREVIEW',object_id=str(follow.preview_id),
            defaults={'label':follow.preview.title,'target':f'/auction-preview/{follow.preview_id}'})


class Migration(migrations.Migration):
    dependencies=[('notifications','0001_initial'),('auctions','0007_marketplaceauction_market_auction_payment_rules_and_more')]
    operations=[migrations.RunPython(copy_follows,migrations.RunPython.noop)]
