# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0002_submission_submissionevent_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='IntakeImage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('kind', models.CharField(max_length=16)),
                ('card_reference', models.CharField(blank=True, max_length=64)),
                ('digest', models.CharField(max_length=64)),
                ('size', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name='IntakeReceipt',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('payload', models.JSONField()),
                ('observed_issues', models.JSONField()),
                ('unresolved_issues', models.JSONField()),
                ('submission_revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'permissions': [('receive_grading_cards', 'Record physical grading receipts and read private receipt evidence')],
            },
        ),
        migrations.RemoveConstraint(
            model_name='submission',
            name='grading_submission_valid_status',
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['SUBMITTED', 'IN_REVIEW', 'READY_TO_SEND', 'REJECTED', 'CANCELLED', 'RECEIPT_REVIEW', 'RECEIPT_DISPUTED', 'RECEIPT_CONFIRMED'])), name='grading_submission_valid_status'),
        ),
        migrations.CreateModel(
            name='IntakeImageContent',
            fields=[
                ('image', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='blob', serialize=False, to='grading.intakeimage')),
                ('content', models.BinaryField()),
            ],
        ),
        migrations.AddField(
            model_name='intakeimage',
            name='submission',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='grading.submission'),
        ),
        migrations.AddField(
            model_name='intakeimage',
            name='uploaded_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='intakereceipt',
            name='images',
            field=models.ManyToManyField(related_name='receipts', to='grading.intakeimage'),
        ),
        migrations.AddField(
            model_name='intakereceipt',
            name='recorded_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='intakereceipt',
            name='submission',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='receipts', to='grading.submission'),
        ),
        migrations.AddField(
            model_name='submissionevent',
            name='receipt',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='grading.intakereceipt'),
        ),
        migrations.AddConstraint(
            model_name='intakeimage',
            constraint=models.UniqueConstraint(fields=('submission', 'client_reference'), name='grading_intake_image_reference'),
        ),
        migrations.AddConstraint(
            model_name='intakeimage',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['PACKAGE', 'LABEL', 'PACKING_LIST', 'FRONT', 'BACK'])), name='grading_intake_image_kind'),
        ),
        migrations.AddConstraint(
            model_name='intakereceipt',
            constraint=models.UniqueConstraint(fields=('submission', 'client_reference'), name='grading_intake_receipt_reference'),
        ),
        migrations.AddConstraint(
            model_name='intakereceipt',
            constraint=models.UniqueConstraint(fields=('submission', 'submission_revision'), name='grading_intake_receipt_revision'),
        ),
    ]
