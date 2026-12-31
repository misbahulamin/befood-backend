from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import PublicIdMixin
from user_management.models import CustomerProfile, TimeStampedModel


# ---------------------------------------------------------------------------
# Delivery fee configuration (singleton + Both pricing tiers)
# ---------------------------------------------------------------------------

DEFAULT_PER_MEAL_FEE = Decimal('20.00')
DEFAULT_MONTHLY_LUNCH_FEE = Decimal('200.00')
DEFAULT_MONTHLY_DINNER_FEE = Decimal('200.00')
DEFAULT_MIN_WALLET_BALANCE_FOR_FEE = Decimal('400.00')
DEFAULT_BILLING_START_DAY = 5
DEFAULT_BILLING_END_DAY = 15
DEFAULT_RETRY_DELAY_MINUTES = 10
DEFAULT_BILLING_TIMEZONE = 'Asia/Dhaka'


class DeliveryFeeSettings(models.Model):
    """Singleton delivery-fee configuration (pk=1)."""

    per_meal_enabled = models.BooleanField(
        default=True,
        help_text='When true, new subscriptions may select per-meal delivery fee.',
    )
    monthly_enabled = models.BooleanField(
        default=True,
        help_text='When true, new subscriptions may select monthly delivery fee.',
    )
    per_meal_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=DEFAULT_PER_MEAL_FEE,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Per-meal delivery fee amount (BDT).',
    )
    monthly_lunch_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=DEFAULT_MONTHLY_LUNCH_FEE,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly fee for lunch-only subscriptions (BDT).',
    )
    monthly_dinner_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=DEFAULT_MONTHLY_DINNER_FEE,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly fee for dinner-only subscriptions (BDT).',
    )
    billing_start_day = models.PositiveSmallIntegerField(
        default=DEFAULT_BILLING_START_DAY,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text='First day-of-month (billing timezone) for automatic monthly billing.',
    )
    billing_end_day = models.PositiveSmallIntegerField(
        default=DEFAULT_BILLING_END_DAY,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text='Last day-of-month (billing timezone) for automatic monthly billing.',
    )
    min_wallet_balance_for_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=DEFAULT_MIN_WALLET_BALANCE_FOR_FEE,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Minimum wallet balance required before attempting a monthly fee debit.',
    )
    automation_enabled = models.BooleanField(
        default=False,
        help_text='When false, the monthly billing job does not create new paid debits.',
    )
    retry_delay_minutes = models.PositiveIntegerField(
        default=DEFAULT_RETRY_DELAY_MINUTES,
        validators=[MinValueValidator(1), MaxValueValidator(24 * 60)],
        help_text='Minutes after a successful recharge before pending monthly fees become retry-eligible.',
    )
    billing_timezone = models.CharField(
        max_length=64,
        default=DEFAULT_BILLING_TIMEZONE,
        help_text='IANA timezone used for billing window day-of-month evaluation.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Delivery fee settings'
        verbose_name_plural = 'Delivery fee settings'

    def __str__(self):
        return (
            f'DeliveryFeeSettings(per_meal={self.per_meal_enabled} '
            f'monthly={self.monthly_enabled} auto={self.automation_enabled})'
        )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls) -> 'DeliveryFeeSettings':
        from wallet.services.delivery_fee_settings import ensure_delivery_fee_defaults

        ensure_delivery_fee_defaults()
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class DeliveryFeePricingTier(models.Model):
    """Active Both monthly pricing band keyed by sub-location subscriber count."""

    min_subscribers = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Inclusive lower bound of distinct active subscribers in the sub-location.',
    )
    max_subscribers = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text='Inclusive upper bound; null means open-ended (N+).',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly Both fee for this subscriber-count band (BDT).',
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    code = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text='Stable rule code snapshotted onto billing records (e.g. both_sub_1_2).',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'min_subscribers', 'id']
        verbose_name = 'Delivery fee pricing tier'
        verbose_name_plural = 'Delivery fee pricing tiers'
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(max_subscribers__isnull=True)
                    | Q(max_subscribers__gte=models.F('min_subscribers'))
                ),
                name='delivery_fee_tier_max_gte_min',
            ),
        ]

    def __str__(self):
        upper = self.max_subscribers if self.max_subscribers is not None else '+'
        return f'Tier {self.min_subscribers}-{upper} @ {self.amount}'


