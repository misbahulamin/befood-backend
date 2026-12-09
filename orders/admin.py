from django.contrib import admin

from .models import (
    AutoMealSkipRun,
    Cart,
    CartItem,
    ChurnFollowUp,
    CustomerSubscription,
    DeliveryActivityLog,
    DeliveryManDailySummary,
    GuestMealOrder,
    LongMealBlockCancelRun,
    MealDemandSnapshot,
    MealOffSettings,
    Order,
    OrderDelivery,
    OrderItem,
    OrderReview,
    OrderStatusHistory,
    OrderWalletSettings,
    SubscriptionCancellation,
    TestMealFunnelEvent,
    TestMealOrder,
    TestMealPaymentEvent,
)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'customer', 'outlet', 'created_at')
    search_fields = ('customer__user__email',)


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'cart', 'meal', 'quantity', 'unit_price')
    search_fields = ('cart__id', 'meal__meal_name')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'customer',
        'meal_name_snapshot',
        'meal_type_snapshot',
        'meal_period_snapshot',
        'order_status',
        'order_start_date',
        'order_end_date',
        'order_month',
        'total_price_snapshot',
        'created_at',
    )
    list_filter = (
        'order_status',
        'meal_type_snapshot',
        'meal_period_snapshot',
        'order_month',
        'created_at',
    )
    search_fields = ('customer__user__email', 'meal_name_snapshot', 'order_month')
    readonly_fields = (
        'meal_name_snapshot',
        'meal_type_snapshot',
        'meal_period_snapshot',
        'total_price_snapshot',
        'per_meal_price_snapshot',
        'order_start_date',
        'order_end_date',
        'service_days_count',
        'order_month',
        'created_at',
        'updated_at',
    )


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'meal', 'quantity', 'line_total')
    search_fields = ('order__id', 'meal__meal_name')


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'from_status', 'to_status', 'changed_by', 'created_at')
    search_fields = ('order__id', 'from_status', 'to_status')
    readonly_fields = ('created_at',)


@admin.register(OrderReview)
class OrderReviewAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'rating', 'created_at')
    search_fields = ('order__id',)


@admin.register(CustomerSubscription)
class CustomerSubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'public_id',
        'customer',
        'meal_name_snapshot',
        'meal_period_snapshot',
        'status',
        'started_on',
        'cancel_effective_on',
        'cancelled_at',
        'created_at',
    )
    list_filter = ('status', 'meal_period_snapshot', 'started_on', 'created_at')
    search_fields = (
        'public_id',
        'customer__user__email',
        'meal_name_snapshot',
    )
    readonly_fields = (
        'public_id',
        'meal_name_snapshot',
        'meal_period_snapshot',
        'created_at',
        'updated_at',
    )
    raw_id_fields = ('customer', 'meal')
    date_hierarchy = 'started_on'


@admin.register(SubscriptionCancellation)
class SubscriptionCancellationAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'subscription',
        'customer',
        'reason_code',
        'cancelled_by',
        'created_at',
    )
    list_filter = ('reason_code', 'cancelled_by', 'created_at')
    search_fields = (
        'subscription__public_id',
        'customer__user__email',
        'reason_text',
    )
    readonly_fields = ('created_at',)
    raw_id_fields = ('subscription', 'customer')
    date_hierarchy = 'created_at'


@admin.register(ChurnFollowUp)
class ChurnFollowUpAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'public_id',
        'customer',
        'status',
        'admin',
        'updated_at',
        'created_at',
    )
    list_filter = ('status', 'updated_at')
    search_fields = (
        'public_id',
        'customer__user__email',
        'note',
    )
    readonly_fields = ('public_id', 'created_at', 'updated_at')
    raw_id_fields = ('customer', 'admin')
    date_hierarchy = 'created_at'


