# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('auctions', '0002_auctionpreview_auctionpreviewevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='DemoAuctionSession',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('preview_reference', models.UUIDField(unique=True)),
                ('client_reference', models.UUIDField()),
                ('configuration', models.JSONField()),
                ('product_snapshot', models.JSONField()),
                ('plan_revision', models.PositiveIntegerField()),
                ('preview_revision', models.PositiveIntegerField()),
                ('limits', models.JSONField()),
                ('terms_digest', models.CharField(max_length=64)),
                ('status', models.CharField(default='SCHEDULED', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('bid_count', models.PositiveIntegerField(default=0)),
                ('highest_amount', models.DecimalField(decimal_places=2, max_digits=18, null=True)),
                ('leader_alias', models.UUIDField(null=True)),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField()),
                ('expires_at', models.DateTimeField(db_index=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'permissions': [('manage_auction_simulations', 'Open and close local-only auction simulations'), ('record_demo_auction_guarantees', 'Record and release simulated guarantees without PSP verification'), ('view_auction_simulations', 'Read private local auction simulation participants and audit')],
            },
        ),
        migrations.CreateModel(
            name='DemoAuctionParticipant',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_reference', models.UUIDField()),
                ('terms_digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('guarantee_status', models.CharField(default='NONE', max_length=12)),
                ('guarantee_amount', models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ('guarantee_expires_at', models.DateTimeField(null=True)),
                ('bid_count', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='participants', to='auctions.demoauctionsession')),
            ],
        ),
        migrations.CreateModel(
            name='DemoAuctionEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('status', models.CharField(max_length=12)),
                ('revision', models.PositiveIntegerField()),
                ('digest', models.CharField(max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='auctions.demoauctionsession')),
            ],
        ),
        migrations.CreateModel(
            name='DemoAuctionBid',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('amount', models.DecimalField(decimal_places=2, max_digits=18)),
                ('sequence', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('participant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bids', to='auctions.demoauctionparticipant')),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bids', to='auctions.demoauctionsession')),
            ],
        ),
        migrations.CreateModel(
            name='DemoGuaranteeEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=12)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=18)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('participant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='guarantee_events', to='auctions.demoauctionparticipant')),
            ],
        ),
        migrations.AddConstraint(
            model_name='demoauctionsession',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='demo_auction_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionsession',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['SCHEDULED', 'OPEN', 'CLOSED', 'CANCELLED'])), name='demo_auction_session_status'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionsession',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('bid_count', 0), ('highest_amount__isnull', True), ('leader_alias__isnull', True)), models.Q(('bid_count__gt', 0), ('highest_amount__gt', 0), ('highest_amount__isnull', False), ('leader_alias__isnull', False)), _connector='OR'), name='demo_auction_leader_consistent'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionparticipant',
            constraint=models.UniqueConstraint(fields=('user', 'client_reference'), name='demo_participant_user_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionparticipant',
            constraint=models.UniqueConstraint(fields=('session', 'user'), name='demo_participant_session_user'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionparticipant',
            constraint=models.CheckConstraint(condition=models.Q(('guarantee_status__in', ['NONE', 'CONFIRMED', 'RELEASED'])), name='demo_guarantee_status'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionparticipant',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('guarantee_amount', 0), ('guarantee_expires_at__isnull', True), ('guarantee_status__in', ['NONE', 'RELEASED'])), models.Q(('guarantee_amount__gt', 0), ('guarantee_expires_at__isnull', False), ('guarantee_status', 'CONFIRMED')), _connector='OR'), name='demo_guarantee_consistent'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='demo_session_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionevent',
            constraint=models.UniqueConstraint(fields=('session', 'revision'), name='demo_session_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionbid',
            constraint=models.UniqueConstraint(fields=('user', 'client_reference'), name='demo_bid_user_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionbid',
            constraint=models.UniqueConstraint(fields=('session', 'sequence'), name='demo_bid_sequence'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionbid',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gt', 0), ('sequence__gt', 0)), name='demo_bid_positive'),
        ),
        migrations.AddConstraint(
            model_name='demoguaranteeevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='demo_guarantee_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demoguaranteeevent',
            constraint=models.UniqueConstraint(fields=('participant', 'revision'), name='demo_guarantee_event_revision'),
        ),
    ]
