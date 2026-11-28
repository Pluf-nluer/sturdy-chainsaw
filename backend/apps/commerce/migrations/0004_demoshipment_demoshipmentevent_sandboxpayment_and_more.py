# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0003_orderdeliverysnapshot_orderreceiptconfirmation'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='DemoShipment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('carrier', models.CharField(max_length=100)),
                ('tracking_number', models.CharField(blank=True, max_length=255)),
                ('status', models.CharField(default='CREATED', max_length=32)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('placement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='demo_shipments', to='commerce.orderplacement')),
            ],
            options={
                'permissions': [('view_demo_shipments', 'View simulated shipment administration'), ('manage_demo_shipments', 'Create and update simulated shipments')],
            },
        ),
        migrations.CreateModel(
            name='DemoShipmentEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField()),
                ('status', models.CharField(max_length=32)),
                ('location', models.CharField(blank=True, max_length=200)),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('occurred_at', models.DateTimeField()),
                ('recorded_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('shipment', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='commerce.demoshipment')),
            ],
        ),
        migrations.CreateModel(
            name='SandboxPayment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('reference', models.CharField(max_length=32, unique=True)),
                ('merchant_code', models.CharField(max_length=8)),
                ('amount', models.DecimalField(decimal_places=0, max_digits=12)),
                ('payment_url', models.TextField()),
                ('status', models.CharField(default='PENDING', max_length=24)),
                ('response_code', models.CharField(blank=True, max_length=2)),
                ('transaction_status', models.CharField(blank=True, max_length=2)),
                ('transaction_number', models.CharField(blank=True, max_length=15)),
                ('bank_code', models.CharField(blank=True, max_length=20)),
                ('callback_digest', models.CharField(blank=True, max_length=64)),
                ('paid_at', models.DateTimeField(blank=True, null=True)),
                ('callback_at', models.DateTimeField(blank=True, null=True)),
                ('expires_at', models.DateTimeField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('placement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sandbox_payments', to='commerce.orderplacement')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='demoshipment',
            constraint=models.UniqueConstraint(fields=('created_by', 'client_reference'), name='demo_shipment_create_reference'),
        ),
        migrations.AddConstraint(
            model_name='demoshipmentevent',
            constraint=models.UniqueConstraint(fields=('shipment', 'client_reference'), name='demo_shipment_event_reference'),
        ),
        migrations.AddConstraint(
            model_name='demoshipmentevent',
            constraint=models.UniqueConstraint(fields=('shipment', 'revision'), name='demo_shipment_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='sandboxpayment',
            constraint=models.UniqueConstraint(fields=('user', 'client_reference'), name='sandbox_payment_owner_reference'),
        ),
        migrations.AddConstraint(
            model_name='sandboxpayment',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gt', 0)), name='sandbox_payment_positive_amount'),
        ),
        migrations.AddConstraint(
            model_name='sandboxpayment',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'SUCCEEDED', 'FAILED', 'REVIEW_REQUIRED'])), name='sandbox_payment_valid_status'),
        ),
    ]