# ---------------------------------------------------------------------------
# Withdrawal method configuration (per payout rail)
# ---------------------------------------------------------------------------

WITHDRAWAL_METHOD_CODES = ('bkash', 'nagad', 'bank')

DEFAULT_WITHDRAWAL_METHOD_DISPLAY_NAMES = {
    'bkash': 'bKash',
    'nagad': 'Nagad',
    'bank': 'Bank Transfer',
}


class WithdrawalMethodSettings(TimeStampedModel):
    """Admin-configurable payout method enablement and fee parameters."""

    class Method(models.TextChoices):
        BKASH = 'bkash', 'bKash'
        NAGAD = 'nagad', 'Nagad'
        BANK = 'bank', 'Bank Transfer'

    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        unique=True,
        help_text='Stable payout method code (bkash, nagad, bank).',
    )
    display_name = models.CharField(max_length=64)
    is_enabled = models.BooleanField(default=True)
    fixed_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    percent_fee = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        default=Decimal('0.0000'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Percentage of (gross - percent_base_adjustment), e.g. 2.0000 = 2%.',
    )
    percent_base_adjustment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Subtracted from gross before applying percent_fee (floored at 0).',
    )
    min_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Optional inclusive minimum gross withdrawal for this method.',
    )
    max_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Optional inclusive maximum gross withdrawal for this method.',
    )
    routing_number_required = models.BooleanField(
        default=False,
        help_text='When true, bank withdrawals require a routing number.',
    )

    class Meta:
        ordering = ['method']
        verbose_name = 'Withdrawal method settings'
        verbose_name_plural = 'Withdrawal method settings'
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(min_amount__isnull=True)
                    | Q(max_amount__isnull=True)
                    | Q(max_amount__gte=models.F('min_amount'))
                ),
                name='withdrawal_method_max_gte_min',
            ),
        ]

    def __str__(self):
        state = 'enabled' if self.is_enabled else 'disabled'
        return f'{self.method} ({state})'


class Wallet(PublicIdMixin, TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        FROZEN = 'frozen', 'Frozen'

    customer = models.OneToOneField(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='wallet',
    )
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Total spendable = recharge_balance + commission_balance.',
    )
    recharge_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Withdrawable balance from customer recharges/refunds.',
    )
    commission_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Referral commission: meal-spendable, not withdrawable.',
    )
    currency = models.CharField(max_length=3, default='BDT')
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Wallet {self.public_id} ({self.customer})'

    @property
    def withdrawable_balance(self) -> Decimal:
        """
        Maximum withdrawable from recharge.

        Active subscribers: recharge minus meal-stop threshold.
        Otherwise: recharge minus finalized past-cutoff SCHEDULED meal liability
        (same per-meal amounts the delivery-charge flow would debit).
        """
        from orders.services.meal_payment import compute_finalized_meal_liability
        from orders.services.order_wallet_settings import get_order_wallet_settings
        from orders.services.subscription_service import get_active_subscription
        from wallet.services.withdrawable import compute_maximum_withdrawable

        has_active = get_active_subscription(self.customer) is not None
        liability = Decimal('0.00')
        if not has_active:
            liability = compute_finalized_meal_liability(self.customer)
        return compute_maximum_withdrawable(
            self.recharge_balance,
            get_order_wallet_settings().meal_stop_threshold,
            has_active_subscription=has_active,
            finalized_meal_liability=liability,
        )


