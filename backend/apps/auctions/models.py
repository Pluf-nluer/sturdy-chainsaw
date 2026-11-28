# SPDX-License-Identifier: AGPL-3.0-only
"""Private actual/demo configuration proposals, separate from live financial auctions."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q


class AuctionPlan(models.Model):
    mode = models.CharField(max_length=8, default='DEMO', choices=[('DEMO','Demo'),('MANUAL','Manual')])
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    product = models.ForeignKey('catalog.ManagedProduct', on_delete=models.PROTECT)
    configuration = models.JSONField()
    product_snapshot = models.JSONField()
    status = models.CharField(max_length=12, default='DRAFT')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        permissions = [('view_auction_plans','View private demo auction configuration proposals'),
                       ('review_auction_plans','Review demo auction configuration without opening bidding'),
                       ('review_manual_auction_plans','Review actual auction configuration proposals')]
        constraints = [models.CheckConstraint(condition=Q(mode__in=['DEMO','MANUAL']),name='auctionplan_valid_mode'),
            models.UniqueConstraint(fields=['product'],condition=Q(status__in=['DRAFT','NEEDS_INFO','SUBMITTED','APPROVED']),name='auction_one_open_plan_product'),
            models.CheckConstraint(condition=(Q(status__in=['DRAFT','NEEDS_INFO','SUBMITTED','APPROVED'],closed_at__isnull=True,expires_at__isnull=True) | Q(status__in=['CANCELLED','REJECTED'],closed_at__isnull=False,expires_at__isnull=False)),name='auction_plan_status_closed'),
        ]


class AuctionPlanEvent(models.Model):
    """Immutable configuration and decision versions, removed with terminal retention cleanup."""
    plan = models.ForeignKey(AuctionPlan,on_delete=models.CASCADE,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    action = models.CharField(max_length=16)
    status = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    configuration = models.JSONField()
    product_snapshot = models.JSONField()
    message = models.CharField(max_length=2000,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='auction_plan_actor_nonce'),
                       models.UniqueConstraint(fields=['plan','revision'],name='auction_plan_event_revision')]


class AuctionPreview(models.Model):
    """Explicit public demo preview of one approved immutable configuration revision."""
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    plan = models.OneToOneField(AuctionPlan,on_delete=models.CASCADE,related_name='preview')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    plan_revision = models.PositiveIntegerField()
    configuration = models.JSONField()
    product_snapshot = models.JSONField()
    title = models.CharField(max_length=250)
    currency = models.CharField(max_length=3)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=12,default='PUBLISHED')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('view_auction_previews','View private demo auction preview history'),
                       ('moderate_auction_previews','Remove published demo auction previews'),
                       ('moderate_manual_auction_previews','Moderate actual auction configuration publications')]
        constraints = [models.CheckConstraint(condition=Q(status__in=['PUBLISHED','WITHDRAWN','HIDDEN']),name='auction_preview_status')]


class AuctionPreviewEvent(models.Model):
    preview = models.ForeignKey(AuctionPreview,on_delete=models.CASCADE,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=12)
    reason = models.CharField(max_length=20,blank=True)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='auction_preview_actor_nonce'),
                       models.UniqueConstraint(fields=['preview','revision'],name='auction_preview_event_revision')]


class AuctionPreviewFollow(models.Model):
    """Session-owned follows; unfollow is terminal so a late create retry cannot restore interest."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    preview = models.ForeignKey(AuctionPreview,on_delete=models.CASCADE,related_name='follows')
    client_reference = models.UUIDField()
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    withdrawn_at = models.DateTimeField(null=True,blank=True)
    expires_at = models.DateTimeField(null=True,blank=True,db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner','client_reference'],name='auction_follow_owner_nonce'),
                       models.UniqueConstraint(fields=['owner','preview'],condition=Q(active=True),name='auction_follow_active_pair'),
                       models.CheckConstraint(condition=(Q(active=True,withdrawn_at__isnull=True,expires_at__isnull=True) | Q(active=False,withdrawn_at__isnull=False,expires_at__isnull=False)),name='auction_follow_lifecycle')]


