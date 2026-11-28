# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0004_demoshipment_demoshipmentevent_sandboxpayment_and_more'),
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='orderplacement',
            name='seller_snapshot',
            field=models.JSONField(default=list),
        ),
        migrations.CreateModel(
            name='OrderSellerEntitlement',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('quantity', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('placement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='seller_entitlements', to='commerce.orderplacement')),
                ('seller', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('store', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='stores.store')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('placement', 'store'), name='order_seller_entitlement_unique')],
            },
        ),
    ]
