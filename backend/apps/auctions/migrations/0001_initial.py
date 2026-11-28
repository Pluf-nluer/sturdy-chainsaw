# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('catalog', '0004_sellerreview_entitlement_sellerreview_store_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AuctionPlan',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('configuration', models.JSONField()),
                ('product_snapshot', models.JSONField()),
                ('status', models.CharField(default='DRAFT', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='catalog.managedproduct')),
            ],
            options={
                'permissions': [('view_auction_plans', 'View private demo auction configuration proposals'), ('review_auction_plans', 'Review demo auction configuration without opening bidding')],
            },
        ),
        migrations.CreateModel(
            name='AuctionPlanEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('action', models.CharField(max_length=16)),
                ('status', models.CharField(max_length=12)),
                ('revision', models.PositiveIntegerField()),
                ('configuration', models.JSONField()),
                ('product_snapshot', models.JSONField()),
                ('message', models.CharField(blank=True, max_length=2000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('plan', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='auctions.auctionplan')),
            ],
        ),
        migrations.AddConstraint(
            model_name='auctionplan',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['DRAFT', 'NEEDS_INFO', 'SUBMITTED', 'APPROVED'])), fields=('product',), name='auction_one_open_plan_product'),
        ),
        migrations.AddConstraint(
            model_name='auctionplan',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('expires_at__isnull', True), ('status__in', ['DRAFT', 'NEEDS_INFO', 'SUBMITTED', 'APPROVED'])), models.Q(('closed_at__isnull', False), ('expires_at__isnull', False), ('status__in', ['CANCELLED', 'REJECTED'])), _connector='OR'), name='auction_plan_status_closed'),
        ),
        migrations.AddConstraint(
            model_name='auctionplanevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='auction_plan_actor_nonce'),
        ),
        migrations.AddConstraint(
            model_name='auctionplanevent',
            constraint=models.UniqueConstraint(fields=('plan', 'revision'), name='auction_plan_event_revision'),
        ),
    ]
