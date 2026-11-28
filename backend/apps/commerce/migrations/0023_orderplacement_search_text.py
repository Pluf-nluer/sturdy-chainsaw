# SPDX-License-Identifier: AGPL-3.0-only
"""Build private search from existing order snapshots without native reads."""
import unicodedata
from django.db import migrations, models


def backfill(apps, schema_editor):
    Order = apps.get_model('commerce', 'OrderPlacement')
    database = schema_editor.connection.alias
    batch = []
    for row in Order.objects.using(database).only('id', 'snapshot').iterator(chunk_size=500):
        snapshot = row.snapshot if isinstance(row.snapshot, dict) else {}
        values = [snapshot.get('number', '')]
        for line in snapshot.get('lines', []) or []:
            if isinstance(line, dict):
                values.extend(line.get(key, '') for key in ('product_name', 'variant_name', 'sku'))
        row.search_text = unicodedata.normalize('NFC', '\n'.join(v for v in values if isinstance(v, str)))
        batch.append(row)
        if len(batch) == 500:
            Order.objects.using(database).bulk_update(batch, ['search_text'])
            batch.clear()
    if batch:
        Order.objects.using(database).bulk_update(batch, ['search_text'])


class Migration(migrations.Migration):
    dependencies = [('commerce', '0022_expand_cancellation_event_reason')]
    operations = [
        migrations.AddField(model_name='orderplacement', name='search_text', field=models.TextField(default='', blank=True, editable=False)),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
