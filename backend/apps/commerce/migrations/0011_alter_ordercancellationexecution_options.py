# SPDX-License-Identifier: AGPL-3.0-only

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0010_ordercancellationexecution'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='ordercancellationexecution',
            options={'permissions': [('execute_order_cancellations', 'Execute one native cancellation of an unpaid COD buyer order'), ('execute_seller_order_cancellations', 'Execute an approved seller cancellation of a fully owned unpaid COD order')]},
        ),
    ]
