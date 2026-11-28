# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_sellerreview_entitlement_sellerreview_store_and_more'),
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='managedproduct',
            name='expected_currency',
            field=models.CharField(blank=True, default='', max_length=3),
        ),
        migrations.AddConstraint(
            model_name='managedproduct',
            constraint=models.CheckConstraint(condition=models.Q(('expected_currency__in', ['', 'VND', 'USD', 'EUR'])), name='managed_product_expected_currency'),
        ),
    ]
