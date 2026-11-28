# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='OrderPlacement',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('checkout_id', models.CharField(max_length=255)),
                ('checkout_token', models.UUIDField()),
                ('channel_slug', models.CharField(max_length=255)),
                ('state', models.CharField(default='SUBMITTING', max_length=32)),
                ('expected_total', models.DecimalField(decimal_places=6, max_digits=24)),
                ('currency', models.CharField(max_length=3)),
                ('terms_snapshot', models.JSONField()),
                ('native_order_id', models.CharField(blank=True, max_length=255, null=True, unique=True)),
                ('snapshot', models.JSONField(blank=True, null=True)),
                ('attention_reasons', models.JSONField(default=list)),
                ('failure_code', models.CharField(blank=True, max_length=64)),
                ('observed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='order_placements', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [models.Index(fields=['user', '-id'], name='order_owner_history_page')],
                'constraints': [models.UniqueConstraint(fields=('user', 'client_reference'), name='order_placement_owner_reference'), models.UniqueConstraint(condition=models.Q(('state__in', ['SUBMITTING', 'UNKNOWN', 'CREATED', 'CREATED_REVIEW_REQUIRED'])), fields=('checkout_id',), name='order_one_active_checkout'), models.CheckConstraint(condition=models.Q(('state__in', ['SUBMITTING', 'UNKNOWN', 'REJECTED', 'CREATED', 'CREATED_REVIEW_REQUIRED'])), name='order_placement_valid_state'), models.CheckConstraint(condition=models.Q(('expected_total__gte', 0)), name='order_expected_total_nonnegative')],
            },
        ),
    ]
