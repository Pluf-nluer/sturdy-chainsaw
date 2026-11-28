# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0005_gradingcase_gradingcaseevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GradingResult',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('version', models.PositiveIntegerField()),
                ('submission_revision', models.PositiveIntegerField()),
                ('payload', models.JSONField()),
                ('unresolved_issues', models.JSONField(default=list)),
                ('internal_note', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'permissions': [('record_grading_results', 'Record and read private operator-demo grading return reports')],
            },
        ),
        migrations.CreateModel(
            name='GradingResultDecision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('decision', models.CharField(max_length=10)),
                ('requested_action', models.CharField(blank=True, max_length=24)),
                ('message', models.TextField(blank=True)),
                ('submission_revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.RemoveConstraint(
            model_name='submission',
            name='grading_submission_valid_status',
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['SUBMITTED', 'IN_REVIEW', 'READY_TO_SEND', 'REJECTED', 'CANCELLED', 'RECEIPT_REVIEW', 'RECEIPT_DISPUTED', 'RECEIPT_CONFIRMED', 'BATCHED', 'SENT_TO_GRADER', 'AT_GRADER', 'RESULT_REVIEW', 'RESULT_DISPUTED', 'RESULT_CONFIRMED'])), name='grading_submission_valid_status'),
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='member',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.batchmember'),
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='recorded_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='submission',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='grading_results', to='grading.submission'),
        ),
        migrations.AddField(
            model_name='submissionevent',
            name='result',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='grading.gradingresult'),
        ),
        migrations.AddField(
            model_name='gradingresultdecision',
            name='owner',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='gradingresultdecision',
            name='result',
            field=models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='owner_decision', to='grading.gradingresult'),
        ),
        migrations.AddConstraint(
            model_name='gradingresult',
            constraint=models.UniqueConstraint(fields=('submission', 'client_reference'), name='grading_result_reference'),
        ),
        migrations.AddConstraint(
            model_name='gradingresult',
            constraint=models.UniqueConstraint(fields=('submission', 'version'), name='grading_result_version'),
        ),
        migrations.AddConstraint(
            model_name='gradingresult',
            constraint=models.UniqueConstraint(fields=('submission', 'submission_revision'), name='grading_result_revision'),
        ),
        migrations.AddConstraint(
            model_name='gradingresultdecision',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='grading_result_owner_reference'),
        ),
        migrations.AddConstraint(
            model_name='gradingresultdecision',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('decision', 'DISPUTE'), ('requested_action', '')), models.Q(('decision', 'CONFIRM'), ('requested_action__in', ['RETURN_DOMESTIC', 'LIST_FOR_SALE', 'HOLD'])), _connector='OR'), name='grading_result_decision_action'),
        ),
    ]
