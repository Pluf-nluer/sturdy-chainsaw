# SPDX-License-Identifier: AGPL-3.0-only
"""Operator-maintained service information, separate from grading submissions."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ServicePackage(models.Model):
    """Published informational fees with explicit validity and no booking authority."""
    code = models.SlugField(max_length=64, unique=True)
    organization = models.CharField(max_length=80)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    currency = models.CharField(max_length=3)
    fee_per_card = models.DecimalField(max_digits=14, decimal_places=2)
    handling_fee = models.DecimalField(max_digits=14, decimal_places=2)
    minimum_cards = models.PositiveIntegerField(default=1)
    maximum_declared_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    business_days_min = models.PositiveIntegerField()
    business_days_max = models.PositiveIntegerField()
    timeline_note = models.TextField()
    delay_notice = models.TextField(blank=True)
    included_fees = models.TextField()
    excluded_fees = models.TextField()
    source_note = models.TextField()
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    published = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('manage_service_packages', 'Manage grading service packages and read revision history')]
        constraints = [
            models.CheckConstraint(condition=Q(fee_per_card__gte=0) & Q(handling_fee__gte=0), name='grading_package_fees_nonnegative'),
            models.CheckConstraint(condition=Q(maximum_declared_value__isnull=True) | Q(maximum_declared_value__gte=0), name='grading_package_declared_nonnegative'),
            models.CheckConstraint(condition=Q(minimum_cards__gte=1), name='grading_package_minimum_positive'),
            models.CheckConstraint(condition=Q(business_days_min__gte=1) & Q(business_days_max__gte=F('business_days_min')), name='grading_package_days_ordered'),
            models.CheckConstraint(condition=Q(valid_until__gt=F('valid_from')), name='grading_package_validity_ordered'),
        ]
        indexes = [models.Index(fields=['published', 'currency', '-id'], name='grading_package_public_page')]


class PackageRevision(models.Model):
    """Atomic operator audit snapshot; not activity collection or a public price feed."""
    package = models.ForeignKey(ServicePackage, on_delete=models.CASCADE, related_name='history')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['package', 'revision'], name='grading_package_revision_unique')]


class Submission(models.Model):
    """Owner intake request, immutable declarations and current workflow state."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='grading_submissions')
    client_reference = models.UUIDField()
    package = models.ForeignKey(ServicePackage, on_delete=models.PROTECT)
    request_digest = models.CharField(max_length=64)
    cards = models.JSONField()
    package_snapshot = models.JSONField()
    policy_snapshot = models.JSONField()
    fee_total = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=20, default='SUBMITTED')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('review_grading_submissions', 'Review private grading intake requests before physical receipt')]
        constraints = [
            models.UniqueConstraint(fields=['owner','client_reference'], name='grading_submission_owner_ref'),
            models.CheckConstraint(condition=Q(status__in=['SUBMITTED','IN_REVIEW','READY_TO_SEND','REJECTED','CANCELLED','RECEIPT_REVIEW','RECEIPT_DISPUTED','RECEIPT_CONFIRMED','BATCHED','SENT_TO_GRADER','AT_GRADER','RESULT_REVIEW','RESULT_DISPUTED','RESULT_CONFIRMED']), name='grading_submission_valid_status'),
            models.CheckConstraint(condition=Q(fee_total__gte=0), name='grading_submission_fee_nonnegative'),
        ]
        indexes = [models.Index(fields=['owner','-id'], name='grading_submission_owner_page'),
                   models.Index(fields=['status','-id'], name='grading_submission_review_page')]


class SubmissionEvent(models.Model):
    result = models.ForeignKey('GradingResult', on_delete=models.PROTECT, null=True, blank=True)
    """Owner-visible lifecycle event; no copied card/contact data in history."""
    receipt = models.ForeignKey('IntakeReceipt', on_delete=models.PROTECT, null=True, blank=True)
    batch = models.ForeignKey('GradingBatch', on_delete=models.PROTECT, null=True, blank=True)
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=20)
    reason = models.CharField(max_length=32)
    message = models.TextField(blank=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['submission','revision'], name='grading_submission_event_revision')]


class IntakeImage(models.Model):
    """Immutable normalized evidence; bytes are separate from ordinary receipt queries."""
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE)
    client_reference = models.UUIDField()
    kind = models.CharField(max_length=16)
    card_reference = models.CharField(max_length=64, blank=True)
    digest = models.CharField(max_length=64)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['submission','client_reference'], name='grading_intake_image_reference'),
                       models.CheckConstraint(condition=Q(kind__in=['PACKAGE','LABEL','PACKING_LIST','FRONT','BACK']), name='grading_intake_image_kind')]