class DemoAuctionSession(models.Model):
    """Local-only simulation with independent retention, never a real auction obligation."""
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    preview_reference = models.UUIDField(unique=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    configuration = models.JSONField()
    product_snapshot = models.JSONField()
    plan_revision = models.PositiveIntegerField()
    preview_revision = models.PositiveIntegerField()
    limits = models.JSONField()
    terms_digest = models.CharField(max_length=64)
    status = models.CharField(max_length=12,default='SCHEDULED')
    revision = models.PositiveIntegerField(default=1)
    bid_count = models.PositiveIntegerField(default=0)
    active_bid_count = models.PositiveIntegerField(default=0)
    highest_amount = models.DecimalField(max_digits=18,decimal_places=2,null=True)
    leader_alias = models.UUIDField(null=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('manage_auction_simulations','Open and close local-only auction simulations'),
                       ('record_demo_auction_guarantees','Record and release simulated guarantees without PSP verification'),
                       ('view_auction_simulations','Read private local auction simulation participants and audit')]
        constraints = [models.UniqueConstraint(fields=['owner','client_reference'],name='demo_auction_owner_nonce'),
                       models.CheckConstraint(condition=Q(status__in=['SCHEDULED','OPEN','CLOSED','CANCELLED']),name='demo_auction_session_status'),
                       models.CheckConstraint(condition=(Q(active_bid_count=0,highest_amount__isnull=True,leader_alias__isnull=True) | Q(active_bid_count__gt=0,highest_amount__gt=0,highest_amount__isnull=False,leader_alias__isnull=False)),name='demo_auction_leader_consistent'),
                       models.CheckConstraint(condition=Q(active_bid_count__lte=models.F('bid_count')),name='demo_active_bids_within_attempts')]


class DemoAuctionParticipant(models.Model):
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    session = models.ForeignKey(DemoAuctionSession,on_delete=models.CASCADE,related_name='participants')
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    terms_digest = models.CharField(max_length=64)
    revision = models.PositiveIntegerField(default=1)
    guarantee_status = models.CharField(max_length=12,default='NONE')
    guarantee_amount = models.DecimalField(max_digits=18,decimal_places=2,default=0)
    guarantee_expires_at = models.DateTimeField(null=True)
    bid_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','client_reference'],name='demo_participant_user_nonce'),
                       models.UniqueConstraint(fields=['session','user'],name='demo_participant_session_user'),
                       models.CheckConstraint(condition=Q(guarantee_status__in=['NONE','CONFIRMED','RELEASED']),name='demo_guarantee_status'),
                       models.CheckConstraint(condition=(Q(guarantee_status__in=['NONE','RELEASED'],guarantee_amount=0,guarantee_expires_at__isnull=True) | Q(guarantee_status='CONFIRMED',guarantee_amount__gt=0,guarantee_expires_at__isnull=False)),name='demo_guarantee_consistent')]


class DemoAuctionBid(models.Model):
    session = models.ForeignKey(DemoAuctionSession,on_delete=models.CASCADE,related_name='bids')
    participant = models.ForeignKey(DemoAuctionParticipant,on_delete=models.CASCADE,related_name='bids')
    user = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    amount = models.DecimalField(max_digits=18,decimal_places=2)
    withdrawn_at = models.DateTimeField(null=True,blank=True)
    sequence = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user','client_reference'],name='demo_bid_user_nonce'),
                       models.UniqueConstraint(fields=['session','sequence'],name='demo_bid_sequence'),
                       models.CheckConstraint(condition=Q(amount__gt=0,sequence__gt=0),name='demo_bid_positive')]


class DemoAuctionEvent(models.Model):
    session = models.ForeignKey(DemoAuctionSession,on_delete=models.CASCADE,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    status = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='demo_session_event_nonce'),
                       models.UniqueConstraint(fields=['session','revision'],name='demo_session_event_revision')]


class DemoGuaranteeEvent(models.Model):
    participant = models.ForeignKey(DemoAuctionParticipant,on_delete=models.CASCADE,related_name='guarantee_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=12)
    amount = models.DecimalField(max_digits=18,decimal_places=2)
    revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='demo_guarantee_actor_nonce'),
                       models.UniqueConstraint(fields=['participant','revision'],name='demo_guarantee_event_revision')]