@admin.register(OrderDelivery)
class OrderDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'order',
        'subscription',
        'service_date',
        'meal_period',
        'status',
        'logistics_status',
        'delivered_by_rider',
        'payment_status',
        'charged_amount',
        'skip_source',
        'delivery_label_snapshot',
        'delivery_area_snapshot',
        'marked_by',
        'marked_at',
        'delivered_at',
        'created_at',
    )
    list_filter = (
        'status',
        'logistics_status',
        'payment_status',
        'skip_source',
        'meal_period',
        'service_date',
        'created_at',
    )
    search_fields = (
        'order__id',
        'order__customer__user__email',
        'subscription__public_id',
        'subscription__customer__user__email',
        'note',
        'delivery_full_address_snapshot',
        'delivery_label_snapshot',
    )
    readonly_fields = (
        'public_id',
        'created_at',
        'updated_at',
        'marked_at',
        'delivered_at',
        'payment_status',
        'charged_amount',
        'wallet_transaction',
        'delivery_label_snapshot',
        'delivery_full_address_snapshot',
        'delivery_area_snapshot',
        'delivery_city_snapshot',
        'delivery_building_name_snapshot',
        'delivery_floor_snapshot',
        'delivery_flat_number_snapshot',
        'delivery_latitude_snapshot',
        'delivery_longitude_snapshot',
        'completion_latitude',
        'completion_longitude',
        'delivery_duration_seconds',
    )
    date_hierarchy = 'service_date'
    autocomplete_fields = ('delivery_place',)
    raw_id_fields = (
        'wallet_transaction',
        'order',
        'subscription',
        'test_meal_order',
        'delivered_by_rider',
        'logistics_zone',
        'logistics_location',
        'logistics_sub_location',
    )


@admin.register(DeliveryActivityLog)
class DeliveryActivityLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'delivery', 'rider', 'status', 'source', 'timestamp')
    list_filter = ('status', 'source')
    search_fields = ('delivery__public_id', 'note')
    raw_id_fields = ('delivery', 'rider')
    readonly_fields = ('timestamp',)


@admin.register(DeliveryManDailySummary)
class DeliveryManDailySummaryAdmin(admin.ModelAdmin):
    list_display = (
        'rider',
        'date',
        'lunch_count',
        'dinner_count',
        'total_delivery',
        'completed_count',
        'failed_count',
        'average_time_seconds',
    )
    list_filter = ('date',)
    raw_id_fields = ('rider',)
    date_hierarchy = 'date'


@admin.register(MealOffSettings)
class MealOffSettingsAdmin(admin.ModelAdmin):
    list_display = ('timezone', 'lunch_off_time', 'dinner_off_time', 'updated_at')
    readonly_fields = ('updated_at',)


@admin.register(OrderWalletSettings)
class OrderWalletSettingsAdmin(admin.ModelAdmin):
    list_display = (
        'min_wallet_balance_to_order',
        'low_balance_reminder_threshold',
        'meal_stop_threshold',
        'minimum_recharge_amount',
        'guest_meal_box_price',
        'guest_meal_monthly_limit',
        'test_meal_box_price',
        'test_meal_lifetime_quota',
        'max_meal_block_days',
        'updated_at',
    )
    readonly_fields = ('updated_at',)


@admin.register(LongMealBlockCancelRun)
class LongMealBlockCancelRunAdmin(admin.ModelAdmin):
    list_display = (
        'target_date',
        'status',
        'cancelled_count',
        'due_count',
        'manual_review_count',
        'email_state',
        'started_at',
        'finished_at',
    )
    list_filter = ('status', 'email_state')
    readonly_fields = (
        'target_date',
        'status',
        'cancelled_count',
        'due_count',
        'manual_review_count',
        'email_state',
        'error_text',
        'started_at',
        'finished_at',
        'updated_at',
    )
    ordering = ('-target_date',)


@admin.register(AutoMealSkipRun)
class AutoMealSkipRunAdmin(admin.ModelAdmin):
    list_display = (
        'service_date',
        'meal_period',
        'status',
        'checked_count',
        'skipped_count',
        'error_count',
        'started_at',
        'finished_at',
    )
    list_filter = ('status', 'meal_period')
    readonly_fields = (
        'service_date',
        'meal_period',
        'status',
        'checked_count',
        'skipped_count',
        'error_count',
        'error_text',
        'started_at',
        'finished_at',
        'updated_at',
    )
    ordering = ('-service_date', 'meal_period')