class IntakeImageContent(models.Model):
    """Bounded JPEG blob committed with its immutable evidence metadata."""
    image = models.OneToOneField(IntakeImage, on_delete=models.CASCADE, primary_key=True, related_name='blob')
    content = models.BinaryField(editable=False)


class IntakeReceipt(models.Model):
    """Immutable physical receipt version, including discrepancy resolution claims."""
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name='receipts')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    payload = models.JSONField()
    observed_issues = models.JSONField()
    unresolved_issues = models.JSONField()
    submission_revision = models.PositiveIntegerField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    images = models.ManyToManyField(IntakeImage, related_name='receipts')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('receive_grading_cards', 'Record physical grading receipts and read private receipt evidence')]
        constraints = [models.UniqueConstraint(fields=['submission','client_reference'], name='grading_intake_receipt_reference'),
                       models.UniqueConstraint(fields=['submission','submission_revision'], name='grading_intake_receipt_revision')]


class GradingBatch(models.Model):
    """Outbound whole-submission manifest with operator-reported shipment progress."""
    code = models.SlugField(max_length=64, unique=True)
    package_snapshot = models.JSONField()
    card_count = models.PositiveIntegerField()
    status = models.CharField(max_length=16, default='DRAFT')
    revision = models.PositiveIntegerField(default=1)
    carrier = models.CharField(max_length=100, blank=True)
    tracking_number = models.CharField(max_length=100, blank=True)
    destination = models.TextField(blank=True)
    handover_note = models.TextField(blank=True)
    proof = models.ForeignKey('BatchProof', on_delete=models.PROTECT, null=True, blank=True, related_name='dispatched_batches')
    dispatched_at = models.DateTimeField(null=True, blank=True)
    last_observed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('manage_grading_batches', 'Create outbound grading manifests, hand over shipments and report progress')]
        constraints = [models.CheckConstraint(condition=Q(status__in=['DRAFT','DISPATCHED','IN_TRANSIT','DELAYED','DELIVERED','CANCELLED']), name='grading_batch_valid_status'),
                       models.CheckConstraint(condition=Q(card_count__gte=1), name='grading_batch_card_count')]


class GradingReturnBatch(models.Model):
    """Actual whole-outbound-manifest return parcel; never a grading result or carrier verification."""
    outbound = models.OneToOneField(GradingBatch, on_delete=models.PROTECT, related_name='return_batch')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    manifest = models.JSONField()
    status = models.CharField(max_length=16, default='DISPATCHED')
    revision = models.PositiveIntegerField(default=1)
    carrier = models.CharField(max_length=100)
    tracking_number = models.CharField(max_length=100)
    dispatched_at = models.DateTimeField()
    last_observed_at = models.DateTimeField()
    private_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    redacted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('manage_grading_return_batches', 'Record actual international grading return parcels and private evidence')]
        constraints = [
            models.UniqueConstraint(fields=['created_by','client_reference'], name='return_batch_actor_nonce'),
            models.CheckConstraint(condition=models.Q(revision__gt=0), name='return_batch_revision_positive'),
            models.CheckConstraint(condition=models.Q(status__in=['DISPATCHED','IN_TRANSIT','DELAYED','RECEIVED']), name='return_batch_status_valid'),
            models.CheckConstraint(condition=(models.Q(status='RECEIVED',private_expires_at__isnull=False) | (~models.Q(status='RECEIVED') & models.Q(private_expires_at__isnull=True,redacted_at__isnull=True))), name='return_batch_terminal_expiry'),
        ]


class GradingReturnBatchEvent(models.Model):
    """Append-only progress; private proof and notes are redacted with the terminal parcel."""
    batch = models.ForeignKey(GradingReturnBatch, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    revision = models.PositiveIntegerField()
    status = models.CharField(max_length=16)
    observed_at = models.DateTimeField()
    public_message = models.TextField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    internal_note = models.TextField(blank=True)
    evidence_reference = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['batch','client_reference'], name='return_batch_event_nonce'),
            models.UniqueConstraint(fields=['batch','revision'], name='return_batch_event_revision'),
        ]


