# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0002_orderplacement'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='OrderDeliverySnapshot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('revision', models.PositiveIntegerField(default=1)),
                ('digest', models.CharField(max_length=64)),
                ('payload', models.JSONField()),
                ('native_updated_at', models.DateTimeField()),
                ('observed_at', models.DateTimeField()),
                ('placement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='delivery_snapshot', to='commerce.orderplacement')),
            ],
        ),
        migrations.CreateModel(
            name='OrderReceiptConfirmation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('delivery_revision', models.PositiveIntegerField()),
                ('delivery_digest', models.CharField(max_length=64)),
                ('snapshot', models.JSONField()),
                ('confirmed_at', models.DateTimeField(auto_now_add=True)),
                ('confirmed_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('placement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='receipt_confirmation', to='commerce.orderplacement')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('confirmed_by', 'client_reference'), name='order_receipt_owner_reference')],
            },
        ),
    ]
