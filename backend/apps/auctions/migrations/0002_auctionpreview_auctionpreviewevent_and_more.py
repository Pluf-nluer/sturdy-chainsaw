# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('auctions', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AuctionPreview',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('plan_revision', models.PositiveIntegerField()),
                ('configuration', models.JSONField()),
                ('product_snapshot', models.JSONField()),
                ('title', models.CharField(max_length=250)),
                ('currency', models.CharField(max_length=3)),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField(db_index=True)),
                ('status', models.CharField(default='PUBLISHED', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('plan', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='preview', to='auctions.auctionplan')),
            ],
            options={
                'permissions': [('view_auction_previews', 'View private demo auction preview history'), ('moderate_auction_previews', 'Remove published demo auction previews')],
            },
        ),
        migrations.CreateModel(
            name='AuctionPreviewEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=12)),
                ('reason', models.CharField(blank=True, max_length=20)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('preview', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='auctions.auctionpreview')),
            ],
        ),
        migrations.CreateModel(
            name='AuctionPreviewFollow',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('withdrawn_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('preview', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='follows', to='auctions.auctionpreview')),
            ],
        ),
        migrations.AddConstraint(
            model_name='auctionpreview',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PUBLISHED', 'WITHDRAWN', 'HIDDEN'])), name='auction_preview_status'),
        ),
        migrations.AddConstraint(
            model_name='auctionpreviewevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='auction_preview_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='auctionpreviewevent',
            constraint=models.UniqueConstraint(fields=('preview', 'revision'), name='auction_preview_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='auctionpreviewfollow',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='auction_follow_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='auctionpreviewfollow',
            constraint=models.UniqueConstraint(condition=models.Q(('active', True)), fields=('owner', 'preview'), name='auction_follow_active_pair'),
        ),
        migrations.AddConstraint(
            model_name='auctionpreviewfollow',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('active', True), ('expires_at__isnull', True), ('withdrawn_at__isnull', True)), models.Q(('active', False), ('expires_at__isnull', False), ('withdrawn_at__isnull', False)), _connector='OR'), name='auction_follow_lifecycle'),
        ),
    ]
