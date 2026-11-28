# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commerce', '0012_codcollection_codcollectionevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='CodNativePosting',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('collection_revision', models.PositiveIntegerField()),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('correlation_reference', models.UUIDField(unique=True)),
                ('evidence_reference', models.UUIDField()),
                ('internal_note', models.TextField(blank=True)),
                ('state', models.CharField(default='SUBMITTING', max_length=16)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('confirmation_source', models.CharField(blank=True, max_length=16)),
                ('confirmed_at', models.DateTimeField(blank=True, null=True)),
                ('verified_native_updated_at', models.DateTimeField(blank=True, null=True)),
                ('verified_observed_at', models.DateTimeField(blank=True, null=True)),
                ('last_observed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('collection', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='native_posting', to='commerce.codcollection')),
                ('placement', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='cod_native_posting', to='commerce.orderplacement')),
            ],
            options={
                'permissions': [('post_cod_collections_to_saleor', 'Review another administrator cash record and post one native manual payment')],
            },
        ),
        migrations.CreateModel(
            name='CodNativePostingEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('revision', models.PositiveIntegerField()),
                ('state', models.CharField(max_length=16)),
                ('source', models.CharField(max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('posting', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='commerce.codnativeposting')),
            ],
        ),
        migrations.AddConstraint(
            model_name='codnativeposting',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='cod_posting_actor_reference'),
        ),
        migrations.AddConstraint(
            model_name='codnativeposting',
            constraint=models.CheckConstraint(condition=models.Q(('collection_revision__gt', 0), ('revision__gt', 0)), name='cod_posting_positive_revision'),
        ),
        migrations.AddConstraint(
            model_name='codnativeposting',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('confirmation_source', ''), ('confirmed_at__isnull', True), ('state__in', ['SUBMITTING', 'UNKNOWN'])), models.Q(('confirmation_source__in', ['SALEOR_RESPONSE', 'SALEOR_READ']), ('confirmed_at__isnull', False), ('state', 'CONFIRMED')), _connector='OR'), name='cod_posting_confirmation'),
        ),
        migrations.AddConstraint(
            model_name='codnativeposting',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('verified_native_updated_at__isnull', True), ('verified_observed_at__isnull', True)), models.Q(('state', 'CONFIRMED'), ('verified_native_updated_at__isnull', False), ('verified_observed_at__isnull', False)), _connector='OR'), name='cod_posting_proof_pair'),
        ),
        migrations.AddConstraint(
            model_name='codnativepostingevent',
            constraint=models.UniqueConstraint(fields=('posting', 'revision'), name='cod_posting_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='codnativepostingevent',
            constraint=models.CheckConstraint(condition=models.Q(('revision__gt', 0), ('source__in', ['CXTRA_LOCAL', 'SALEOR_RESPONSE', 'SALEOR_READ']), ('state__in', ['SUBMITTING', 'UNKNOWN', 'CONFIRMED'])), name='cod_posting_event_valid'),
        ),
    ]
