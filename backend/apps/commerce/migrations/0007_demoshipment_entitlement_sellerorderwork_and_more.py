# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0006_ordercancellationrequest_ordercancellationevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='demoshipment',
            name='entitlement',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='commerce.ordersellerentitlement'),
        ),
        migrations.CreateModel(
            name='SellerOrderWork',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(default='NEW', max_length=24)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('snapshot_revision', models.PositiveIntegerField(default=1)),
                ('snapshot_digest', models.CharField(max_length=64)),
                ('snapshot', models.JSONField()),
                ('observed_at', models.DateTimeField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('entitlement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='seller_work', to='commerce.ordersellerentitlement')),
                ('shipment', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='commerce.demoshipment')),
            ],
        ),
        migrations.CreateModel(
            name='SellerOrderWorkEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField()),
                ('snapshot_revision', models.PositiveIntegerField()),
                ('snapshot', models.JSONField()),
                ('status', models.CharField(max_length=24)),
                ('message', models.TextField(blank=True)),
                ('internal_note', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('work', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='commerce.sellerorderwork')),
            ],
        ),
        migrations.AddConstraint(
            model_name='sellerorderwork',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['NEW', 'ACCEPTED', 'PACKING', 'READY_FOR_HANDOVER', 'HANDED_OVER'])), name='seller_work_status'),
        ),
        migrations.AddConstraint(
            model_name='sellerorderworkevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='seller_work_event_reference'),
        ),
        migrations.AddConstraint(
            model_name='sellerorderworkevent',
            constraint=models.UniqueConstraint(fields=('work', 'revision'), name='seller_work_event_revision'),
        ),
    ]
