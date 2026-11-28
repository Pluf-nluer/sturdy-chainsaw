# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('grading', '0009_alter_gradingreturnrequest_options_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Holding',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('contract', models.JSONField()),
                ('cards', models.JSONField()),
                ('currency', models.CharField(max_length=3)),
                ('agreed_fee_total', models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ('status', models.CharField(default='REQUESTED', max_length=24)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('total_days', models.PositiveIntegerField()),
                ('internal_location', models.CharField(blank=True, max_length=200)),
                ('stored_at', models.DateTimeField(blank=True, null=True)),
                ('ends_at', models.DateTimeField(blank=True, null=True)),
                ('last_observed_at', models.DateTimeField(blank=True, null=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('private_expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('redacted_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('result', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.gradingresult')),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='storage_holdings', to='grading.submission')),
            ],
            options={
                'permissions': [('view_storage', 'View private storage holdings and custody audit'), ('manage_storage', 'Receive and hand over actual stored cards and review extensions')],
            },
        ),
        migrations.CreateModel(
            name='Extension',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('days', models.PositiveIntegerField()),
                ('fee', models.DecimalField(decimal_places=2, max_digits=18)),
                ('original_ends_at', models.DateTimeField()),
                ('proposed_ends_at', models.DateTimeField()),
                ('status', models.CharField(default='PENDING', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('holding', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='extensions', to='warehouse.holding')),
            ],
        ),
        migrations.CreateModel(
            name='StorageEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('action', models.CharField(max_length=32)),
                ('status', models.CharField(max_length=24)),
                ('revision', models.PositiveIntegerField()),
                ('ends_at', models.DateTimeField(blank=True, null=True)),
                ('agreed_fee_total', models.DecimalField(decimal_places=2, max_digits=18)),
                ('occurred_at', models.DateTimeField()),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('internal_note', models.CharField(blank=True, max_length=1000)),
                ('evidence_reference', models.UUIDField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('extension', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='warehouse.extension')),
                ('holding', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='warehouse.holding')),
            ],
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='storage_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'CANCELLED'), _negated=True), fields=('submission',), name='storage_one_live_submission'),
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.CheckConstraint(condition=models.Q(('agreed_fee_total__gte', 0), ('total_days__gte', 1)), name='storage_fee_days_nonnegative'),
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['REQUESTED', 'STORED', 'WITHDRAWAL_REQUESTED', 'RELEASE_READY', 'HANDED_OVER', 'RELEASED', 'CANCELLED'])), name='storage_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('ends_at__isnull', True), ('status__in', ['REQUESTED', 'CANCELLED']), ('stored_at__isnull', True)), models.Q(('ends_at__gt', models.F('stored_at')), ('ends_at__isnull', False), ('status__in', ['STORED', 'WITHDRAWAL_REQUESTED', 'RELEASE_READY', 'HANDED_OVER', 'RELEASED']), ('stored_at__isnull', False)), _connector='OR'), name='storage_period_consistent'),
        ),
        migrations.AddConstraint(
            model_name='holding',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', False), ('private_expires_at__isnull', False), ('status__in', ['RELEASED', 'CANCELLED'])), models.Q(('closed_at__isnull', True), ('private_expires_at__isnull', True), ('status__in', ['REQUESTED', 'STORED', 'WITHDRAWAL_REQUESTED', 'RELEASE_READY', 'HANDED_OVER'])), _connector='OR'), name='storage_terminal_dates'),
        ),
        migrations.AddConstraint(
            model_name='extension',
            constraint=models.UniqueConstraint(fields=('holding', 'client_reference'), name='storage_extension_nonce'),
        ),
        migrations.AddConstraint(
            model_name='extension',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'PENDING')), fields=('holding',), name='storage_one_pending_extension'),
        ),
        migrations.AddConstraint(
            model_name='extension',
            constraint=models.CheckConstraint(condition=models.Q(('days__gte', 1), ('fee__gte', 0), ('proposed_ends_at__gt', models.F('original_ends_at'))), name='storage_extension_fee_period'),
        ),
        migrations.AddConstraint(
            model_name='extension',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('revision', 1), ('status', 'PENDING')), models.Q(('closed_at__isnull', False), ('revision', 2), ('status__in', ['APPROVED', 'REJECTED', 'WITHDRAWN'])), _connector='OR'), name='storage_extension_lifecycle'),
        ),
        migrations.AddConstraint(
            model_name='storageevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='storage_event_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='storageevent',
            constraint=models.UniqueConstraint(fields=('holding', 'revision'), name='storage_event_revision'),
        ),
    ]
