# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Submission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('request_digest', models.CharField(max_length=64)),
                ('cards', models.JSONField()),
                ('package_snapshot', models.JSONField()),
                ('policy_snapshot', models.JSONField()),
                ('fee_total', models.DecimalField(decimal_places=2, max_digits=18)),
                ('currency', models.CharField(max_length=3)),
                ('status', models.CharField(default='SUBMITTED', max_length=20)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='grading_submissions', to=settings.AUTH_USER_MODEL)),
                ('package', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.servicepackage')),
            ],
            options={
                'permissions': [('review_grading_submissions', 'Review private grading intake requests before physical receipt')],
            },
        ),
        migrations.CreateModel(
            name='SubmissionEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(max_length=20)),
                ('reason', models.CharField(max_length=32)),
                ('message', models.TextField(blank=True)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='grading.submission')),
            ],
        ),
        migrations.AddIndex(
            model_name='submission',
            index=models.Index(fields=['owner', '-id'], name='grading_submission_owner_page'),
        ),
        migrations.AddIndex(
            model_name='submission',
            index=models.Index(fields=['status', '-id'], name='grading_submission_review_page'),
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='grading_submission_owner_ref'),
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['SUBMITTED', 'IN_REVIEW', 'READY_TO_SEND', 'REJECTED', 'CANCELLED'])), name='grading_submission_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.CheckConstraint(condition=models.Q(('fee_total__gte', 0)), name='grading_submission_fee_nonnegative'),
        ),
        migrations.AddConstraint(
            model_name='submissionevent',
            constraint=models.UniqueConstraint(fields=('submission', 'revision'), name='grading_submission_event_revision'),
        ),
    ]
