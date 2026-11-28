# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0005_managedproduct_expected_currency_and_more'),
        ('grading', '0009_alter_gradingreturnrequest_options_and_more'),
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GradingListingRequest',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('source_revision', models.PositiveIntegerField()),
                ('card_key', models.CharField(max_length=64)),
                ('card_snapshot', models.JSONField()),
                ('terms_snapshot', models.JSONField()),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('title', models.CharField(max_length=250)),
                ('price', models.DecimalField(decimal_places=3, max_digits=16)),
                ('currency', models.CharField(max_length=3)),
                ('condition', models.CharField(max_length=20)),
                ('language', models.CharField(max_length=20)),
                ('seller_note', models.CharField(blank=True, max_length=1000)),
                ('status', models.CharField(default='PENDING', max_length=12)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('private_expires_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('redacted_at', models.DateTimeField(blank=True, null=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('product', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='catalog.managedproduct')),
                ('result', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.gradingresult')),
                ('store', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='stores.store')),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='listing_requests', to='grading.submission')),
            ],
            options={
                'permissions': [('view_grading_listing_requests', 'View private post-grading listing requests'), ('review_grading_listing_requests', 'Review actual post-grading listing requests')],
            },
        ),
        migrations.CreateModel(
            name='GradingListingEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=12)),
                ('revision', models.PositiveIntegerField()),
                ('message', models.CharField(blank=True, max_length=1000)),
                ('internal_note', models.CharField(blank=True, max_length=1000)),
                ('evidence_reference', models.UUIDField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='grading.gradinglistingrequest')),
            ],
        ),
        migrations.AddConstraint(
            model_name='gradinglistingrequest',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='grading_listing_owner_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['PENDING', 'APPROVED'])), fields=('submission', 'card_key'), name='grading_listing_one_active_card'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingrequest',
            constraint=models.CheckConstraint(condition=models.Q(('currency__in', ['VND', 'USD', 'EUR']), ('price__gt', 0)), name='grading_listing_price_currency'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('private_expires_at__isnull', True), ('product__isnull', True), ('revision', 1), ('status', 'PENDING')), models.Q(('closed_at__isnull', False), ('private_expires_at__isnull', False), ('revision', 2), ('status__in', ['APPROVED', 'REJECTED', 'WITHDRAWN'])), _connector='OR'), name='grading_listing_lifecycle'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('product__isnull', False), ('status', 'APPROVED')), models.Q(('product__isnull', True), ('status__in', ['PENDING', 'REJECTED', 'WITHDRAWN'])), _connector='OR'), name='grading_listing_draft_status'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='grading_listing_event_nonce'),
        ),
        migrations.AddConstraint(
            model_name='gradinglistingevent',
            constraint=models.UniqueConstraint(fields=('request', 'revision'), name='grading_listing_event_revision'),
        ),
    ]
