# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0008_alter_gradingresult_options_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='gradingreturnrequest',
            options={'permissions': [('manage_grading_returns', 'Read private grading demo return addresses and report demo journeys'), ('manage_manual_grading_returns', 'Read and process actual manual grading returns')]},
        ),
        migrations.AddField(
            model_name='gradingreturnevent',
            name='evidence_reference',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='gradingreturnrequest',
            name='mode',
            field=models.CharField(choices=[('DEMO', 'Demo'), ('MANUAL', 'Manual')], default='DEMO', max_length=8),
        ),
        migrations.AddConstraint(
            model_name='gradingreturnrequest',
            constraint=models.CheckConstraint(condition=models.Q(('mode__in', ['DEMO', 'MANUAL'])), name='gradingreturnrequest_valid_mode'),
        ),
    ]
