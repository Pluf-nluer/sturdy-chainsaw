# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='store',
            options={'permissions': [('manage_store_status', 'Suspend and reinstate stores with versioned status audit')]},
        ),
        migrations.AddField(
            model_name='store',
            name='status_revision',
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
        migrations.CreateModel(
            name='StoreStatusEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField(blank=True, null=True)),
                ('digest', models.CharField(blank=True, max_length=64)),
                ('source', models.CharField(max_length=20)),
                ('previous_active', models.BooleanField()),
                ('previous_suspended', models.BooleanField()),
                ('active', models.BooleanField()),
                ('suspended', models.BooleanField()),
                ('reason', models.CharField(max_length=24)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('store', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='status_events', to='stores.store')),
            ],
            options={
                'indexes': [models.Index(fields=['store', '-id'], name='store_status_history'), models.Index(fields=['created_at'], name='store_status_retention')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('client_reference__isnull', False)), fields=('actor', 'client_reference'), name='store_status_actor_nonce'), models.UniqueConstraint(fields=('store', 'revision'), name='store_status_revision'), models.CheckConstraint(condition=models.Q(('revision__gt', 0)), name='store_status_positive_revision'), models.CheckConstraint(condition=models.Q(('previous_active', models.F('active')), ('previous_suspended', models.F('suspended')), _negated=True), name='store_status_changed'), models.CheckConstraint(condition=models.Q(('source__in', ['OWNER', 'ADMIN', 'LEGACY_PROFILE', 'LEGACY_ADMIN'])), name='store_status_source_valid')],
            },
        ),
    ]