@admin.register(GuestMealOrder)
class GuestMealOrderAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'customer',
        'service_date',
        'meal_period',
        'quantity',
        'total_amount',
        'status',
        'created_at',
    )
    list_filter = ('status', 'meal_period', 'service_date')
    search_fields = (
        'public_id',
        'customer__user__email',
        'customer__phone',
        'idempotency_key',
    )
    raw_id_fields = ('customer', 'subscription', 'delivery', 'wallet_transaction')
    readonly_fields = (
        'public_id',
        'customer',
        'subscription',
        'delivery',
        'service_date',
        'meal_period',
        'quantity',
        'base_meal_price',
        'box_price',
        'unit_price',
        'total_amount',
        'status',
        'wallet_transaction',
        'idempotency_key',
        'created_at',
        'updated_at',
    )
    date_hierarchy = 'service_date'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TestMealOrder)
class TestMealOrderAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'customer',
        'package',
        'service_date',
        'meal_period',
        'total_price',
        'order_status',
        'payment_status',
        'created_at',
    )
    list_filter = ('order_status', 'payment_status', 'meal_period', 'service_date')
    search_fields = (
        'public_id',
        'customer__user__email',
        'customer__phone',
        'idempotency_key',
        'package_name_snapshot',
    )
    raw_id_fields = ('customer', 'package', 'address', 'payment_recorded_by')
    readonly_fields = (
        'public_id',
        'customer',
        'package',
        'package_name_snapshot',
        'service_date',
        'meal_period',
        'special_instructions',
        'meal_price',
        'box_charge',
        'total_price',
        'currency',
        'address',
        'address_label_snapshot',
        'address_full_snapshot',
        'address_area_snapshot',
        'address_city_snapshot',
        'address_building_name_snapshot',
        'address_floor_snapshot',
        'address_flat_number_snapshot',
        'address_latitude_snapshot',
        'address_longitude_snapshot',
        'delivery_window_start',
        'delivery_window_end',
        'order_status',
        'payment_status',
        'payment_method',
        'amount_collected',
        'paid_at',
        'payment_notes',
        'payment_recorded_by',
        'source_channel',
        'idempotency_key',
        'cancelled_at',
        'cancellation_reason',
        'delivered_at',
        'created_at',
        'updated_at',
    )
    date_hierarchy = 'service_date'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TestMealPaymentEvent)
class TestMealPaymentEventAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'order',
        'action',
        'actor',
        'after_payment_status',
        'after_amount_collected',
        'created_at',
    )
    list_filter = ('action', 'created_at')
    raw_id_fields = ('order', 'actor')
    readonly_fields = (
        'order',
        'action',
        'actor',
        'before_payment_status',
        'after_payment_status',
        'before_amount_collected',
        'after_amount_collected',
        'notes',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TestMealFunnelEvent)
class TestMealFunnelEventAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'event_name',
        'customer',
        'correlation_id',
        'client_event_id',
        'created_at',
    )
    list_filter = ('event_name', 'created_at')
    search_fields = ('client_event_id', 'correlation_id', 'event_name')
    raw_id_fields = ('customer',)
    readonly_fields = (
        'event_name',
        'customer',
        'correlation_id',
        'client_event_id',
        'metadata',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(MealDemandSnapshot)
class MealDemandSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        'service_date',
        'meal_period',
        'package',
        'expected_meal_count',
        'meal_off_count',
        'final_cooking_count',
        'confirmation_status',
        'captured_at',
        'confirmed_at',
    )
    list_filter = ('meal_period', 'confirmation_status', 'service_date')
    search_fields = ('package__meal_name',)
    readonly_fields = (
        'service_date',
        'meal_period',
        'package',
        'expected_meal_count',
        'meal_off_count',
        'final_cooking_count',
        'total_customers',
        'confirmation_status',
        'ingredient_requirements',
        'captured_at',
        'confirmed_at',
        'created_at',
        'updated_at',
    )
    date_hierarchy = 'service_date'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