class BatchMember(models.Model):
    """Frozen received-card manifest; cancelling a draft releases only its active allocation."""
    batch = models.ForeignKey(GradingBatch, on_delete=models.PROTECT, related_name='members')
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name='batch_members')
    receipt = models.ForeignKey(IntakeReceipt, on_delete=models.PROTECT)
    cards = models.JSONField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['submission'], condition=Q(active=True), name='grading_one_active_allocation'),
                       models.UniqueConstraint(fields=['batch','submission'], name='grading_batch_submission_unique')]


class BatchEvent(models.Model):
    """Transactional shipment audit; public messages are explicitly separated from internal notes."""
    batch = models.ForeignKey(GradingBatch, on_delete=models.PROTECT, related_name='events')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=16)
    observed_at = models.DateTimeField()
    public_message = models.TextField(blank=True)
    internal_note = models.TextField(blank=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch','client_reference'], name='grading_batch_event_reference'),
                       models.UniqueConstraint(fields=['batch','revision'], name='grading_batch_event_revision')]


class BatchProof(models.Model):
    """Private normalized handover document; only explicitly cleared proofs are shared with members."""
    batch = models.ForeignKey(GradingBatch, on_delete=models.PROTECT, related_name='proofs')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    owner_visible = models.BooleanField(default=False)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['batch','client_reference'], name='grading_batch_proof_reference')]


class BatchProofContent(models.Model):
    """Bounded immutable JPEG bytes, excluded from ordinary batch queries."""
    proof = models.OneToOneField(BatchProof, on_delete=models.CASCADE, primary_key=True, related_name='blob')
    content = models.BinaryField(editable=False)


