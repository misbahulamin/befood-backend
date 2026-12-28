from datetime import time
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import PublicIdMixin


class Cart(models.Model):
    customer = models.ForeignKey('user_management.CustomerProfile', on_delete=models.CASCADE)
    outlet = models.ForeignKey('business.Outlet', on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    meal = models.ForeignKey('meals.MealCategory', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    addons = models.JSONField(default=list, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)


class Order(PublicIdMixin, models.Model):
    class OrderStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        CONFIRMED = 'confirmed', 'Confirmed'
        ACTIVE = 'active', 'Active'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='meal_orders',
    )
    meal = models.ForeignKey(
        'meals.MealCategory',
        on_delete=models.PROTECT,
        related_name='orders',
    )
    meal_name_snapshot = models.CharField(max_length=255)
    meal_type_snapshot = models.CharField(max_length=20)
    meal_period_snapshot = models.CharField(
        max_length=10,
        help_text='lunch | dinner | both at purchase time.',
    )
    total_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    per_meal_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    order_status = models.CharField(
        max_length=20,
        choices=OrderStatus.choices,
        default=OrderStatus.CONFIRMED,
    )
    order_start_date = models.DateField()
    order_end_date = models.DateField()
    service_days_count = models.PositiveIntegerField()
    order_month = models.CharField(max_length=7)
    customer_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'order_month'],
                condition=~Q(order_status='cancelled'),
                name='unique_non_cancelled_order_per_customer_month',
            ),
        ]

    def __str__(self):
        return f'Order #{self.pk} - {self.meal_name_snapshot} ({self.order_month})'


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    meal = models.ForeignKey('meals.MealCategory', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    addons = models.JSONField(default=list, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)


class OrderStatusHistory(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=30)
    to_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class OrderReview(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CustomerSubscription(PublicIdMixin, models.Model):
    """Open-ended meal entitlement: active until the customer (or admin) cancels."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        CANCELLED = 'cancelled', 'Cancelled'

    class CancelSource(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        ADMIN = 'admin', 'Admin'
        SYSTEM = 'system', 'System'

    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='meal_subscriptions',
    )
    meal = models.ForeignKey(
        'meals.MealCategory',
        on_delete=models.PROTECT,
        related_name='subscriptions',
    )
    meal_name_snapshot = models.CharField(max_length=255)
    meal_period_snapshot = models.CharField(
        max_length=10,
        help_text=(
            'Effective subscription meal preference (lunch | dinner | both). '
            'Persisted selection validated against the package coverage at '
            'subscribe time; drives all subscription delivery generation.'
        ),
    )
    quantity = models.PositiveIntegerField(
        default=1,
        help_text='Canonical person/serving quantity for this subscription (min 1).',
    )

    class DeliveryFeeMethod(models.TextChoices):
        PER_MEAL = 'per_meal', 'Per meal'
        MONTHLY = 'monthly', 'Monthly'

    delivery_fee_method = models.CharField(
        max_length=20,
        choices=DeliveryFeeMethod.choices,
        null=True,
        blank=True,
        db_index=True,
        help_text=(
            'Subscription-bound delivery fee method. Blank = legacy/unset '
            '(never auto-billed until assigned).'
        ),
    )
    delivery_fee_amount_snapshot = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Quoted fee amount snapshotted at subscribe/modify time (BDT).',
    )
    delivery_fee_rule_code_snapshot = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text='Pricing rule code snapshotted at subscribe/modify time.',
    )
    delivery_fee_pricing_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text='Full pricing inputs/outputs snapshotted at subscribe/modify time.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    started_on = models.DateField(
        help_text='Local business date when service starts (meal-off timezone).',
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_effective_on = models.DateField(
        null=True,
        blank=True,
        help_text='Last local date slots may still be served after cancel.',
    )
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cancelled_subscriptions',
        help_text='User who cancelled (customer or admin actor when recorded).',
    )
    cancel_source = models.CharField(
        max_length=20,
        choices=CancelSource.choices,
        null=True,
        blank=True,
        help_text='Who initiated cancel: customer | admin | system.',
    )
    customer_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer'],
                condition=Q(status='active'),
                name='unique_active_subscription_per_customer',
            ),
        ]
        indexes = [
            models.Index(fields=['status', 'started_on']),
            models.Index(fields=['status', 'cancel_effective_on']),
            models.Index(fields=['status', 'cancelled_at']),
        ]

    def __str__(self):
        return (
            f'Subscription #{self.pk} - {self.meal_name_snapshot} '
            f'({self.status})'
        )


class SubscriptionCancellation(models.Model):
    """Structured cancel reason for one subscription cancel event."""

    class ReasonCode(models.TextChoices):
        PRICE_TOO_HIGH = 'price_too_high', 'Price too high'
        FOOD_TASTE = 'food_taste', 'Food taste'
        FOOD_QUANTITY = 'food_quantity', 'Food quantity'
        DELIVERY_LATE = 'delivery_late', 'Delivery late'
        DELIVERY_AREA_NOT_COVERED = (
            'delivery_area_not_covered',
            'Delivery area not covered',
        )
        MOVING_AWAY = 'moving_away', 'Moving away'
        EXAM_OR_VACATION = 'exam_or_vacation', 'Exam or vacation'
        COOKING_MYSELF = 'cooking_myself', 'Cooking myself'
        SWITCHED_COMPETITOR = 'switched_competitor', 'Switched competitor'
        WALLET_TOPUP_HASSLE = 'wallet_topup_hassle', 'Wallet top-up hassle'
        APP_PROBLEM = 'app_problem', 'App problem'
        TEMPORARY_PAUSE = 'temporary_pause', 'Temporary pause'
        OTHER = 'other', 'Other'
        # Migration-only for historical cancels; reject from interactive APIs.
        UNKNOWN = 'unknown', 'Unknown'

    class CancelledBy(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        ADMIN = 'admin', 'Admin'
        SYSTEM = 'system', 'System'

    subscription = models.OneToOneField(
        CustomerSubscription,
        on_delete=models.CASCADE,
        related_name='cancellation',
    )
    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='subscription_cancellations',
    )
    reason_code = models.CharField(
        max_length=40,
        choices=ReasonCode.choices,
        db_index=True,
    )
    reason_text = models.TextField(blank=True)
    cancelled_by = models.CharField(
        max_length=20,
        choices=CancelledBy.choices,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['reason_code', 'created_at']),
            models.Index(fields=['customer', 'created_at']),
        ]

    def __str__(self):
        return (
            f'Cancellation #{self.pk} subscription={self.subscription_id} '
            f'reason={self.reason_code}'
        )


class ChurnFollowUp(PublicIdMixin, models.Model):
    """Admin win-back outreach tracking for a churned customer."""

    class Status(models.TextChoices):
        NOT_CONTACTED = 'not_contacted', 'Not contacted'
        CONTACTED = 'contacted', 'Contacted'
        INTERESTED = 'interested', 'Interested'
        WON_BACK = 'won_back', 'Won back'
        LOST = 'lost', 'Lost'

    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='churn_follow_ups',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_CONTACTED,
        db_index=True,
    )
    note = models.TextField(blank=True)
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='churn_follow_ups',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-created_at']
        indexes = [
            models.Index(fields=['customer', 'status']),
            models.Index(fields=['status', 'updated_at']),
        ]

    def __str__(self):
        return (
            f'ChurnFollowUp #{self.pk} customer={self.customer_id} '
            f'status={self.status}'
        )


class OrderDelivery(PublicIdMixin, models.Model):
    class MealPeriod(models.TextChoices):
        LUNCH = 'lunch', 'Lunch'
        DINNER = 'dinner', 'Dinner'

    class DeliveryStatus(models.TextChoices):
        SCHEDULED = 'scheduled', 'Scheduled'
        DELIVERED = 'delivered', 'Delivered'
        SKIPPED = 'skipped', 'Skipped'
        MISSED = 'missed', 'Missed'

    class SkipSource(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        ADMIN = 'admin', 'Admin'
        SYSTEM = 'system', 'System'

    class PaymentStatus(models.TextChoices):
        NOT_APPLICABLE = 'not_applicable', 'Not applicable'
        CHARGED = 'charged', 'Charged'
        FAILED = 'failed', 'Failed'

    class LogisticsStatus(models.TextChoices):
        ASSIGNED = 'assigned', 'Assigned'
        ACCEPTED = 'accepted', 'Accepted'
        PICKED_UP = 'picked_up', 'Picked up'
        OUT_FOR_DELIVERY = 'out_for_delivery', 'Out for delivery'
        DELIVERED = 'delivered', 'Delivered'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name='deliveries',
        null=True,
        blank=True,
        help_text='Historical monthly order parent; null for subscription-owned slots.',
    )
    subscription = models.ForeignKey(
        CustomerSubscription,
        on_delete=models.CASCADE,
        related_name='deliveries',
        null=True,
        blank=True,
        help_text='Active (or cancelled) subscription owning this slot.',
    )
    test_meal_order = models.ForeignKey(
        'TestMealOrder',
        on_delete=models.CASCADE,
        related_name='deliveries',
        null=True,
        blank=True,
        help_text=(
            'Standalone Test Meal fulfillment parent. Parent exclusivity: new rows must '
            'have exactly one of (order, subscription, test_meal_order) non-null. '
            'Legacy rows may have both order and subscription.'
        ),
    )
    service_date = models.DateField()
    meal_period = models.CharField(max_length=20, choices=MealPeriod.choices)
    status = models.CharField(
        max_length=20,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.SCHEDULED,
    )
    skip_source = models.CharField(
        max_length=20,
        choices=SkipSource.choices,
        null=True,
        blank=True,
        help_text='Who initiated a skip: customer, admin, or system (e.g. cancel).',
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.NOT_APPLICABLE,
        help_text='Wallet charge outcome for this slot (charged only after successful delivered debit).',
    )
    charged_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Wallet debit amount when charged (published slot final price).',
    )
    wallet_transaction = models.ForeignKey(
        'wallet.WalletTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='order_deliveries',
        help_text='Ledger row for the meal-delivery payment debit, when charged.',
    )
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marked_order_deliveries',
    )
    marked_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)

    delivery_place = models.ForeignKey(
        'user_management.CustomerDeliveryPlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='order_deliveries',
    )
    delivery_label_snapshot = models.CharField(max_length=100, blank=True)
    delivery_full_address_snapshot = models.TextField(blank=True)
    delivery_area_snapshot = models.CharField(max_length=100, blank=True)
    delivery_city_snapshot = models.CharField(max_length=100, blank=True)
    delivery_building_name_snapshot = models.CharField(max_length=255, blank=True)
    delivery_floor_snapshot = models.CharField(max_length=50, blank=True)
    delivery_flat_number_snapshot = models.CharField(max_length=50, blank=True)
    delivery_latitude_snapshot = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    delivery_longitude_snapshot = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )

    # Rider logistics (separate from meal fulfillment `status`).
    delivered_by_rider = models.ForeignKey(
        'user_management.RiderProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attributed_deliveries',
        help_text='Delivery Man attributed at completion (immutable after set).',
    )
    logistics_zone = models.ForeignKey(
        'delivery_zones.DeliveryZone',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attributed_deliveries',
    )
    logistics_location = models.ForeignKey(
        'delivery_zones.DeliveryLocation',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attributed_deliveries',
    )
    logistics_sub_location = models.ForeignKey(
        'delivery_zones.DeliverySubLocation',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='attributed_deliveries',
        help_text='Optional snapshot of sub-location at rider completion (not backfilled historically).',
    )
    logistics_status = models.CharField(
        max_length=32,
        choices=LogisticsStatus.choices,
        blank=True,
        default='',
        help_text='Rider progress; empty until first logistics event.',
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    out_for_delivery_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    completion_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    completion_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    delivery_duration_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Seconds from pick/start timestamp to delivered_at when both exist.',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['service_date', 'meal_period', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'service_date', 'meal_period'],
                condition=Q(order__isnull=False),
                name='unique_order_delivery_slot',
            ),
            models.UniqueConstraint(
                fields=['subscription', 'service_date', 'meal_period'],
                condition=Q(subscription__isnull=False),
                name='unique_subscription_delivery_slot',
            ),
            models.UniqueConstraint(
                fields=['test_meal_order'],
                condition=Q(test_meal_order__isnull=False),
                name='unique_test_meal_order_delivery',
            ),
            models.CheckConstraint(
                check=(
                    (
                        Q(test_meal_order__isnull=True)
                        & (
                            Q(order__isnull=False, subscription__isnull=True)
                            | Q(order__isnull=True, subscription__isnull=False)
                            | Q(order__isnull=False, subscription__isnull=False)
                        )
                    )
                    | Q(
                        test_meal_order__isnull=False,
                        order__isnull=True,
                        subscription__isnull=True,
                    )
                ),
                name='order_delivery_requires_order_or_subscription',
            ),
        ]
        indexes = [
            models.Index(fields=['service_date', 'status']),
            models.Index(fields=['order', 'status']),
            models.Index(fields=['subscription', 'status']),
            models.Index(fields=['test_meal_order', 'status']),
            models.Index(
                fields=['delivered_by_rider', 'service_date', 'meal_period', 'status']
            ),
            models.Index(fields=['logistics_status', 'service_date']),
        ]

    def __str__(self):
        if self.test_meal_order_id:
            parent = f'test_meal={self.test_meal_order_id}'
        elif self.subscription_id:
            parent = f'sub={self.subscription_id}'
        else:
            parent = f'order={self.order_id}'
        return f'Delivery #{self.pk} {parent} {self.service_date} {self.meal_period}'


class DeliveryActivityLog(models.Model):
    """Append-only logistics status events for a meal delivery stop."""

    delivery = models.ForeignKey(
        OrderDelivery,
        on_delete=models.CASCADE,
        related_name='activity_logs',
    )
    rider = models.ForeignKey(
        'user_management.RiderProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='delivery_activity_logs',
    )
    status = models.CharField(max_length=32)
    timestamp = models.DateTimeField(db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    source = models.CharField(
        max_length=32,
        default='system',
        help_text='Actor channel: deliveryman, admin, system.',
    )
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['timestamp', 'id']
        indexes = [
            models.Index(fields=['rider', 'timestamp']),
            models.Index(fields=['delivery', 'timestamp']),
        ]

    def __str__(self):
        return f'Activity delivery={self.delivery_id} {self.status} @ {self.timestamp}'


class DeliveryManDailySummary(models.Model):
    """Per-rider per-calendar-date KPI rollup for admin dashboards."""

    rider = models.ForeignKey(
        'user_management.RiderProfile',
        on_delete=models.CASCADE,
        related_name='daily_delivery_summaries',
    )
    date = models.DateField()
    lunch_count = models.PositiveIntegerField(default=0)
    dinner_count = models.PositiveIntegerField(default=0)
    total_delivery = models.PositiveIntegerField(default=0)
    completed_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    average_time_seconds = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Mean delivery_duration_seconds for completed stops that day.',
    )

    class Meta:
        ordering = ['-date', 'rider_id']
        constraints = [
            models.UniqueConstraint(
                fields=['rider', 'date'],
                name='uniq_deliveryman_daily_summary_rider_date',
            ),
        ]
        indexes = [
            models.Index(fields=['date']),
            models.Index(fields=['rider', 'date']),
        ]

    def __str__(self):
        return f'Summary rider={self.rider_id} {self.date} total={self.total_delivery}'


class MealOffSettings(models.Model):
    """Singleton: customer meal-off cutoffs for lunch and dinner on the service date."""

    timezone = models.CharField(max_length=64, default='Asia/Dhaka')
    lunch_off_time = models.TimeField(
        default=time(0, 0),
        help_text='Deadline time on the lunch service date.',
    )
    dinner_off_time = models.TimeField(
        default=time(16, 0),
        help_text='Deadline time on the dinner service date.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Meal off settings'
        verbose_name_plural = 'Meal off settings'

    def __str__(self):
        return (
            f'Meal-off lunch={self.lunch_off_time} dinner={self.dinner_off_time} '
            f'({self.timezone})'
        )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls) -> 'MealOffSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class OrderWalletSettings(models.Model):
    """Singleton: wallet balance thresholds for subscribe, reminder, and meal-stop."""

    min_wallet_balance_to_order = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('500.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Minimum wallet balance (BDT) required to subscribe to a meal plan.',
    )
    low_balance_reminder_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('300.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Send low-balance reminder when spendable balance is strictly below this amount (BDT).',
    )
    meal_stop_threshold = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('200.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Block automated meal delivery when spendable balance is strictly below this amount (BDT).',
    )
    minimum_recharge_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('500.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Minimum recharge request amount (BDT); requests below this are rejected.',
    )
    guest_meal_box_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('10.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='One-time guest meal box price (BDT) added to published slot meal price.',
    )
    guest_meal_monthly_limit = models.PositiveIntegerField(
        default=10,
        validators=[MinValueValidator(1)],
        help_text='Maximum guest meal quantity per Asia/Dhaka calendar month.',
    )
    test_meal_box_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('10.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='One-time Test Meal box price (BDT) added to published slot meal price.',
    )
    test_meal_lifetime_quota = models.PositiveIntegerField(
        default=2,
        validators=[MinValueValidator(1)],
        help_text='Maximum accepted Test Meal orders per customer lifetime.',
    )
    test_meal_default_package = models.ForeignKey(
        'meals.MealCategory',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='test_meal_default_settings',
        help_text='Default Test Meal package preselected in the customer app when active.',
    )
    max_meal_block_days = models.PositiveIntegerField(
        default=45,
        validators=[MinValueValidator(1)],
        help_text=(
            'Maximum inclusive business days a customer may remain on a '
            'low-balance meal block before automatic subscription cancellation.'
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Order wallet settings'
        verbose_name_plural = 'Order wallet settings'

    def __str__(self):
        return (
            f'Order wallet thresholds subscribe={self.min_wallet_balance_to_order} '
            f'reminder={self.low_balance_reminder_threshold} stop={self.meal_stop_threshold}'
        )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls) -> 'OrderWalletSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class GuestMealOrder(PublicIdMixin, models.Model):
    """Prepaid guest meal purchase for an active subscriber on a date + period."""

    class MealPeriod(models.TextChoices):
        LUNCH = 'lunch', 'Lunch'
        DINNER = 'dinner', 'Dinner'

    class Status(models.TextChoices):
        SCHEDULED = 'scheduled', 'Scheduled'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'

    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='guest_meal_orders',
    )
    subscription = models.ForeignKey(
        CustomerSubscription,
        on_delete=models.PROTECT,
        related_name='guest_meal_orders',
    )
    delivery = models.ForeignKey(
        OrderDelivery,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='guest_meal_orders',
        help_text='Linked subscription slot stop when available.',
    )
    service_date = models.DateField()
    meal_period = models.CharField(max_length=20, choices=MealPeriod.choices)
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Guest meal unit count for this purchase.',
    )
    base_meal_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Published slot final meal price snapshot at purchase.',
    )
    box_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Guest box price snapshot at purchase.',
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='base_meal_price + box_price at purchase.',
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text='unit_price × quantity at purchase.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
    )
    wallet_transaction = models.ForeignKey(
        'wallet.WalletTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='guest_meal_orders',
    )
    refund_wallet_transaction = models.ForeignKey(
        'wallet.WalletTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='refunded_guest_meal_orders',
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='', db_default='')
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'idempotency_key'],
                condition=Q(idempotency_key__isnull=False),
                name='guest_meal_unique_idempotency_per_customer',
            ),
        ]
        indexes = [
            models.Index(fields=['customer', 'created_at']),
            models.Index(fields=['service_date', 'meal_period', 'status']),
            models.Index(fields=['subscription', 'service_date', 'meal_period']),
        ]

    def __str__(self):
        return (
            f'GuestMeal #{self.pk} {self.service_date} {self.meal_period} '
            f'qty={self.quantity} ({self.status})'
        )


class TestMealOrder(PublicIdMixin, models.Model):
    """Lifetime Test Meal trial order for non-subscribers (no wallet debit)."""

    class MealPeriod(models.TextChoices):
        LUNCH = 'lunch', 'Lunch'
        DINNER = 'dinner', 'Dinner'

    class OrderStatus(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'
        PREPARING = 'preparing', 'Preparing'
        OUT_FOR_DELIVERY = 'out_for_delivery', 'Out for delivery'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'
        FAILED = 'failed', 'Failed'

    class PaymentStatus(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID = 'paid', 'Paid'
        REFUNDED = 'refunded', 'Refunded'

    class PaymentMethod(models.TextChoices):
        MANUAL = 'manual', 'Manual'

    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='test_meal_orders',
    )
    package = models.ForeignKey(
        'meals.MealCategory',
        on_delete=models.PROTECT,
        related_name='test_meal_orders',
    )
    package_name_snapshot = models.CharField(max_length=255, blank=True, default='')
    service_date = models.DateField()
    meal_period = models.CharField(max_length=20, choices=MealPeriod.choices)
    special_instructions = models.TextField(blank=True, default='')
    meal_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Published slot final meal price snapshot at confirmation.',
    )
    box_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Test Meal box charge snapshot at confirmation.',
    )
    total_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        help_text='meal_price + box_charge at confirmation.',
    )
    currency = models.CharField(max_length=3, default='BDT')
    address = models.ForeignKey(
        'user_management.CustomerDeliveryPlace',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='test_meal_orders',
    )
    address_label_snapshot = models.CharField(max_length=100, blank=True, default='')
    address_full_snapshot = models.TextField(blank=True, default='')
    address_area_snapshot = models.CharField(max_length=100, blank=True, default='')
    address_city_snapshot = models.CharField(max_length=100, blank=True, default='')
    address_building_name_snapshot = models.CharField(max_length=255, blank=True, default='')
    address_floor_snapshot = models.CharField(max_length=50, blank=True, default='')
    address_flat_number_snapshot = models.CharField(max_length=50, blank=True, default='')
    address_latitude_snapshot = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    address_longitude_snapshot = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    address_assigned_at = models.DateTimeField(null=True, blank=True)
    delivery_window_start = models.TimeField()
    delivery_window_end = models.TimeField()
    order_status = models.CharField(
        max_length=32,
        choices=OrderStatus.choices,
        default=OrderStatus.CONFIRMED,
        db_index=True,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.MANUAL,
    )
    amount_collected = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_notes = models.TextField(blank=True, default='')
    payment_recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='recorded_test_meal_payments',
    )
    source_channel = models.CharField(max_length=64, blank=True, default='')
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='')
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'idempotency_key'],
                condition=Q(idempotency_key__isnull=False),
                name='test_meal_unique_idempotency_per_customer',
            ),
        ]
        indexes = [
            models.Index(fields=['customer', 'created_at']),
            models.Index(fields=['service_date', 'meal_period', 'order_status']),
            models.Index(fields=['payment_status', 'service_date']),
            models.Index(fields=['package', 'service_date', 'meal_period']),
        ]

    def __str__(self):
        return (
            f'TestMeal #{self.pk} {self.service_date} {self.meal_period} '
            f'({self.order_status}/{self.payment_status})'
        )


class TestMealPaymentEvent(models.Model):
    """Audit trail for Test Meal manual payment record/correct/refund actions."""

    class Action(models.TextChoices):
        RECORD = 'record', 'Record'
        CORRECT = 'correct', 'Correct'
        REFUND = 'refund', 'Refund'

    order = models.ForeignKey(
        TestMealOrder,
        on_delete=models.CASCADE,
        related_name='payment_events',
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='test_meal_payment_events',
    )
    before_payment_status = models.CharField(max_length=20, blank=True, default='')
    after_payment_status = models.CharField(max_length=20, blank=True, default='')
    before_amount_collected = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    after_amount_collected = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order', 'created_at']),
        ]

    def __str__(self):
        return f'TestMealPaymentEvent #{self.pk} {self.action} order={self.order_id}'


class TestMealFunnelEvent(models.Model):
    """Deduped client instrumentation for Test Meal funnel analytics."""

    event_name = models.CharField(max_length=64, db_index=True)
    customer = models.ForeignKey(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='test_meal_funnel_events',
    )
    correlation_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    client_event_id = models.CharField(max_length=64)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['event_name', 'client_event_id', 'customer'],
                condition=Q(customer__isnull=False),
                name='test_meal_funnel_unique_customer_event',
            ),
            models.UniqueConstraint(
                fields=['event_name', 'client_event_id', 'correlation_id'],
                condition=Q(customer__isnull=True),
                name='test_meal_funnel_unique_anon_event',
            ),
        ]
        indexes = [
            models.Index(fields=['event_name', 'created_at']),
        ]

    def __str__(self):
        return f'TestMealFunnelEvent #{self.pk} {self.event_name}'


class MealDemandSnapshot(models.Model):
    """Frozen per-package cooking demand for a service date and meal period."""

    class MealPeriod(models.TextChoices):
        LUNCH = 'lunch', 'Lunch'
        DINNER = 'dinner', 'Dinner'

    class ConfirmationStatus(models.TextChoices):
        ESTIMATED = 'estimated', 'Estimated'
        CONFIRMED = 'confirmed', 'Confirmed'

    service_date = models.DateField()
    meal_period = models.CharField(max_length=20, choices=MealPeriod.choices)
    package = models.ForeignKey(
        'meals.MealCategory',
        on_delete=models.PROTECT,
        related_name='meal_demand_snapshots',
    )
    expected_meal_count = models.PositiveIntegerField()
    meal_off_count = models.PositiveIntegerField()
    final_cooking_count = models.PositiveIntegerField()
    total_customers = models.PositiveIntegerField(default=0)
    confirmation_status = models.CharField(
        max_length=20,
        choices=ConfirmationStatus.choices,
        default=ConfirmationStatus.CONFIRMED,
    )
    ingredient_requirements = models.JSONField(
        default=list,
        blank=True,
        help_text='Frozen ingredient quantity lines at capture time.',
    )
    captured_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-service_date', 'meal_period', 'package_id']
        constraints = [
            models.UniqueConstraint(
                fields=['service_date', 'meal_period', 'package'],
                name='unique_meal_demand_snapshot_slot_package',
            ),
        ]
        indexes = [
            models.Index(fields=['service_date', 'meal_period']),
            models.Index(fields=['confirmation_status']),
        ]

    def __str__(self):
        return (
            f'Demand {self.service_date} {self.meal_period} '
            f'package={self.package_id} final={self.final_cooking_count}'
        )


class LongMealBlockCancelRun(models.Model):
    """Ledger for one long meal-block auto-cancel pass per target business date."""

    class Status(models.TextChoices):
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    class EmailState(models.TextChoices):
        NOT_REQUIRED = 'not_required', 'Not required'
        PENDING = 'pending', 'Pending'
        SENT = 'sent', 'Sent'

    target_date = models.DateField(
        unique=True,
        help_text='Business date (meal-off timezone) this pass covers.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
        db_index=True,
    )
    cancelled_count = models.PositiveIntegerField(default=0)
    due_count = models.PositiveIntegerField(default=0)
    manual_review_count = models.PositiveIntegerField(default=0)
    email_state = models.CharField(
        max_length=20,
        choices=EmailState.choices,
        default=EmailState.PENDING,
    )
    error_text = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-target_date']
        verbose_name = 'Long meal-block cancel run'
        verbose_name_plural = 'Long meal-block cancel runs'

    def __str__(self):
        return (
            f'LongMealBlockCancelRun {self.target_date} '
            f'status={self.status} email={self.email_state}'
        )


class AutoMealSkipRun(models.Model):
    """Ledger for one automatic low-balance meal-skip pass per service date + period."""

    class Status(models.TextChoices):
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    service_date = models.DateField(
        help_text='Business service date (meal-off timezone) this pass covers.',
    )
    meal_period = models.CharField(
        max_length=10,
        choices=OrderDelivery.MealPeriod.choices,
        help_text='lunch or dinner period for this pass.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
        db_index=True,
    )
    checked_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    error_text = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-service_date', 'meal_period']
        verbose_name = 'Auto meal-skip run'
        verbose_name_plural = 'Auto meal-skip runs'
        constraints = [
            models.UniqueConstraint(
                fields=['service_date', 'meal_period'],
                name='unique_auto_meal_skip_run_date_period',
            ),
        ]

    def __str__(self):
        return (
            f'AutoMealSkipRun {self.service_date} {self.meal_period} '
            f'status={self.status}'
        )
