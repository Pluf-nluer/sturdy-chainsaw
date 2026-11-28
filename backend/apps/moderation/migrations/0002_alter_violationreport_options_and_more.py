# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('moderation', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='violationreport',
            options={'permissions': [('review_violation_reports', 'Read private reports and record moderation decisions'), ('review_certificate_reports', 'Read and review owner-shared private certificate reports')]},
        ),
        migrations.RemoveConstraint(
            model_name='violationreport',
            name='report_kind_valid',
        ),
        migrations.AddField(
            model_name='violationreport',
            name='private_expires_at',
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name='violationreport',
            name='source_actor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='source_violation_reports', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='violationreport',
            name='source_context',
            field=models.JSONField(default=dict),
        ),
        migrations.AlterField(
            model_name='violationreport',
            name='target_kind',
            field=models.CharField(choices=[('PRODUCT', 'Product'), ('COMMENT', 'Public comment'), ('STORE', 'Store and seller conduct'), ('USER', 'User conduct from a public source'), ('CERTIFICATE', 'Owner-shared grading certificate allegation')], max_length=16),
        ),
        migrations.AddConstraint(
            model_name='violationreport',
            constraint=models.CheckConstraint(condition=models.Q(('target_kind__in', ['PRODUCT', 'COMMENT', 'STORE', 'USER', 'CERTIFICATE'])), name='report_kind_valid'),
        ),
        migrations.AddConstraint(
            model_name='violationreport',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('private_expires_at__isnull', False), ('target_kind', 'CERTIFICATE')), models.Q(models.Q(('target_kind', 'CERTIFICATE'), _negated=True), ('private_expires_at__isnull', True)), _connector='OR'), name='report_certificate_expiry'),
        ),
    ]
