# SPDX-License-Identifier: AGPL-3.0-only
"""Actual owner-authorized storage, immutable agreed fees and physical handover audit."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q, F


class Holding(models.Model):
    submission = models.ForeignKey('grading.Submission',on_delete=models.PROTECT,related_name='storage_holdings')
    result = models.ForeignKey('grading.GradingResult',on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    contract = models.JSONField()
    cards = models.JSONField()
    currency = models.CharField(max_length=3)
    agreed_fee_total = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    status = models.CharField(max_length=24,default='REQUESTED')
    revision = models.PositiveIntegerField(default=1)
    total_days = models.PositiveIntegerField()
    internal_location = models.CharField(max_length=200,blank=True)
    stored_at = models.DateTimeField(null=True,blank=True)
    ends_at = models.DateTimeField(null=True,blank=True)
    last_observed_at = models.DateTimeField(null=True,blank=True)
    closed_at = models.DateTimeField(null=True,blank=True)
    private_expires_at = models.DateTimeField(null=True,blank=True,db_index=True)
    redacted_at = models.DateTimeField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions=[('view_storage','View private storage holdings and custody audit'),('manage_storage','Receive and hand over actual stored cards and review extensions')]
        constraints=[models.UniqueConstraint(fields=['owner','client_reference'],name='storage_owner_nonce'),
            models.UniqueConstraint(fields=['submission'],condition=~Q(status='CANCELLED'),name='storage_one_live_submission'),
            models.CheckConstraint(condition=Q(agreed_fee_total__gte=0,total_days__gte=1),name='storage_fee_days_nonnegative'),
            models.CheckConstraint(condition=Q(status__in=['REQUESTED','STORED','WITHDRAWAL_REQUESTED','RELEASE_READY','HANDED_OVER','RELEASED','CANCELLED']),name='storage_valid_status'),
            models.CheckConstraint(condition=(Q(status__in=['REQUESTED','CANCELLED'],stored_at__isnull=True,ends_at__isnull=True) | Q(status__in=['STORED','WITHDRAWAL_REQUESTED','RELEASE_READY','HANDED_OVER','RELEASED'],stored_at__isnull=False,ends_at__isnull=False,ends_at__gt=F('stored_at'))),name='storage_period_consistent'),
            models.CheckConstraint(condition=(Q(status__in=['RELEASED','CANCELLED'],closed_at__isnull=False,private_expires_at__isnull=False) | Q(status__in=['REQUESTED','STORED','WITHDRAWAL_REQUESTED','RELEASE_READY','HANDED_OVER'],closed_at__isnull=True,private_expires_at__isnull=True)),name='storage_terminal_dates')]


class Extension(models.Model):
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    holding = models.ForeignKey(Holding,on_delete=models.CASCADE,related_name='extensions')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    days = models.PositiveIntegerField()
    fee = models.DecimalField(max_digits=18,decimal_places=2)
    original_ends_at = models.DateTimeField()
    proposed_ends_at = models.DateTimeField()
    status = models.CharField(max_length=12,default='PENDING')
    revision = models.PositiveIntegerField(default=1)
    message = models.CharField(max_length=1000,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True,blank=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['holding','client_reference'],name='storage_extension_nonce'),
            models.UniqueConstraint(fields=['holding'],condition=Q(status='PENDING'),name='storage_one_pending_extension'),
            models.CheckConstraint(condition=Q(fee__gte=0,days__gte=1,proposed_ends_at__gt=F('original_ends_at')),name='storage_extension_fee_period'),
            models.CheckConstraint(condition=(Q(status='PENDING',revision=1,closed_at__isnull=True) | Q(status__in=['APPROVED','REJECTED','WITHDRAWN'],revision=2,closed_at__isnull=False)),name='storage_extension_lifecycle')]


class StorageEvent(models.Model):
    holding = models.ForeignKey(Holding,on_delete=models.CASCADE,related_name='events')
    extension = models.ForeignKey(Extension,on_delete=models.PROTECT,null=True,blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    status = models.CharField(max_length=24)
    revision = models.PositiveIntegerField()
    ends_at = models.DateTimeField(null=True,blank=True)
    agreed_fee_total = models.DecimalField(max_digits=18,decimal_places=2)
    occurred_at = models.DateTimeField()
    message = models.CharField(max_length=1000,blank=True)
    internal_note = models.CharField(max_length=1000,blank=True)
    evidence_reference = models.UUIDField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['actor','client_reference'],name='storage_event_actor_nonce'),
            models.UniqueConstraint(fields=['holding','revision'],name='storage_event_revision')]