class DemoBidWithdrawalRequest(models.Model):
    """Private human-reviewed inquiry about one immutable simulated bid."""
    reference = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    session = models.ForeignKey(DemoAuctionSession,on_delete=models.CASCADE,related_name='withdrawal_requests')
    bid = models.ForeignKey(DemoAuctionBid,on_delete=models.CASCADE,related_name='withdrawal_requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    reason = models.CharField(max_length=24)
    details = models.CharField(max_length=2000)
    evidence_reference = models.UUIDField(null=True,blank=True)
    context = models.JSONField()
    status = models.CharField(max_length=12,default='PENDING')
    revision = models.PositiveIntegerField(default=1)
    decision_message = models.CharField(max_length=2000,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True,blank=True)

    class Meta:
        permissions = [('view_demo_bid_withdrawals','View private local bid-withdrawal inquiries'),
                       ('review_demo_bid_withdrawals','Review local simulated bid-withdrawal requests')]
        constraints = [models.UniqueConstraint(fields=['requester','client_reference'],name='demo_withdrawal_request_nonce'),
                       models.UniqueConstraint(fields=['bid'],condition=Q(status='PENDING'),name='demo_one_pending_bid_withdrawal'),
                       models.CheckConstraint(condition=(Q(status='PENDING',revision=1,closed_at__isnull=True) | Q(status__in=['APPROVED','REJECTED','WITHDRAWN'],revision=2,closed_at__isnull=False)),name='demo_withdrawal_lifecycle')]


class DemoBidWithdrawalEvent(models.Model):
    request = models.ForeignKey(DemoBidWithdrawalRequest,on_delete=models.CASCADE,related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    status = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    session_revision = models.PositiveIntegerField()
    demo_leader_alias = models.UUIDField(null=True)
    demo_amount = models.DecimalField(max_digits=18,decimal_places=2,null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='demo_withdrawal_event_nonce'),
                       models.UniqueConstraint(fields=['request','revision'],name='demo_withdrawal_event_revision')]


class MarketplaceAuction(models.Model):
    """Server-persisted bids with frozen simulated or test-credit settlement terms."""
    class CreditPolicy(models.TextChoices):
        SIMULATED = 'SIMULATED'
        PARTICIPATION = 'PARTICIPATION'
        BID_TOTAL = 'BID_TOTAL'
        PREFUNDED_LIMIT = 'PREFUNDED_LIMIT'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    product = models.ForeignKey('catalog.ManagedProduct', on_delete=models.PROTECT)
    title = models.CharField(max_length=250)
    product_snapshot = models.JSONField(default=dict)
    terms = models.TextField()
    currency = models.CharField(max_length=3)
    starting_price = models.DecimalField(max_digits=16, decimal_places=2)
    bid_increment = models.DecimalField(max_digits=16, decimal_places=2)
    buyer_fee = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    guarantee_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    compensation_limit = models.DecimalField(max_digits=16, decimal_places=0, default=0)
    last_maintenance_at = models.DateTimeField(null=True)
    policy_version = models.CharField(max_length=16, default='1.0.0')
    credit_policy = models.CharField(max_length=16, choices=CreditPolicy.choices, default=CreditPolicy.SIMULATED)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(db_index=True)
    payment_hours = models.PositiveIntegerField(default=24)
    status = models.CharField(max_length=20, default='OPEN')
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(compensation_limit__gte=0),name='market_auction_compensation_nonnegative'),
            models.CheckConstraint(condition=Q(starting_price__gt=0, bid_increment__gt=0, buyer_fee__gte=0, guarantee_amount__gte=0), name='market_auction_amounts'),
            models.CheckConstraint(
                condition=Q(credit_policy='SIMULATED') | Q(
                    credit_policy__in=['PARTICIPATION', 'BID_TOTAL', 'PREFUNDED_LIMIT'], currency='VND',
                ),
                name='market_auction_credit_policy',
            ),
            models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='market_auction_window'),
            models.CheckConstraint(condition=Q(payment_hours__gte=1, payment_hours__lte=168, currency__in=['VND','USD','EUR']), name='market_auction_payment_rules'),
            models.CheckConstraint(condition=Q(status__in=['RESERVING','OPEN','AWAITING_PAYMENT','SCO_READY','SCO_OFFERED','PAID_SIMULATED','UNSOLD','ORDERED']), name='market_auction_state'),
            models.UniqueConstraint(fields=['product'], condition=Q(status__in=['RESERVING','OPEN','AWAITING_PAYMENT','SCO_READY','SCO_OFFERED']), name='market_one_active_auction_product'),
        ]


