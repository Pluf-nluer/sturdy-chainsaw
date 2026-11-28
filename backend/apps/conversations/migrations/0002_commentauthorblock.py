# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('conversations', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='CommentAuthorBlock',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source_comment_id_snapshot', models.PositiveBigIntegerField()),
                ('client_reference', models.UUIDField()),
                ('status', models.CharField(default='ACTIVE', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('withdrawn_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comment_author_blocks', to=settings.AUTH_USER_MODEL)),
                ('source_comment', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, to='conversations.productcomment')),
                ('target', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='incoming_comment_blocks', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('owner', 'client_reference'), name='comment_block_owner_nonce'), models.UniqueConstraint(condition=models.Q(('status', 'ACTIVE')), fields=('owner', 'target'), name='comment_block_active_pair'), models.CheckConstraint(condition=models.Q(('owner', models.F('target')), _negated=True), name='comment_block_not_self'), models.CheckConstraint(condition=models.Q(models.Q(('expires_at__isnull', True), ('revision', 1), ('status', 'ACTIVE'), ('withdrawn_at__isnull', True)), models.Q(('expires_at__isnull', False), ('revision', 2), ('status', 'WITHDRAWN'), ('withdrawn_at__isnull', False)), _connector='OR'), name='comment_block_lifecycle')],
            },
        ),
    ]
