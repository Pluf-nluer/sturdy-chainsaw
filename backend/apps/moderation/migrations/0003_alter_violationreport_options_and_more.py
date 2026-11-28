# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('moderation', '0002_alter_violationreport_options_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='violationreport',
            options={'permissions': [('review_violation_reports', 'Read private reports and record moderation decisions'), ('review_certificate_reports', 'Read and review owner-shared private certificate reports'), ('review_proposal_reports', 'Read and review recipient-shared private proposal reports')]},
        ),
        migrations.RemoveConstraint(
            model_name='violationreport',
            name='report_kind_valid',
        ),
        migrations.RemoveConstraint(
            model_name='violationreport',
            name='report_certificate_expiry',
        ),
        migrations.AlterField(
            model_name='violationreport',
            name='target_kind',
            field=models.CharField(choices=[('PRODUCT', 'Product'), ('COMMENT', 'Public comment'), ('STORE', 'Store and seller conduct'), ('USER', 'User conduct from a public source'), ('CERTIFICATE', 'Owner-shared grading certificate allegation'), ('BUYING_REQUEST', 'Public buying request'), ('SELLER_PROPOSAL', 'Recipient-shared private seller proposal')], max_length=16),
        ),
        migrations.AddConstraint(
            model_name='violationreport',
            constraint=models.CheckConstraint(condition=models.Q(('target_kind__in', ['PRODUCT', 'COMMENT', 'STORE', 'USER', 'CERTIFICATE', 'BUYING_REQUEST', 'SELLER_PROPOSAL'])), name='report_kind_valid'),
        ),
        migrations.AddConstraint(
            model_name='violationreport',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('private_expires_at__isnull', False), ('target_kind__in', ['CERTIFICATE', 'SELLER_PROPOSAL'])), models.Q(models.Q(('target_kind__in', ['CERTIFICATE', 'SELLER_PROPOSAL']), _negated=True), ('private_expires_at__isnull', True)), _connector='OR'), name='report_private_expiry'),
        ),
    ]