class WalletTransaction(PublicIdMixin, TimeStampedModel):
    class Type(models.TextChoices):
        RECHARGE = 'recharge', 'Recharge'
        WITHDRAW = 'withdraw', 'Withdraw'
        PAYMENT = 'payment', 'Payment'
        DELIVERY_FEE_PAYMENT = 'delivery_fee_payment', 'Delivery fee payment'
        REFUND = 'refund', 'Refund'
        ADJUSTMENT = 'adjustment', 'Adjustment'
        REFERRAL_COMMISSION = 'referral_commission', 'Referral commission'
        REFERRAL_COMMISSION_REVERSAL = (
            'referral_commission_reversal',
            'Referral commission reversal',
        )

    class Direction(models.TextChoices):
        CREDIT = 'credit', 'Credit'
        DEBIT = 'debit', 'Debit'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'

    class Method(models.TextChoices):
        MANUAL = 'manual', 'Manual'
        BKASH = 'bkash', 'bKash'
        NAGAD = 'nagad', 'Nagad'
        BANK = 'bank', 'Bank'
        SSLCOMMERZ = 'sslcommerz', 'SSLCOMMERZ'

    PROVIDER_RECHARGE_METHODS = (Method.BKASH, Method.NAGAD, Method.BANK)

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    type = models.CharField(max_length=40, choices=Type.choices)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    recharge_balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    commission_balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.MANUAL,
    )
    external_ref = models.CharField(max_length=255, blank=True, default='')
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    withdrawal_charge = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Fee retained on withdraw create; legacy rows may be null (treat as 0).',
    )
    net_payout_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Cash to transfer on approve; legacy null means amount (gross).',
    )
    payout_account = models.JSONField(
        default=dict,
        blank=True,
        help_text='Normalized payout destination fields (full values; mask in customer APIs).',
    )
    charge_config_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text='Immutable fee-rule snapshot taken at withdraw create.',
    )
    admin_note = models.CharField(
        max_length=500,
        blank=True,
        default='',
        help_text='Optional admin note recorded at withdraw approve time.',
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_wallet_transactions',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True, default='')
    invoice_number = models.CharField(
        max_length=64,
        null=True,
        blank=True,
        unique=True,
        help_text='Unique receipt identity for completed funding invoices (e.g. recharge).',
    )

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['wallet', 'idempotency_key'],
                condition=models.Q(idempotency_key__isnull=False),
                name='wallet_txn_unique_idempotency_per_wallet',
            ),
            models.UniqueConstraint(
                fields=['method', 'external_ref'],
                condition=(
                    models.Q(type='recharge')
                    & models.Q(method__in=['bkash', 'nagad', 'bank'])
                    & ~models.Q(external_ref='')
                    & models.Q(status__in=['pending', 'completed'])
                ),
                name='wallet_txn_unique_provider_recharge_ref',
            ),
        ]
        indexes = [
            models.Index(fields=['wallet', '-created_at']),
            models.Index(fields=['status']),
            models.Index(fields=['type']),
            models.Index(fields=['type', 'status', '-created_at']),
        ]

    def __str__(self):
        return f'{self.type} {self.direction} {self.amount} ({self.public_id})'


