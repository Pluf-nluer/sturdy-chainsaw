# SPDX-License-Identifier: AGPL-3.0-only
from django.db import migrations, models


def forward(apps, schema_editor):
    apps.get_model('accounts', 'User').objects.using(schema_editor.connection.alias).filter(role='BUYER').update(role='CUSTOMER')


def backward(apps, schema_editor):
    apps.get_model('accounts', 'User').objects.using(schema_editor.connection.alias).filter(role='CUSTOMER').update(role='BUYER')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0008_identityevidenceimage_identityevidencecontent_and_more')]
    operations = [
        migrations.RunPython(forward, backward, hints={'model_name': 'user'}),
        migrations.AlterField(model_name='user', name='role', field=models.CharField(
            choices=[('CUSTOMER','Customer'),('SELLER','Seller'),('ADMIN','Admin')], default='CUSTOMER', max_length=10)),
    ]
