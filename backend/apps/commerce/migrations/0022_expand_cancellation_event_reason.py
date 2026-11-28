# SPDX-License-Identifier: AGPL-3.0-only
"""Preserve complete admin action codes and prevent a lossy reverse migration."""
from django.db import migrations, models
from django.db.models.functions import Length


def guard_reason_width(apps, schema_editor):
    """Refuse to shorten a column containing longer audit values; never truncate."""
    Event = apps.get_model('commerce', 'OrderCancellationEvent')
    if Event.objects.using(schema_editor.connection.alias).annotate(reason_length=Length('reason')).filter(reason_length__gt=32).exists():
        raise RuntimeError('Cannot shorten cancellation event reasons while longer audit values exist. Keep the expanded field; do not truncate audit history.')


class Migration(migrations.Migration):
    dependencies = [('commerce', '0021_orderreceiptconfirmation_review_window_days')]
    operations = [
        migrations.AlterField(model_name='ordercancellationevent', name='reason', field=models.CharField(max_length=64)),
        # Reverse operations run in reverse order: check before the narrowing DDL.
        migrations.RunPython(migrations.RunPython.noop, guard_reason_width),
    ]
