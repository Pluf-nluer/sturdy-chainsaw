# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('buying_requests', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='buyingrequest',
            options={'permissions': [('moderate_buying_messages', 'Hide and restore buying messages with independent audit')]},
        ),
        migrations.AddField(
            model_name='buyingrequest',
            name='is_hidden',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='buyingrequest',
            name='moderation_reason',
            field=models.CharField(blank=True, max_length=24),
        ),
        migrations.AddField(
            model_name='buyingrequest',
            name='moderation_revision',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='sellerproposal',
            name='is_hidden',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='sellerproposal',
            name='moderation_reason',
            field=models.CharField(blank=True, max_length=24),
        ),
        migrations.AddField(
            model_name='sellerproposal',
            name='moderation_revision',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.CreateModel(
            name='BuyingMessageModerationEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(max_length=16)),
                ('target_id', models.PositiveBigIntegerField()),
                ('report_reference', models.PositiveBigIntegerField(blank=True, null=True)),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('previous_hidden', models.BooleanField()),
                ('hidden', models.BooleanField()),
                ('reason', models.CharField(max_length=24)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [models.Index(fields=['kind', 'target_id', '-id'], name='buy_moderation_history'), models.Index(fields=['created_at'], name='buy_moderation_retention')],
                'constraints': [models.UniqueConstraint(fields=('actor', 'client_reference'), name='buy_moderation_actor_nonce'), models.UniqueConstraint(fields=('kind', 'target_id', 'revision'), name='buy_moderation_source_revision'), models.CheckConstraint(condition=models.Q(('revision__gt', 0), ('target_id__gt', 0)), name='buy_moderation_positive_ids'), models.CheckConstraint(condition=models.Q(models.Q(('kind', 'BUYING_REQUEST'), ('report_reference__isnull', True)), models.Q(('kind', 'SELLER_PROPOSAL'), ('report_reference__gt', 0), ('report_reference__isnull', False)), _connector='OR'), name='buy_moderation_source_valid'), models.CheckConstraint(condition=models.Q(('previous_hidden', models.F('hidden')), _negated=True), name='buy_moderation_changed')],
            },
        ),
    ]
