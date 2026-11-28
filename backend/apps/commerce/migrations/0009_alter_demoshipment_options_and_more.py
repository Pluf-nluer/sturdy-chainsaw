# SPDX-License-Identifier: AGPL-3.0-only

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0008_alter_orderplacement_options_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='demoshipment',
            options={'permissions': [('view_demo_shipments', 'View simulated shipment administration'), ('manage_demo_shipments', 'Create and update simulated shipments'), ('view_manual_shipments', 'View actual operator shipment records'), ('manage_manual_shipments', 'Create and update actual operator shipment records')]},
        ),
        migrations.AddField(
            model_name='demoshipment',
            name='evidence_reference',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='demoshipment',
            name='mode',
            field=models.CharField(choices=[('DEMO', 'Demo'), ('MANUAL', 'Manual')], default='DEMO', max_length=8),
        ),
        migrations.AddField(
            model_name='demoshipmentevent',
            name='evidence_reference',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='sellerorderwork',
            name='mode',
            field=models.CharField(choices=[('DEMO', 'Demo'), ('MANUAL', 'Manual')], default='DEMO', max_length=8),
        ),
        migrations.AddConstraint(
            model_name='demoshipment',
            constraint=models.CheckConstraint(condition=models.Q(('mode__in', ['DEMO', 'MANUAL'])), name='demoshipment_valid_mode'),
        ),
        migrations.AddConstraint(
            model_name='demoshipment',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('evidence_reference__isnull', True), ('mode', 'DEMO')), models.Q(('evidence_reference__isnull', False), ('mode', 'MANUAL')), _connector='OR'), name='shipment_mode_evidence'),
        ),
        migrations.AddConstraint(
            model_name='sellerorderwork',
            constraint=models.CheckConstraint(condition=models.Q(('mode__in', ['DEMO', 'MANUAL'])), name='sellerorderwork_valid_mode'),
        ),
    ]
