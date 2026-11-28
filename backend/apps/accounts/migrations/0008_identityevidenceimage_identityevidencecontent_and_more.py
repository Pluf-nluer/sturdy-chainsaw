# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0007_alter_user_options_identitysubmission_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='IdentityEvidenceImage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('evidence_reference', models.UUIDField()),
                ('client_reference', models.UUIDField()),
                ('kind', models.CharField(max_length=5)),
                ('digest', models.CharField(max_length=64)),
                ('size', models.PositiveIntegerField()),
                ('created_revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('submission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='evidence_images', to='accounts.identitysubmission')),
            ],
        ),
        migrations.CreateModel(
            name='IdentityEvidenceContent',
            fields=[
                ('image', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='blob', serialize=False, to='accounts.identityevidenceimage')),
                ('content', models.BinaryField()),
            ],
        ),
        migrations.AddConstraint(
            model_name='identityevidenceimage',
            constraint=models.UniqueConstraint(fields=('submission', 'client_reference'), name='identity_image_nonce'),
        ),
        migrations.AddConstraint(
            model_name='identityevidenceimage',
            constraint=models.UniqueConstraint(fields=('submission', 'evidence_reference', 'kind'), name='identity_image_reference_kind'),
        ),
        migrations.AddConstraint(
            model_name='identityevidenceimage',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['FRONT', 'BACK'])), name='identity_image_kind'),
        ),
    ]
