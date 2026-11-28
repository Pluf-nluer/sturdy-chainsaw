# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0005_orderplacement_seller_snapshot_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='OrderCancellationRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('requester_kind', models.CharField(max_length=8)),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('reason', models.CharField(max_length=32)),
                ('message', models.TextField(blank=True)),
                ('context', models.JSONField()),
                ('status', models.CharField(default='OPEN', max_length=32)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('admin_updates', models.PositiveIntegerField(default=0)),
                ('native_status', models.CharField(max_length=32)),
                ('native_updated_at', models.DateTimeField()),
                ('observed_at', models.DateTimeField()),
                ('attention_reasons', models.JSONField(default=list)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('entitlement', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='commerce.ordersellerentitlement')),
                ('placement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='cancellation_requests', to='commerce.orderplacement')),
                ('requester', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'permissions': [('manage_order_cancellations', 'Review private buyer and seller cancellation inquiries')],
            },
        ),
        migrations.CreateModel(
            name='OrderCancellationEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=32)),
                ('reason', models.CharField(max_length=32)),
                ('source', models.CharField(default='CXTRA_LOCAL', max_length=16)),
                ('message', models.TextField(blank=True)),
                ('internal_note', models.TextField(blank=True)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='commerce.ordercancellationrequest')),
            ],
        ),
        migrations.AddIndex(
            model_name='ordercancellationrequest',
            index=models.Index(fields=['requester', '-id'], name='cancel_requester_page'),
        ),
        migrations.AddIndex(
            model_name='ordercancellationrequest',
            index=models.Index(fields=['status', '-id'], name='cancel_review_page'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationrequest',
            constraint=models.UniqueConstraint(fields=('requester', 'client_reference'), name='cancel_requester_reference'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('requester_kind', 'BUYER'), ('status__in', ['OPEN', 'IN_REVIEW', 'AWAITING_NATIVE_CANCELLATION'])), fields=('placement',), name='cancel_one_active_buyer'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('requester_kind', 'SELLER'), ('status__in', ['OPEN', 'IN_REVIEW', 'AWAITING_NATIVE_CANCELLATION'])), fields=('entitlement',), name='cancel_one_active_seller'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('entitlement__isnull', True), ('requester_kind', 'BUYER')), models.Q(('entitlement__isnull', False), ('requester_kind', 'SELLER')), _connector='OR'), name='cancel_request_kind_scope'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status__in', ['OPEN', 'IN_REVIEW', 'AWAITING_NATIVE_CANCELLATION'])), models.Q(('closed_at__isnull', False), ('status__in', ['COMPLETED', 'REJECTED', 'WITHDRAWN'])), _connector='OR'), name='cancel_request_status_closed'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='cancel_event_actor_reference'),
        ),
        migrations.AddConstraint(
            model_name='ordercancellationevent',
            constraint=models.UniqueConstraint(fields=('request', 'revision'), name='cancel_event_revision'),
        ),
    ]