class GradingCase(models.Model):
    """Private delay/missing inquiry; its outcome never rewrites physical shipment or financial state."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name='support_cases')
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    kind = models.CharField(max_length=10)
    details = models.TextField()
    context = models.JSONField()
    status = models.CharField(max_length=12, default='OPEN')
    revision = models.PositiveIntegerField(default=1)
    next_update_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('review_grading_cases', 'Read and review private grading delay and missing-card inquiries')]
        constraints = [
            models.UniqueConstraint(fields=['owner','client_reference'], name='grading_case_owner_reference'),
            models.UniqueConstraint(fields=['submission'], condition=Q(status__in=['OPEN','IN_REVIEW']), name='grading_one_active_case'),
            models.CheckConstraint(condition=Q(kind__in=['DELAYED','MISSING']), name='grading_case_kind'),
            models.CheckConstraint(condition=(Q(status__in=['OPEN','IN_REVIEW'],closed_at__isnull=True) | Q(status__in=['RESOLVED','DISMISSED','WITHDRAWN'],closed_at__isnull=False)), name='grading_case_status_closed'),
        ]
        indexes = [models.Index(fields=['owner','-id'],name='grading_case_owner_page'),
                   models.Index(fields=['status','-id'],name='grading_case_review_page')]


class GradingCaseEvent(models.Model):
    """Append-only case timeline, with internal notes omitted from owner projections."""
    case = models.ForeignKey(GradingCase, on_delete=models.CASCADE, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=12)
    reason = models.CharField(max_length=32)
    message = models.TextField(blank=True)
    internal_note = models.TextField(blank=True)
    next_update_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['case','revision'],name='grading_case_event_revision')]


class GradingResult(models.Model):
    """Immutable manual or demo return report bound to a frozen outbound member."""
    mode = models.CharField(max_length=8, default='DEMO', choices=[('DEMO','Demo'),('MANUAL','Manual')])
    evidence_reference = models.UUIDField(null=True, blank=True)
    records_checked = models.BooleanField(default=False)
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name='grading_results')
    member = models.ForeignKey(BatchMember, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    version = models.PositiveIntegerField()
    submission_revision = models.PositiveIntegerField()
    payload = models.JSONField()
    unresolved_issues = models.JSONField(default=list)
    internal_note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('record_grading_results', 'Record demo and read private grading return reports'),
                       ('record_manual_grading_results', 'Record actual manually checked grading return reports')]
        constraints = [models.CheckConstraint(condition=(Q(mode='DEMO',evidence_reference__isnull=True,records_checked=False) | Q(mode='MANUAL',evidence_reference__isnull=False,records_checked=True)),name='grading_result_mode_evidence'),
                       models.UniqueConstraint(fields=['submission','client_reference'],name='grading_result_reference'),
                       models.UniqueConstraint(fields=['submission','version'],name='grading_result_version'),
                       models.UniqueConstraint(fields=['submission','submission_revision'],name='grading_result_revision')]


class GradingResultDecision(models.Model):
    """Immutable owner acknowledgment or dispute; follow-up actions are intentions only."""
    result = models.OneToOneField(GradingResult, on_delete=models.PROTECT, related_name='owner_decision')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    decision = models.CharField(max_length=10)
    requested_action = models.CharField(max_length=24, blank=True)
    message = models.TextField(blank=True)
    submission_revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner','client_reference'],name='grading_result_owner_reference'),
                       models.CheckConstraint(condition=(Q(decision='DISPUTE',requested_action='') | Q(decision='CONFIRM',requested_action__in=['RETURN_DOMESTIC','LIST_FOR_SALE','HOLD'])),name='grading_result_decision_action')]


class GradingReturnRequest(models.Model):
    mode = models.CharField(max_length=8, default='DEMO', choices=[('DEMO','Demo'),('MANUAL','Manual')])
    """Provenance-bound whole-submission return with private address retention."""
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name='return_requests')
    decision = models.ForeignKey(GradingResultDecision, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    address_id_snapshot = models.PositiveBigIntegerField(null=True)
    address_snapshot = models.JSONField()
    card_references = models.JSONField()
    status = models.CharField(max_length=20, default='REQUESTED')
    revision = models.PositiveIntegerField(default=1)
    carrier = models.CharField(max_length=100, blank=True)
    tracking_number = models.CharField(max_length=100, blank=True)
    last_observed_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    private_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    redacted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('manage_grading_returns', 'Read private grading demo return addresses and report demo journeys'),
                       ('manage_manual_grading_returns', 'Read and process actual manual grading returns')]
        constraints = [models.CheckConstraint(condition=Q(mode__in=['DEMO','MANUAL']),name='gradingreturnrequest_valid_mode'),
            models.UniqueConstraint(fields=['owner','client_reference'], name='grading_return_owner_nonce'),
            models.UniqueConstraint(fields=['submission'], condition=~Q(status='CANCELLED'), name='grading_one_live_return'),
            models.CheckConstraint(condition=Q(status__in=['REQUESTED','PACKED','IN_TRANSIT','DELAYED','DELIVERED','OWNER_CONFIRMED','CANCELLED']), name='grading_return_valid_status'),
            models.CheckConstraint(condition=(Q(status__in=['OWNER_CONFIRMED','CANCELLED'],closed_at__isnull=False,private_expires_at__isnull=False) | Q(status__in=['REQUESTED','PACKED','IN_TRANSIT','DELAYED','DELIVERED'],closed_at__isnull=True,private_expires_at__isnull=True)), name='grading_return_closed_state'),
        ]


class GradingReturnEvent(models.Model):
    evidence_reference = models.UUIDField(null=True, blank=True)
    """Append-only operator or demo timeline; terminal cleanup redacts private evidence and text."""
    request = models.ForeignKey(GradingReturnRequest, on_delete=models.CASCADE, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=20)
    revision = models.PositiveIntegerField()
    observed_at = models.DateTimeField()
    location = models.CharField(max_length=200, blank=True)
    message = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['request','client_reference'], name='grading_return_event_nonce'),
            models.UniqueConstraint(fields=['request','revision'], name='grading_return_event_revision'),
        ]


class GradingListingRequest(models.Model):
    """Private owner intent for one returned card; approval creates only an unpublished local draft."""
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    submission = models.ForeignKey(Submission,on_delete=models.PROTECT,related_name='listing_requests')
    result = models.ForeignKey(GradingResult,on_delete=models.PROTECT)
    store = models.ForeignKey('stores.Store',on_delete=models.PROTECT)
    source_revision = models.PositiveIntegerField()
    card_key = models.CharField(max_length=64)
    card_snapshot = models.JSONField()
    terms_snapshot = models.JSONField()
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    title = models.CharField(max_length=250)
    price = models.DecimalField(max_digits=16,decimal_places=3)
    currency = models.CharField(max_length=3)
    condition = models.CharField(max_length=20)
    language = models.CharField(max_length=20)
    seller_note = models.CharField(max_length=1000,blank=True)
    status = models.CharField(max_length=12,default='PENDING')
    revision = models.PositiveIntegerField(default=1)
    product = models.OneToOneField('catalog.ManagedProduct',on_delete=models.PROTECT,null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True,blank=True)
    private_expires_at = models.DateTimeField(null=True,blank=True,db_index=True)
    redacted_at = models.DateTimeField(null=True,blank=True)

    class Meta:
        permissions=[('view_grading_listing_requests','View private post-grading listing requests'),('review_grading_listing_requests','Review actual post-grading listing requests')]
        constraints=[models.UniqueConstraint(fields=['owner','client_reference'],name='grading_listing_owner_nonce'),
            models.UniqueConstraint(fields=['submission','card_key'],condition=Q(status__in=['PENDING','APPROVED']),name='grading_listing_one_active_card'),
            models.CheckConstraint(condition=Q(price__gt=0,currency__in=['VND','USD','EUR']),name='grading_listing_price_currency'),
            models.CheckConstraint(condition=(Q(status='PENDING',revision=1,closed_at__isnull=True,private_expires_at__isnull=True,product__isnull=True) | Q(status__in=['APPROVED','REJECTED','WITHDRAWN'],revision=2,closed_at__isnull=False,private_expires_at__isnull=False)),name='grading_listing_lifecycle'),
            models.CheckConstraint(condition=(Q(status='APPROVED',product__isnull=False) | Q(status__in=['PENDING','REJECTED','WITHDRAWN'],product__isnull=True)),name='grading_listing_draft_status')]


class GradingListingEvent(models.Model):
    """Two immutable private lifecycle versions; redaction preserves decision facts and product linkage."""
    request = models.ForeignKey(GradingListingRequest,on_delete=models.CASCADE,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    message = models.CharField(max_length=1000,blank=True)
    internal_note = models.CharField(max_length=1000,blank=True)
    evidence_reference = models.UUIDField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints=[models.UniqueConstraint(fields=['actor','client_reference'],name='grading_listing_event_nonce'),
            models.UniqueConstraint(fields=['request','revision'],name='grading_listing_event_revision')]


class GradeSubmitJourney(models.Model):
    """Per-card operational timeline; source custody and consent ledgers stay authoritative."""
    submission = models.OneToOneField(Submission, on_delete=models.PROTECT, related_name='journey')
    phase = models.CharField(max_length=16, default='NOT_STARTED')
    revision = models.PositiveIntegerField(default=1)
    cards = models.JSONField(default=dict)
    checks = models.JSONField(default=dict)
    completed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [('view_grading_journeys', 'View private GradeSubmit queues and operational timelines'),
                       ('manage_grading_journeys', 'Record evidenced GradeSubmit milestones and inspection corrections'),
                       ('operate_fuzcake_grading', 'Perform explicitly audited fuzcake grading owner and self-operator actions')]
        constraints = [models.CheckConstraint(condition=Q(revision__gte=1), name='grade_journey_revision_valid'),
                       models.CheckConstraint(condition=(Q(phase='COMPLETED',completed_at__isnull=False) | Q(phase__in=['NOT_STARTED','ACTIVE','CANCELLED'],completed_at__isnull=True)),name='grade_journey_phase_valid')]


class GradeSubmitCommand(models.Model):
    """Actor-bound idempotent command, including atomic batch fanout or explicit delegation."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    operation = models.CharField(max_length=64)
    capacity = models.CharField(max_length=24)
    scope_kind = models.CharField(max_length=24)
    scope_id = models.PositiveBigIntegerField()
    affected = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor', 'client_reference'], name='grade_command_actor_nonce'),
                       models.CheckConstraint(condition=Q(capacity__in=['OPERATOR','DELEGATED_OWNER']), name='grade_command_capacity')]


class GradeSubmitEvent(models.Model):
    """Immutable actual observation or inspection correction, with owner/staff projections."""
    journey = models.ForeignKey(GradeSubmitJourney, on_delete=models.PROTECT, related_name='events')
    command = models.ForeignKey(GradeSubmitCommand, on_delete=models.PROTECT, related_name='events')
    revision = models.PositiveIntegerField()
    kind = models.CharField(max_length=24)
    milestone = models.CharField(max_length=48)
    card_references = models.JSONField(default=list)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    source = models.JSONField(default=dict)
    occurred_at = models.DateTimeField()
    public_message = models.TextField()
    internal_note = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    evidence_reference = models.UUIDField(null=True)
    private_expires_at = models.DateTimeField(db_index=True)
    redacted_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['journey','revision'], name='grade_event_journey_revision'),
                       models.UniqueConstraint(fields=['journey','command'], name='grade_event_command_once'),
                       models.CheckConstraint(condition=Q(revision__gte=1,kind__in=['MILESTONE','ADOPTED','CHECK_REQUIRED','CHECK_RESOLVED','OWNER_ACTION','PUBLICATION_OBSERVED']), name='grade_event_kind_valid')]
