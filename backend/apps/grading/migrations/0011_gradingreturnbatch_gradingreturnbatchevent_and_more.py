# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0010_gradinglistingrequest_gradinglistingevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GradingReturnBatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('manifest', models.JSONField()),
                ('status', models.CharField(default='DISPATCHED', max_length=16)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('carrier', models.CharField(max_length=100)),
                ('tracking_number', models.CharField(max_length=100)),
                ('dispatched_at', models.DateTimeField()),
                ('last_observed_at', models.DateTimeField()),
                ('private_expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('redacted_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('outbound', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='return_batch', to='grading.gradingbatch')),
            ],
            options={
                'permissions': [('manage_grading_return_batches', 'Record actual international grading return parcels and private evidence')],
            },
        ),
        migrations.CreateModel(
            name='GradingReturnBatchEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField()),
                ('status', models.CharField(max_length=16)),
                ('observed_at', models.DateTimeField()),
                ('public_message', models.TextField(blank=True)),
                ('location', models.CharField(blank=True, max_length=200)),
                ('internal_note', models.TextField(blank=True)),
                ('evidence_reference', models.UUIDField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('batch', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='grading.gradingreturnbatch')),
            ],
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatch',
            constraint=models.UniqueConstraint(fields=('created_by', 'client_reference'), name='return_batch_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatch',
            constraint=models.CheckConstraint(condition=models.Q(('revision__gt', 0)), name='return_batch_revision_positive'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatch',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['DISPATCHED', 'IN_TRANSIT', 'DELAYED', 'RECEIVED'])), name='return_batch_status_valid'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatch',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('private_expires_at__isnull', False), ('status', 'RECEIVED')), models.Q(models.Q(('status', 'RECEIVED'), _negated=True), ('private_expires_at__isnull', True), ('redacted_at__isnull', True)), _connector='OR'), name='return_batch_terminal_expiry'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatchevent',
            constraint=models.UniqueConstraint(fields=('batch', 'client_reference'), name='return_batch_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnbatchevent',
            constraint=models.UniqueConstraint(fields=('batch', 'revision'), name='return_batch_event_revision'),
        ),
    ]
