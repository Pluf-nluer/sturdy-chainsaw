# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


def populate_active_counts(apps, schema_editor):
    session = apps.get_model('auctions', 'DemoAuctionSession')
    session.objects.using(schema_editor.connection.alias).update(active_bid_count=models.F('bid_count'))


class Migration(migrations.Migration):

    dependencies = [
        ('auctions', '0003_demoauctionsession_demoauctionparticipant_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='DemoBidWithdrawalEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=12)),
                ('revision', models.PositiveIntegerField()),
                ('session_revision', models.PositiveIntegerField()),
                ('demo_leader_alias', models.UUIDField(null=True)),
                ('demo_amount', models.DecimalField(decimal_places=2, max_digits=18, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name='DemoBidWithdrawalRequest',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('reason', models.CharField(max_length=24)),
                ('details', models.CharField(max_length=2000)),
                ('evidence_reference', models.UUIDField(blank=True, null=True)),
                ('context', models.JSONField()),
                ('status', models.CharField(default='PENDING', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('decision_message', models.CharField(blank=True, max_length=2000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'permissions': [('view_demo_bid_withdrawals', 'View private local bid-withdrawal inquiries'), ('review_demo_bid_withdrawals', 'Review local simulated bid-withdrawal requests')],
            },
        ),
        migrations.RemoveConstraint(
            model_name='demoauctionsession',
            name='demo_auction_leader_consistent',
        ),
        migrations.AddField(
            model_name='demoauctionbid',
            name='withdrawn_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='demoauctionsession',
            name='active_bid_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.RunPython(populate_active_counts, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='demoauctionsession',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('active_bid_count', 0), ('highest_amount__isnull', True), ('leader_alias__isnull', True)), models.Q(('active_bid_count__gt', 0), ('highest_amount__gt', 0), ('highest_amount__isnull', False), ('leader_alias__isnull', False)), _connector='OR'), name='demo_auction_leader_consistent'),
        ),
        migrations.AddConstraint(
            model_name='demoauctionsession',
            constraint=models.CheckConstraint(condition=models.Q(('active_bid_count__lte', models.F('bid_count'))), name='demo_active_bids_within_attempts'),
        ),
        migrations.AddField(
            model_name='demobidwithdrawalevent',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='demobidwithdrawalrequest',
            name='bid',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='withdrawal_requests', to='auctions.demoauctionbid'),
        ),
        migrations.AddField(
            model_name='demobidwithdrawalrequest',
            name='requester',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='demobidwithdrawalrequest',
            name='session',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='withdrawal_requests', to='auctions.demoauctionsession'),
        ),
        migrations.AddField(
            model_name='demobidwithdrawalevent',
            name='request',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='auctions.demobidwithdrawalrequest'),
        ),
        migrations.AddConstraint(
            model_name='demobidwithdrawalrequest',
            constraint=models.UniqueConstraint(fields=('requester', 'client_reference'), name='demo_withdrawal_request_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demobidwithdrawalrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'PENDING')), fields=('bid',), name='demo_one_pending_bid_withdrawal'),
        ),
        migrations.AddConstraint(
            model_name='demobidwithdrawalrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('revision', 1), ('status', 'PENDING')), models.Q(('closed_at__isnull', False), ('revision', 2), ('status__in', ['APPROVED', 'REJECTED', 'WITHDRAWN'])), _connector='OR'), name='demo_withdrawal_lifecycle'),
        ),
        migrations.AddConstraint(
            model_name='demobidwithdrawalevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='demo_withdrawal_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='demobidwithdrawalevent',
            constraint=models.UniqueConstraint(fields=('request', 'revision'), name='demo_withdrawal_event_revision'),
        ),
    ]
