# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0004_batchevent_batchmember_batchproof_gradingbatch_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GradingCase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('kind', models.CharField(max_length=10)),
                ('details', models.TextField()),
                ('context', models.JSONField()),
                ('status', models.CharField(default='OPEN', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('next_update_at', models.DateTimeField(blank=True, null=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='support_cases', to='grading.submission')),
            ],
            options={
                'permissions': [('review_grading_cases', 'Read and review private grading delay and missing-card inquiries')],
            },
        ),
        migrations.CreateModel(
            name='GradingCaseEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(max_length=12)),
                ('reason', models.CharField(max_length=32)),
                ('message', models.TextField(blank=True)),
                ('internal_note', models.TextField(blank=True)),
                ('next_update_at', models.DateTimeField(blank=True, null=True)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('case', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='grading.gradingcase')),
            ],
        ),
        migrations.AddIndex(
            model_name='gradingcase',
            index=models.Index(fields=['owner', '-id'], name='grading_case_owner_page'),
        ),
        migrations.AddIndex(
            model_name='gradingcase',
            index=models.Index(fields=['status', '-id'], name='grading_case_review_page'),
        ),
        migrations.AddConstraint(
            model_name='gradingcase',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='grading_case_owner_reference'),
        ),
        migrations.AddConstraint(
            model_name='gradingcase',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['OPEN', 'IN_REVIEW'])), fields=('submission',), name='grading_one_active_case'),
        ),
        migrations.AddConstraint(
            model_name='gradingcase',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['DELAYED', 'MISSING'])), name='grading_case_kind'),
        ),
        migrations.AddConstraint(
            model_name='gradingcase',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status__in', ['OPEN', 'IN_REVIEW'])), models.Q(('closed_at__isnull', False), ('status__in', ['RESOLVED', 'DISMISSED', 'WITHDRAWN'])), _connector='OR'), name='grading_case_status_closed'),
        ),
        migrations.AddConstraint(
            model_name='gradingcaseevent',
            constraint=models.UniqueConstraint(fields=('case', 'revision'), name='grading_case_event_revision'),
        ),
    ]