class MarketplaceBid(models.Model):
    auction = models.ForeignKey(MarketplaceAuction, on_delete=models.CASCADE, related_name='bids')
    bidder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    guarantee_accepted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name='market_bid_positive')]


class MarketplaceOffer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    auction = models.ForeignKey(MarketplaceAuction, on_delete=models.CASCADE, related_name='offers')
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    bid = models.OneToOneField(MarketplaceBid, on_delete=models.PROTECT)
    kind = models.CharField(max_length=8)  # WINNER or SCO
    status = models.CharField(max_length=20)  # PAYMENT_DUE, OFFERED, DECLINED, EXPIRED, FAILED, PAID_SIMULATED, ORDERED
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    fee = models.DecimalField(max_digits=16, decimal_places=2)
    expires_at = models.DateTimeField()
    failure_reason = models.CharField(max_length=1000, blank=True)
    review_required_at = models.DateTimeField(null=True, blank=True)
    payment_disputed_at = models.DateTimeField(null=True, blank=True)
    payment_dispute_reason = models.CharField(max_length=24, blank=True)
    paid_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [('resolve_credit_offer', 'Resolve an auction credit offer without charging the buyer')]
        constraints = [models.UniqueConstraint(fields=['auction','buyer'], name='market_one_offer_per_bidder'),
            models.CheckConstraint(condition=Q(amount__gt=0, fee__gte=0, kind__in=['WINNER','SCO'], status__in=['PAYMENT_DUE','OFFERED','DECLINED','EXPIRED','FAILED','PAID_SIMULATED','ORDERED']), name='market_offer_valid'),
            models.CheckConstraint(
                condition=Q(payment_disputed_at__isnull=True, payment_dispute_reason='') | Q(
                    payment_disputed_at__isnull=False, review_required_at__isnull=False,
                    payment_dispute_reason__in=['ITEM_MISMATCH', 'SELLER_ISSUE', 'AUCTION_ISSUE', 'PAYMENT_ISSUE', 'OTHER'],
                ),
                name='market_offer_dispute_valid',
            ),
            models.CheckConstraint(condition=Q(status='PAID_SIMULATED',paid_at__isnull=False) | (~Q(status='PAID_SIMULATED') & Q(paid_at__isnull=True)), name='market_offer_payment_time')]


class MarketplaceAuctionEvent(models.Model):
    auction = models.ForeignKey(MarketplaceAuction, on_delete=models.CASCADE, related_name='market_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    action = models.CharField(max_length=30)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'], name='market_auction_actor_nonce')]


class AuctionCreditHold(models.Model):
    """An auction's contribution to one wallet's aggregate held balance."""

    auction = models.ForeignKey(MarketplaceAuction, on_delete=models.PROTECT)
    wallet = models.ForeignKey('fuzcake.Wallet', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=18, decimal_places=0, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['auction', 'wallet'], name='auction_credit_one_hold'),
            models.CheckConstraint(condition=Q(amount__gte=0), name='auction_credit_hold_nonnegative'),
        ]


class AuctionCreditHoldEvent(models.Model):
    """An immutable decision linked to a hold and a wallet-scoped reference."""

    hold = models.ForeignKey(AuctionCreditHold, on_delete=models.PROTECT, related_name='events')
    wallet = models.ForeignKey('fuzcake.Wallet', on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    previous_amount = models.DecimalField(max_digits=18, decimal_places=0)
    amount = models.DecimalField(max_digits=18, decimal_places=0)
    wallet_held = models.DecimalField(max_digits=18, decimal_places=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['wallet', 'client_reference'], name='auction_credit_event_reference'),
            models.CheckConstraint(
                condition=Q(previous_amount__gte=0, amount__gte=0, wallet_held__gte=models.F('amount')),
                name='auction_credit_event_bounds',
            ),
        ]


