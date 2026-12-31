from django.contrib import admin

from wallet.models import (
    DeliveryFeePayment,
    DeliveryFeePricingTier,
    DeliveryFeeSettings,
    GatewayRechargeSession,
    Wallet,
    WalletTransaction,
    WithdrawalMethodSettings,
)


@admin.register(WithdrawalMethodSettings)
class WithdrawalMethodSettingsAdmin(admin.ModelAdmin):
    list_display = (
        'method',
        'display_name',
        'is_enabled',
        'fixed_fee',
        'percent_fee',
        'percent_base_adjustment',
        'min_amount',
        'max_amount',
        'routing_number_required',
        'updated_at',
    )
    list_filter = ('is_enabled', 'method')
    ordering = ('method',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(DeliveryFeeSettings)
class DeliveryFeeSettingsAdmin(admin.ModelAdmin):
    list_display = (
        'pk',
        'per_meal_enabled',
        'monthly_enabled',
        'per_meal_amount',
        'monthly_lunch_amount',
        'monthly_dinner_amount',
        'billing_start_day',
        'billing_end_day',
        'automation_enabled',
        'updated_at',
    )
    readonly_fields = ('updated_at',)

    def has_add_permission(self, request):
        return not DeliveryFeeSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliveryFeePricingTier)
class DeliveryFeePricingTierAdmin(admin.ModelAdmin):
    list_display = (
        'code',
        'min_subscribers',
        'max_subscribers',
        'amount',
        'is_active',
        'sort_order',
        'updated_at',
    )
    list_filter = ('is_active',)
    ordering = ('sort_order', 'min_subscribers', 'id')
    search_fields = ('code',)


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'customer',
        'balance',
        'currency',
        'status',
        'created_at',
        'updated_at',
    )
    list_filter = ('status', 'currency')
    search_fields = (
        'public_id',
        'customer__user__email',
        'customer__user__username',
        'customer__phone',
    )
    readonly_fields = (
        'public_id',
        'balance',
        'created_at',
        'updated_at',
    )
    ordering = ('-created_at',)
    fieldsets = (
        (
            'Identity',
            {'fields': ('public_id', 'customer')},
        ),
        (
            'Balance',
            {
                'fields': ('balance', 'currency', 'status'),
                'description': (
                    'Balance is read-only in admin. Corrections must go through '
                    'the ledger service (future adjustment type), not raw edits.'
                ),
            },
        ),
        (
            'Timestamps',
            {'fields': ('created_at', 'updated_at')},
        ),
    )


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'invoice_number',
        'wallet',
        'type',
        'direction',
        'amount',
        'balance_after',
        'status',
        'method',
        'created_at',
    )
    list_filter = ('type', 'direction', 'status', 'method')
    search_fields = (
        'public_id',
        'invoice_number',
        'external_ref',
        'idempotency_key',
        'note',
        'wallet__public_id',
        'wallet__customer__user__email',
    )
    readonly_fields = (
        'public_id',
        'invoice_number',
        'wallet',
        'type',
        'direction',
        'amount',
        'balance_after',
        'status',
        'method',
        'external_ref',
        'idempotency_key',
        'created_at',
        'updated_at',
    )
    ordering = ('-created_at',)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliveryFeePayment)
class DeliveryFeePaymentAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'customer',
        'amount',
        'payment_year',
        'payment_month',
        'status',
        'source',
        'deducted_by_admin',
        'created_at',
    )
    list_filter = ('status', 'source', 'payment_year', 'payment_month')
    search_fields = (
        'public_id',
        'reason',
        'customer__user__email',
        'customer__user__username',
        'customer__phone',
        'wallet_transaction__public_id',
    )
    readonly_fields = (
        'public_id',
        'customer',
        'amount',
        'payment_month',
        'payment_year',
        'status',
        'deducted_by_admin',
        'wallet_transaction',
        'reason',
        'source',
        'fee_rule_code',
        'service_area_public_id',
        'metadata',
        'created_at',
        'updated_at',
    )
    ordering = ('-payment_year', '-payment_month', '-created_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GatewayRechargeSession)
class GatewayRechargeSessionAdmin(admin.ModelAdmin):
    """Read-only: the state follows the payment gateway and the ledger."""

    list_display = (
        'tran_id',
        'wallet',
        'amount',
        'status',
        'failure_reason',
        'is_sandbox',
        'created_at',
        'completed_at',
    )
    list_filter = ('status', 'is_sandbox')
    search_fields = ('tran_id', 'val_id', 'public_id', 'wallet__customer__user__email')
    ordering = ('-created_at',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
