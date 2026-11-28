# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ServicePackage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=64, unique=True)),
                ('organization', models.CharField(max_length=80)),
                ('name', models.CharField(max_length=120)),
                ('description', models.TextField(blank=True)),
                ('currency', models.CharField(max_length=3)),
                ('fee_per_card', models.DecimalField(decimal_places=2, max_digits=14)),
                ('handling_fee', models.DecimalField(decimal_places=2, max_digits=14)),
                ('minimum_cards', models.PositiveIntegerField(default=1)),
                ('maximum_declared_value', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('business_days_min', models.PositiveIntegerField()),
                ('business_days_max', models.PositiveIntegerField()),
                ('timeline_note', models.TextField()),
                ('delay_notice', models.TextField(blank=True)),
                ('included_fees', models.TextField()),
                ('excluded_fees', models.TextField()),
                ('source_note', models.TextField()),
                ('valid_from', models.DateTimeField()),
                ('valid_until', models.DateTimeField()),
                ('published', models.BooleanField(default=False)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'permissions': [('manage_service_packages', 'Manage grading service packages and read revision history')],
                'indexes': [models.Index(fields=['published', 'currency', '-id'], name='grading_package_public_page')],
                'constraints': [models.CheckConstraint(condition=models.Q(('fee_per_card__gte', 0), ('handling_fee__gte', 0)), name='grading_package_fees_nonnegative'), models.CheckConstraint(condition=models.Q(('maximum_declared_value__isnull', True), ('maximum_declared_value__gte', 0), _connector='OR'), name='grading_package_declared_nonnegative'), models.CheckConstraint(condition=models.Q(('minimum_cards__gte', 1)), name='grading_package_minimum_positive'), models.CheckConstraint(condition=models.Q(('business_days_min__gte', 1), ('business_days_max__gte', models.F('business_days_min'))), name='grading_package_days_ordered'), models.CheckConstraint(condition=models.Q(('valid_until__gt', models.F('valid_from'))), name='grading_package_validity_ordered')],
            },
        ),
        migrations.CreateModel(
            name='PackageRevision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('revision', models.PositiveIntegerField()),
                ('snapshot', models.JSONField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('package', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='history', to='grading.servicepackage')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('package', 'revision'), name='grading_package_revision_unique')],
            },
        ),
    ]
