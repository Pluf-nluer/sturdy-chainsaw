# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0009_alter_demoshipment_options_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='OrderCancellationExecution',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('state', models.CharField(default='SUBMITTING', max_length=16)),
                ('confirmation_source', models.CharField(blank=True, max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('placement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='cancellation_execution', to='commerce.orderplacement')),
                ('request', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='executions', to='commerce.ordercancellationrequest')),
            ],
            options={
                'permissions': [('execute_order_cancellations', 'Execute one native cancellation of an unpaid COD buyer order')],
                'constraints': [models.UniqueConstraint(fields=('actor', 'client_reference'), name='cancel_execution_reference'), models.CheckConstraint(condition=models.Q(('state__in', ['SUBMITTING', 'UNKNOWN', 'CONFIRMED', 'REJECTED'])), name='cancel_execution_state'), models.CheckConstraint(condition=models.Q(models.Q(('confirmation_source__in', ['SALEOR_RESPONSE', 'SALEOR_READ']), ('state', 'CONFIRMED')), models.Q(('confirmation_source', ''), ('state__in', ['SUBMITTING', 'UNKNOWN', 'REJECTED'])), _connector='OR'), name='cancel_execution_confirmation')],
            },
        ),
    ]
