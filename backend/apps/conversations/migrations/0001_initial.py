# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('catalog', '0002_managedproduct'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ProductComment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('body', models.TextField(blank=True, max_length=5000)),
                ('status', models.CharField(choices=[('PENDING', 'Pending moderation'), ('PUBLISHED', 'Published'), ('HIDDEN', 'Hidden'), ('DELETED', 'Deleted')], default='PENDING', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='product_comments', to=settings.AUTH_USER_MODEL)),
                ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='replies', to='conversations.productcomment')),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='comments', to='catalog.managedproduct')),
            ],
            options={
                'permissions': [('moderate_product_comments', 'Review, publish, hide and redact product comments')],
            },
        ),
        migrations.CreateModel(
            name='CommentModerationEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('previous_status', models.CharField(max_length=12)),
                ('status', models.CharField(max_length=12)),
                ('revision', models.PositiveIntegerField()),
                ('reason', models.CharField(max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='comment_moderation_actions', to=settings.AUTH_USER_MODEL)),
                ('comment', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='moderation_events', to='conversations.productcomment')),
            ],
        ),
        migrations.AddIndex(
            model_name='productcomment',
            index=models.Index(fields=['product', 'parent', 'status', 'id'], name='comment_public_page'),
        ),
        migrations.AddIndex(
            model_name='productcomment',
            index=models.Index(fields=['author', '-id'], name='comment_author_page'),
        ),
        migrations.AddIndex(
            model_name='productcomment',
            index=models.Index(fields=['status', '-id'], name='comment_moderation_page'),
        ),
        migrations.AddConstraint(
            model_name='productcomment',
            constraint=models.UniqueConstraint(fields=('author', 'client_reference'), name='comment_author_retry_unique'),
        ),
        migrations.AddConstraint(
            model_name='productcomment',
            constraint=models.CheckConstraint(condition=models.Q(('revision__gt', 0)), name='comment_revision_positive'),
        ),
        migrations.AddConstraint(
            model_name='productcomment',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'PUBLISHED', 'HIDDEN', 'DELETED'])), name='comment_status_valid'),
        ),
        migrations.AddConstraint(
            model_name='productcomment',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('status', 'DELETED'), _negated=True), ('body', ''), _connector='OR'), name='comment_deleted_body_empty'),
        ),
        migrations.AddIndex(
            model_name='commentmoderationevent',
            index=models.Index(fields=['comment', '-id'], name='comment_history_page'),
        ),
        migrations.AddConstraint(
            model_name='commentmoderationevent',
            constraint=models.UniqueConstraint(fields=('comment', 'revision'), name='comment_decision_revision_unique'),
        ),
    ]
