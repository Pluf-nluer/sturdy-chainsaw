# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0007_gradingreturnrequest_gradingreturnevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='gradingresult',
            options={'permissions': [('record_grading_results', 'Record demo and read private grading return reports'), ('record_manual_grading_results', 'Record actual manually checked grading return reports')]},
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='evidence_reference',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='mode',
            field=models.CharField(choices=[('DEMO', 'Demo'), ('MANUAL', 'Manual')], default='DEMO', max_length=8),
        ),
        migrations.AddField(
            model_name='gradingresult',
            name='records_checked',
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name='gradingresult',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('evidence_reference__isnull', True), ('mode', 'DEMO'), ('records_checked', False)), models.Q(('evidence_reference__isnull', False), ('mode', 'MANUAL'), ('records_checked', True)), _connector='OR'), name='grading_result_mode_evidence'),
        ),
    ]
