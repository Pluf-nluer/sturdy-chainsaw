# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0006_gradingresult_gradingresultdecision_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GradingReturnRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('address_id_snapshot', models.PositiveBigIntegerField(null=True)),
                ('address_snapshot', models.JSONField()),
                ('card_references', models.JSONField()),
                ('status', models.CharField(default='REQUESTED', max_length=20)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('carrier', models.CharField(blank=True, max_length=100)),
                ('tracking_number', models.CharField(blank=True, max_length=100)),
                ('last_observed_at', models.DateTimeField()),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('private_expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('redacted_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('decision', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.gradingresultdecision')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='return_requests', to='grading.submission')),
            ],
            options={
                'permissions': [('manage_grading_returns', 'Read private grading demo return addresses and report demo journeys')],
            },
        ),
        migrations.CreateModel(
            name='GradingReturnEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=20)),
                ('revision', models.PositiveIntegerField()),
                ('observed_at', models.DateTimeField()),
                ('location', models.CharField(blank=True, max_length=200)),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='grading.gradingreturnrequest')),
            ],
        ),
        migrations.AddConstraint(
            model_name='gradingreturnrequest',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='grading_return_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'CANCELLED'), _negated=True), fields=('submission',), name='grading_one_live_return'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnrequest',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['REQUESTED', 'PACKED', 'IN_TRANSIT', 'DELAYED', 'DELIVERED', 'OWNER_CONFIRMED', 'CANCELLED'])), name='grading_return_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', False), ('private_expires_at__isnull', False), ('status__in', ['OWNER_CONFIRMED', 'CANCELLED'])), models.Q(('closed_at__isnull', True), ('private_expires_at__isnull', True), ('status__in', ['REQUESTED', 'PACKED', 'IN_TRANSIT', 'DELAYED', 'DELIVERED'])), _connector='OR'), name='grading_return_closed_state'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnevent',
            constraint=models.UniqueConstraint(fields=('request', 'client_reference'), name='grading_return_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnevent',
            constraint=models.UniqueConstraint(fields=('request', 'revision'), name='grading_return_event_revision'),
        ),
    ]
