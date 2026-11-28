# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('stores', '0004_alter_store_options_store_status_revision_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SellerApplicationEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField(blank=True, null=True)),
                ('digest', models.CharField(blank=True, max_length=64)),
                ('action', models.CharField(max_length=20)),
                ('previous_status', models.CharField(blank=True, max_length=20)),
                ('status', models.CharField(max_length=20)),
                ('message', models.TextField(blank=True)),
                ('revision', models.PositiveIntegerField()),
                ('submission_version', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.AddField(
            model_name='sellerapplication',
            name='revision',
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name='sellerapplication',
            name='submission_version',
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddConstraint(
            model_name='sellerapplication',
            constraint=models.CheckConstraint(condition=models.Q(('revision__gt', 0), ('submission_version__gt', 0), ('submission_version__lte', models.F('revision'))), name='seller_application_versions_valid'),
        ),
        migrations.AddField(
            model_name='sellerapplicationevent',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='sellerapplicationevent',
            name='application',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='stores.sellerapplication'),
        ),
        migrations.AddIndex(
            model_name='sellerapplicationevent',
            index=models.Index(fields=['application', '-id'], name='seller_application_history'),
        ),
        migrations.AddIndex(
            model_name='sellerapplicationevent',
            index=models.Index(fields=['created_at'], name='seller_application_retention'),
        ),
        migrations.AddConstraint(
            model_name='sellerapplicationevent',
            constraint=models.UniqueConstraint(fields=('application', 'revision'), name='seller_application_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='sellerapplicationevent',
            constraint=models.UniqueConstraint(condition=models.Q(('client_reference__isnull', False)), fields=('actor', 'client_reference'), name='seller_application_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='sellerapplicationevent',
            constraint=models.CheckConstraint(condition=models.Q(('revision__gt', 0), ('submission_version__gt', 0)), name='seller_application_event_positive'),
        ),
        migrations.AddConstraint(
            model_name='sellerapplicationevent',
            constraint=models.CheckConstraint(condition=models.Q(('action__in', ['SUBMITTED', 'RESUBMITTED', 'APPROVED', 'REJECTED', 'NEEDS_INFO'])), name='seller_application_event_action'),
        ),
    ]
