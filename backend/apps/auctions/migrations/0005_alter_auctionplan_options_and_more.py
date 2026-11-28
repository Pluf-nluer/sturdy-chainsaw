# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('auctions', '0004_demobidwithdrawalevent_demobidwithdrawalrequest_and_more'),
        ('catalog', '0004_sellerreview_entitlement_sellerreview_store_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='auctionplan',
            options={'permissions': [('view_auction_plans', 'View private demo auction configuration proposals'), ('review_auction_plans', 'Review demo auction configuration without opening bidding'), ('review_manual_auction_plans', 'Review actual auction configuration proposals')]},
        ),
        migrations.AlterModelOptions(
            name='auctionpreview',
            options={'permissions': [('view_auction_previews', 'View private demo auction preview history'), ('moderate_auction_previews', 'Remove published demo auction previews'), ('moderate_manual_auction_previews', 'Moderate actual auction configuration publications')]},
        ),
        migrations.AddField(
            model_name='auctionplan',
            name='mode',
            field=models.CharField(choices=[('DEMO', 'Demo'), ('MANUAL', 'Manual')], default='DEMO', max_length=8),
        ),
        migrations.AddConstraint(
            model_name='auctionplan',
            constraint=models.CheckConstraint(condition=models.Q(('mode__in', ['DEMO', 'MANUAL'])), name='auctionplan_valid_mode'),
        ),
    ]
