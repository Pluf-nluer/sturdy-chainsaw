# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0007_demoshipment_entitlement_sellerorderwork_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='orderplacement',
            options={'permissions': [('view_order_reports', 'View platform cached order and native payment observation reports')]},
        ),
        migrations.AddField(
            model_name='ordersellerentitlement',
            name='line_snapshot',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='ordersellerentitlement',
            name='line_snapshot_updated_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name='orderplacement',
            index=models.Index(fields=['created_at', 'id'], name='order_created_report_range'),
        ),
    ]