class MarketplaceStockReservation(models.Model):
    """Durable binding to one native checkout-backed stock reservation."""
    auction = models.OneToOneField(MarketplaceAuction, on_delete=models.PROTECT, related_name='stock_reservation')
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    channel_slug = models.CharField(max_length=255)
    variant_id = models.CharField(max_length=255)
    checkout_id = models.CharField(max_length=255, blank=True)
    state = models.CharField(max_length=24, default='SUBMITTING')
    snapshot = models.JSONField(default=dict)
    release_requested = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True)
    observed_at = models.DateTimeField(null=True)
    failure_code = models.CharField(max_length=64, blank=True)
    last_attempt_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(state__in=['SUBMITTING', 'UNKNOWN', 'HELD', 'RELEASING', 'RELEASED', 'CONVERTED', 'REVIEW_REQUIRED']),
            name='market_stock_reservation_state')]


class MarketplaceCheckoutPreparation(models.Model):
    """Buyer-authorized price preparation; the regular cart remains separately bound."""
    offer = models.OneToOneField(MarketplaceOffer, on_delete=models.PROTECT, related_name='checkout_preparation')
    terms_digest = models.CharField(max_length=64, blank=True)
    state = models.CharField(max_length=20, default='SUBMITTING')
    failure_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(state__in=['SUBMITTING', 'UNKNOWN', 'READY', 'CONSUMED', 'NEEDS_CONSENT']),
                                             name='market_checkout_preparation_state')]


class MarketplaceOrderBinding(models.Model):
    """Transfer only this auction obligation into the existing order payment ledger."""
    offer = models.ForeignKey(MarketplaceOffer, on_delete=models.PROTECT, related_name='order_bindings')
    placement = models.OneToOneField('commerce.OrderPlacement', on_delete=models.PROTECT, related_name='auction_binding')
    previous_hold = models.DecimalField(max_digits=18, decimal_places=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['offer'], condition=Q(active=True), name='one_active_offer_order'),
                       models.CheckConstraint(condition=Q(previous_hold__gte=0), name='market_order_previous_hold')]


class MarketplaceOfferEvidence(models.Model):
    """Immutable private statement supplied by an actual transaction participant."""
    offer = models.ForeignKey(MarketplaceOffer, on_delete=models.PROTECT, related_name='evidence')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    client_reference = models.UUIDField()
    digest = models.CharField(max_length=64)
    statement = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor','client_reference'],name='market_evidence_nonce')]


class MarketplaceOfferDecision(models.Model):
    """Permanent review proof, independent of a participant's later account state."""
    event = models.OneToOneField(MarketplaceAuctionEvent, on_delete=models.PROTECT)
    offer = models.ForeignKey(MarketplaceOffer, on_delete=models.PROTECT, related_name='decisions')
    action = models.CharField(max_length=16)
    amount = models.DecimalField(max_digits=18, decimal_places=0, default=0)
    reason = models.TextField()
    evidence_ids = models.JSONField(default=list)
    debit_entry = models.OneToOneField('fuzcake.WalletEntry', null=True, on_delete=models.PROTECT, related_name='auction_compensation_debit')
    credit_entry = models.OneToOneField('fuzcake.WalletEntry', null=True, on_delete=models.PROTECT, related_name='auction_compensation_credit')
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        permissions = [('review_credit_offer','Review auction evidence and resolve outstanding credit obligations'),
                       ('charge_auction_compensation','Apply consented and evidenced auction compensation')]
        constraints = [models.CheckConstraint(condition=Q(action__in=['RELEASE','RESUME','COMPENSATE'],amount__gte=0),name='market_decision_valid')]


class AuctionPlatformCredit(models.Model):
    """Platform-owned test credit, never an operator's personal wallet."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    balance = models.DecimalField(max_digits=18, decimal_places=0, default=0)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1,balance__gte=0),name='auction_platform_credit_valid')]


class AuctionPlatformFee(models.Model):
    """One immutable platform fee for a settled auction-backed wallet payment."""
    payment = models.OneToOneField('commerce.WalletOrderPayment', on_delete=models.PROTECT, related_name='auction_fee')
    account = models.ForeignKey(AuctionPlatformCredit, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=18, decimal_places=0)
    balance_after = models.DecimalField(max_digits=18, decimal_places=0)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0,balance_after__gte=models.F('amount')),name='auction_platform_fee_valid')]
