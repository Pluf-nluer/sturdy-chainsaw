# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_demophonechallenge_demophoneproof_and_more'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='user',
            options={'permissions': [('view_platform_accounts', 'View platform account summaries and status history'), ('view_account_contacts', 'View private account contact information'), ('manage_account_status', 'Suspend and reactivate non-administrative accounts'), ('view_identity_submissions', 'View private manual identity submissions'), ('review_identity_submissions', 'Review manual identity submissions')]},
        ),
        migrations.CreateModel(
            name='IdentitySubmission',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_reference', models.UUIDField()),
                ('request_digest', models.CharField(max_length=64)),
                ('legal_name', models.CharField(max_length=150)),
                ('country', models.CharField(max_length=2)),
                ('evidence_reference', models.UUIDField()),
                ('status', models.CharField(default='PENDING', max_length=20)),
                ('revision', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField(db_index=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='identity_submissions', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='IdentitySubmissionEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('request_digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField()),
                ('action', models.CharField(max_length=20)),
                ('status', models.CharField(max_length=20)),
                ('legal_name', models.CharField(max_length=150)),
                ('country', models.CharField(max_length=2)),
                ('evidence_reference', models.UUIDField()),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='identity_actions', to=settings.AUTH_USER_MODEL)),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='accounts.identitysubmission')),
            ],
        ),
        migrations.AddConstraint(
            model_name='identitysubmission',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='identity_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='identitysubmission',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['PENDING', 'NEEDS_INFO'])), fields=('owner',), name='identity_one_open'),
        ),
        migrations.AddConstraint(
            model_name='identitysubmission',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'NEEDS_INFO', 'APPROVED', 'REJECTED', 'WITHDRAWN', 'EXPIRED'])), name='identity_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='identitysubmissionevent',
            constraint=models.UniqueConstraint(fields=('submission', 'client_reference'), name='identity_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='identitysubmissionevent',
            constraint=models.UniqueConstraint(fields=('submission', 'revision'), name='identity_event_revision'),
        ),
    ]
