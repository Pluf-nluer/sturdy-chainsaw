# SPDX-License-Identifier: AGPL-3.0-only
from django.db import migrations
from django.db.models import Min


def forward(apps, schema_editor):
    addresses = apps.get_model('accounts', 'Address').objects.using(schema_editor.connection.alias)
    defaults = addresses.filter(is_default=True).values('user_id')
    missing = addresses.exclude(user_id__in=defaults).values('user_id').annotate(first_id=Min('id'))
    ids = [row['first_id'] for row in missing.iterator()]
    for start in range(0, len(ids), 500):
        addresses.filter(id__in=ids[start:start + 500]).update(is_default=True)


class Migration(migrations.Migration):
    dependencies = [('accounts', '0009_customer_role')]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