class GatewayRechargeSession(PublicIdMixin, TimeStampedModel):
    """
    One attempt to recharge a wallet through a hosted payment page.

    A ledger row exists only after the gateway's own API confirmed the payment, so an
    unpaid attempt never appears among the manual requests that admins approve.
    """

    class Status(models.TextChoices):
        INITIATED = 'initiated', 'Initiated'
        PENDING = 'pending', 'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'
        EXPIRED = 'expired', 'Expired'
        REVIEW = 'review', 'Held for review'

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name='gateway_recharge_sessions',
    )
    tran_id = models.CharField(
        max_length=30,
        unique=True,
        help_text='Our unguessable transaction id, sent to the gateway.',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    currency = models.CharField(max_length=3, default='BDT')
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INITIATED,
        db_index=True,
    )
    is_sandbox = models.BooleanField(default=True)
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    gateway_session_key = models.CharField(max_length=255, blank=True, default='')
    gateway_url = models.URLField(max_length=1000, blank=True, default='')
    val_id = models.CharField(max_length=100, blank=True, default='')
    failure_reason = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text='Machine-readable reason for failed, expired and review sessions.',
    )
    gateway_data = models.JSONField(
        default=dict,
        blank=True,
        help_text='Allow-listed fields of the validated gateway response.',
    )
    wallet_transaction = models.OneToOneField(
        WalletTransaction,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name='gateway_recharge_session',
    )
    last_checked_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['wallet', 'idempotency_key'],
                condition=Q(idempotency_key__isnull=False),
                name='gateway_recharge_unique_idempotency',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='completed', wallet_transaction__isnull=False)
                    | (~Q(status='completed') & Q(wallet_transaction__isnull=True))
                ),
                name='gateway_recharge_completed_has_txn',
            ),
        ]

    def __str__(self):
        return f'GatewayRecharge {self.tran_id} {self.amount} ({self.status})'


class DeliveryFeePayment(PublicIdMixin, TimeStampedModel):
    """Monthly delivery-fee billing record (pending through paid/reversed)."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        PAID = 'paid', 'Paid'
        FAILED = 'failed', 'Failed'
        SKIPPED = 'skipped', 'Skipped'
        REQUIRES_REVIEW = 'requires_review', 'Requires review'
        REVERSED = 'reversed', 'Reversed'

    class Source(models.TextChoices):
        MANUAL = 'manual', 'Manual'
        AUTOMATIC = 'automatic', 'Automatic'

    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='delivery_fee_payments',
    )
    subscription = models.ForeignKey(
        'orders.CustomerSubscription',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='delivery_fee_payments',
        help_text='Subscription that owned the fee method at billing time.',
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Projected or collected fee amount (BDT). Null until priced.',
    )
    payment_month = models.PositiveSmallIntegerField(
        help_text='Calendar month 1–12 for the billed period.',
    )
    payment_year = models.PositiveSmallIntegerField(
        help_text='Calendar year for the billed period.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    deducted_by_admin = models.ForeignKey(
        'user_management.AdminProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='delivery_fee_payments',
    )
    wallet_transaction = models.OneToOneField(
        WalletTransaction,
        on_delete=models.PROTECT,
        related_name='delivery_fee_payment',
        null=True,
        blank=True,
        help_text='Set when status becomes paid; null for unpaid lifecycle states.',
    )
    reason = models.CharField(max_length=255, blank=True, default='')
    failure_reason = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Machine-readable last failure / skip / review reason code.',
    )
    next_retry_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text='Earliest time a pending billing may be retried.',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.MANUAL,
    )
    fee_rule_code = models.CharField(max_length=64, blank=True, default='')
    service_area_public_id = models.UUIDField(null=True, blank=True)
    pricing_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text='Immutable pricing inputs (subscriber count, tier, method, amounts).',
    )
    metadata = models.JSONField(default=dict, blank=True)
    success_notified_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Set after the single success notification is sent for this billing.',
    )

    class Meta:
        ordering = ['-payment_year', '-payment_month', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'payment_year', 'payment_month'],
                condition=Q(status='paid'),
                name='delivery_fee_unique_paid_per_customer_month',
            ),
            models.CheckConstraint(
                condition=Q(payment_month__gte=1, payment_month__lte=12),
                name='delivery_fee_payment_month_range',
            ),
        ]
        indexes = [
            models.Index(fields=['payment_year', 'payment_month', 'status']),
            models.Index(fields=['customer', '-payment_year', '-payment_month']),
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['status', 'next_retry_at']),
        ]

    def __str__(self):
        amount = self.amount if self.amount is not None else '?'
        return (
            f'DeliveryFee {self.payment_year}-{self.payment_month:02d} '
            f'{amount} ({self.status}) ({self.public_id})'
        )
