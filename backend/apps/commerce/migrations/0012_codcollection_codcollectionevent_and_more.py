# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0011_alter_ordercancellationexecution_options'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='CodCollection',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(default='RECORDED', max_length=16)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('amount', models.DecimalField(decimal_places=6, max_digits=24)),
                ('currency', models.CharField(max_length=3)),
                ('collected_at', models.DateTimeField()),
                ('evidence_reference', models.UUIDField()),
                ('native_updated_at', models.DateTimeField()),
                ('message', models.TextField()),
                ('voided_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('placement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='cod_collection', to='commerce.orderplacement')),
                ('receipt', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='commerce.orderreceiptconfirmation')),
                ('recorded_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'permissions': [('view_cod_collections', 'View actual COD cash collection records'), ('record_cod_collections', 'Record actual full-order COD cash collection'), ('void_cod_collections', 'Correct an incorrect COD cash entry recorded by another administrator')],
            },
        ),
        migrations.CreateModel(
            name='CodCollectionEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('revision', models.PositiveIntegerField()),
                ('status', models.CharField(max_length=16)),
                ('amount', models.DecimalField(decimal_places=6, max_digits=24)),
                ('currency', models.CharField(max_length=3)),
                ('collected_at', models.DateTimeField()),
                ('evidence_reference', models.UUIDField()),
                ('message', models.TextField()),
                ('internal_note', models.TextField(blank=True)),
                ('native_updated_at', models.DateTimeField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('collection', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='commerce.codcollection')),
            ],
        ),
        migrations.AddConstraint(
            model_name='codcollection',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gt', 0), ('revision__gt', 0)), name='cod_collection_positive'),
        ),
        migrations.AddConstraint(
            model_name='codcollection',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('status', 'RECORDED'), ('voided_at__isnull', True)), models.Q(('status', 'VOIDED'), ('voided_at__isnull', False)), _connector='OR'), name='cod_collection_state'),
        ),
        migrations.AddConstraint(
            model_name='codcollectionevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='cod_event_actor_reference'),
        ),
        migrations.AddConstraint(
            model_name='codcollectionevent',
            constraint=models.UniqueConstraint(fields=('collection', 'revision'), name='cod_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='codcollectionevent',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gt', 0), ('revision__gt', 0), ('status__in', ['RECORDED', 'VOIDED'])), name='cod_event_valid'),
        ),
    ]
