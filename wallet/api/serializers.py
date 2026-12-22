from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from orders.services.meal_payment import MEAL_DELIVERY_PURPOSE
from orders.services.order_wallet_settings import get_order_wallet_settings
from user_management.validators import format_bd_phone_e164
from wallet.models import Wallet, WalletTransaction
from wallet.services.funding import (
    PROVIDER_RECHARGE_METHODS,
    resolve_recharge_minimum,
    sanitize_transaction_id,
)
from wallet.services.ledger import MAX_FUNDING_AMOUNT, MIN_FUNDING_AMOUNT


class MealPaymentInfoSerializer(serializers.Serializer):
    meal_name = serializers.CharField(allow_null=True)
    service_date = serializers.CharField(allow_null=True)
    meal_period = serializers.CharField(allow_null=True)
    order_public_id = serializers.CharField(allow_null=True)
    subscription_public_id = serializers.CharField(allow_null=True, required=False)
    delivery_public_id = serializers.CharField(allow_null=True)
    final_meal_price = serializers.CharField(allow_null=True, required=False)
    charge_source = serializers.CharField(allow_null=True, required=False)


class WalletSerializer(serializers.ModelSerializer):
    min_wallet_balance_to_order = serializers.SerializerMethodField()
    low_balance_reminder_threshold = serializers.SerializerMethodField()
    meal_stop_threshold = serializers.SerializerMethodField()
    minimum_recharge_amount = serializers.SerializerMethodField()
    is_first_time_recharge = serializers.SerializerMethodField()
    effective_minimum_recharge_amount = serializers.SerializerMethodField()
    withdrawable_balance = serializers.SerializerMethodField()

    class Meta:
        model = Wallet
        fields = (
            'public_id',
            'balance',
            'recharge_balance',
            'commission_balance',
            'withdrawable_balance',
            'currency',
            'status',
            'min_wallet_balance_to_order',
            'low_balance_reminder_threshold',
            'meal_stop_threshold',
            'minimum_recharge_amount',
            'is_first_time_recharge',
            'effective_minimum_recharge_amount',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_withdrawable_balance(self, obj):
        """Subscription-aware max withdrawable from recharge (commission excluded)."""
        return self._threshold_str(obj.withdrawable_balance)

    def _threshold_str(self, amount: Decimal) -> str:
        return f'{amount.quantize(Decimal("0.01")):.2f}'

    def _recharge_minimum(self, obj):
        cached = getattr(obj, '_resolved_recharge_minimum', None)
        if cached is None:
            cached = resolve_recharge_minimum(obj)
            obj._resolved_recharge_minimum = cached
        return cached

    def get_min_wallet_balance_to_order(self, obj):
        return self._threshold_str(get_order_wallet_settings().min_wallet_balance_to_order)

    def get_low_balance_reminder_threshold(self, obj):
        return self._threshold_str(get_order_wallet_settings().low_balance_reminder_threshold)

    def get_meal_stop_threshold(self, obj):
        return self._threshold_str(get_order_wallet_settings().meal_stop_threshold)

    def get_minimum_recharge_amount(self, obj):
        """Admin regular Minimum Recharge Amount (not customer-effective)."""
        return self._threshold_str(self._recharge_minimum(obj).regular_minimum)

    def get_is_first_time_recharge(self, obj):
        return self._recharge_minimum(obj).is_first_time

    def get_effective_minimum_recharge_amount(self, obj):
        return self._threshold_str(self._recharge_minimum(obj).effective_minimum)

class DeliveryFeeInfoSerializer(serializers.Serializer):
    payment_month = serializers.IntegerField(allow_null=True)
    payment_year = serializers.IntegerField(allow_null=True)
    period_label = serializers.CharField(allow_null=True)
    amount = serializers.CharField(allow_null=True)
    processed_by_admin = serializers.CharField(allow_null=True)
    reason = serializers.CharField(allow_null=True, required=False)


class WalletTransactionSerializer(serializers.ModelSerializer):
    """Customer-facing ledger row (no reviewer identity)."""

    meal_payment = serializers.SerializerMethodField()
    delivery_fee = serializers.SerializerMethodField()
    transaction_id = serializers.SerializerMethodField()
    withdraw = serializers.SerializerMethodField()
    customer_status = serializers.SerializerMethodField()

    class Meta:
        model = WalletTransaction
        fields = (
            'public_id',
            'type',
            'direction',
            'amount',
            'balance_after',
            'recharge_balance_after',
            'commission_balance_after',
            'status',
            'customer_status',
            'method',
            'transaction_id',
            'note',
            'reviewed_at',
            'rejection_reason',
            'meal_payment',
            'delivery_fee',
            'withdraw',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_transaction_id(self, obj):
        if obj.type == WalletTransaction.Type.RECHARGE and obj.external_ref:
            return obj.external_ref
        if obj.type == WalletTransaction.Type.WITHDRAW and obj.external_ref:
            return obj.external_ref
        return None

    def get_customer_status(self, obj):
        if obj.type != WalletTransaction.Type.WITHDRAW:
            return None
        from wallet.services.withdrawal_accounts import customer_facing_withdraw_status

        return customer_facing_withdraw_status(obj.status)

    def get_withdraw(self, obj):
        if obj.type != WalletTransaction.Type.WITHDRAW:
            return None
        from wallet.services.withdrawal_accounts import (
            customer_facing_withdraw_status,
            payout_account_summary_for_customer,
        )
        from wallet.services.withdrawal_charges import (
            resolve_net_payout,
            resolve_withdrawal_charge,
        )

        return {
            'method': obj.method,
            'payout_account': payout_account_summary_for_customer(obj.payout_account or {}),
            'withdrawal_charge': f'{resolve_withdrawal_charge(obj):.2f}',
            'net_payout_amount': f'{resolve_net_payout(obj):.2f}',
            'external_ref': obj.external_ref or None,
            'customer_status': customer_facing_withdraw_status(obj.status),
        }

    def get_meal_payment(self, obj):
        if obj.type != WalletTransaction.Type.PAYMENT:
            return None
        metadata = obj.metadata or {}
        if metadata.get('purpose') != MEAL_DELIVERY_PURPOSE:
            return None
        return {
            'meal_name': metadata.get('meal_name'),
            'service_date': metadata.get('service_date'),
            'meal_period': metadata.get('meal_period'),
            'order_public_id': metadata.get('order_public_id'),
            'subscription_public_id': metadata.get('subscription_public_id'),
            'delivery_public_id': metadata.get('delivery_public_id'),
            'final_meal_price': metadata.get('final_meal_price'),
            'charge_source': metadata.get('charge_source'),
        }

    def get_delivery_fee(self, obj):
        if obj.type != WalletTransaction.Type.DELIVERY_FEE_PAYMENT:
            return None
        metadata = obj.metadata or {}
        purpose = (
            metadata.get('delivery_fee_purpose')
            or metadata.get('purpose')
            or 'monthly_delivery_fee'
        )
        if purpose in {'per_meal', 'per_meal_delivery_fee'}:
            fee_kind = 'per_meal'
        elif purpose in {'delivery_fee', 'monthly', 'monthly_delivery_fee'}:
            fee_kind = 'monthly'
        else:
            fee_kind = purpose
        month = metadata.get('payment_month')
        year = metadata.get('payment_year')
        period_label = None
        if month and year:
            import calendar

            try:
                period_label = f'{calendar.month_name[int(month)]} {int(year)}'
            except (TypeError, ValueError, IndexError):
                period_label = None
        return {
            'fee_kind': fee_kind,
            'purpose': purpose,
            'payment_month': month,
            'payment_year': year,
            'period_label': period_label,
            'amount': f'{obj.amount.quantize(Decimal("0.01")):.2f}',
            'processed_by_admin': metadata.get('actor_admin_name'),
            'reason': metadata.get('reason'),
            'delivery_public_id': metadata.get('delivery_public_id'),
            'service_date': metadata.get('service_date'),
            'meal_period': metadata.get('meal_period'),
        }


def _validate_funding_amount(value: Decimal) -> Decimal:
    if value is None:
        raise serializers.ValidationError('Amount is required.')
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise serializers.ValidationError('Amount must be a valid decimal number.') from exc
    if amount <= 0:
        raise serializers.ValidationError('Amount must be greater than zero.')
    if amount < MIN_FUNDING_AMOUNT:
        raise serializers.ValidationError(f'Amount must be at least {MIN_FUNDING_AMOUNT}.')
    if amount > MAX_FUNDING_AMOUNT:
        raise serializers.ValidationError(f'Amount must not exceed {MAX_FUNDING_AMOUNT}.')
    if amount.as_tuple().exponent < -2:
        raise serializers.ValidationError('Amount must have at most 2 decimal places.')
    return amount.quantize(Decimal('0.01'))


class RechargeRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    payment_method = serializers.CharField(max_length=20)
    transaction_id = serializers.CharField(max_length=255)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    idempotency_key = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
    )

    def validate_amount(self, value: Decimal) -> Decimal:
        return _validate_funding_amount(value)

    def validate_payment_method(self, value: str) -> str:
        normalized = (value or '').strip().lower()
        if normalized not in PROVIDER_RECHARGE_METHODS:
            raise serializers.ValidationError(
                'payment_method must be one of: bkash, nagad, bank.'
            )
        return normalized

    def validate_transaction_id(self, value: str) -> str:
        sanitized = sanitize_transaction_id(value)
        if not sanitized:
            raise serializers.ValidationError('transaction_id is required.')
        return sanitized

    def validate_idempotency_key(self, value):
        if value is None or value == '':
            return None
        return value


class FundingResponseSerializer(serializers.Serializer):
    wallet = WalletSerializer()
    transaction = WalletTransactionSerializer()


class FundingRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default='',
    )


class AdminFundingRequestSerializer(serializers.ModelSerializer):
    transaction_id = serializers.SerializerMethodField()
    customer_public_id = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    reviewed_by_email = serializers.SerializerMethodField()
    reviewed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    meal_service_restored = serializers.SerializerMethodField(
        help_text=(
            'True when this admin action cleared low-balance meal-stop '
            '(recharge approve or withdraw reject); otherwise false '
            '(list/detail/recharge reject/withdraw approve).'
        ),
    )
    has_active_subscription = serializers.SerializerMethodField()
    wallet_balance = serializers.SerializerMethodField()
    wallet_recharge_balance = serializers.SerializerMethodField()
    wallet_commission_balance = serializers.SerializerMethodField()
    wallet_withdrawable_balance = serializers.SerializerMethodField()
    withdrawal_charge = serializers.SerializerMethodField()
    net_payout_amount = serializers.SerializerMethodField()
    payout_account = serializers.SerializerMethodField()
    charge_config_snapshot = serializers.JSONField(read_only=True)
    admin_note = serializers.CharField(read_only=True)
    external_ref = serializers.CharField(read_only=True)

    class Meta:
        model = WalletTransaction
        fields = (
            'public_id',
            'type',
            'direction',
            'amount',
            'withdrawal_charge',
            'net_payout_amount',
            'balance_after',
            'status',
            'method',
            'transaction_id',
            'external_ref',
            'note',
            'admin_note',
            'payout_account',
            'charge_config_snapshot',
            'customer_public_id',
            'customer_email',
            'customer_name',
            'customer_phone',
            'has_active_subscription',
            'wallet_balance',
            'wallet_recharge_balance',
            'wallet_commission_balance',
            'wallet_withdrawable_balance',
            'reviewed_by_id',
            'reviewed_by_email',
            'reviewed_at',
            'rejection_reason',
            'meal_service_restored',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_transaction_id(self, obj):
        if obj.external_ref:
            return obj.external_ref
        return None

    def get_customer_public_id(self, obj):
        return str(obj.wallet.customer.public_id)

    def get_customer_email(self, obj):
        return obj.wallet.customer.user.email

    def get_customer_name(self, obj):
        user = obj.wallet.customer.user
        return (user.get_full_name() or user.username or '').strip()

    def get_customer_phone(self, obj):
        return format_bd_phone_e164(obj.wallet.customer.phone)

    def get_reviewed_by_email(self, obj):
        if obj.reviewed_by_id is None:
            return None
        return obj.reviewed_by.email

    def get_meal_service_restored(self, obj):
        if 'meal_service_restored' in self.context:
            return bool(self.context['meal_service_restored'])
        return bool(getattr(obj, 'meal_service_restored', False))

    def get_has_active_subscription(self, obj):
        from orders.services.subscription_service import get_active_subscription

        return get_active_subscription(obj.wallet.customer) is not None

    def _money(self, value: Decimal) -> str:
        return f'{Decimal(value).quantize(Decimal("0.01")):.2f}'

    def get_wallet_balance(self, obj):
        return self._money(obj.wallet.balance)

    def get_wallet_recharge_balance(self, obj):
        return self._money(obj.wallet.recharge_balance)

    def get_wallet_commission_balance(self, obj):
        return self._money(obj.wallet.commission_balance)

    def get_wallet_withdrawable_balance(self, obj):
        return self._money(obj.wallet.withdrawable_balance)

    def get_withdrawal_charge(self, obj):
        if obj.type != WalletTransaction.Type.WITHDRAW:
            return None
        from wallet.services.withdrawal_charges import resolve_withdrawal_charge

        return self._money(resolve_withdrawal_charge(obj))

    def get_net_payout_amount(self, obj):
        if obj.type != WalletTransaction.Type.WITHDRAW:
            return None
        from wallet.services.withdrawal_charges import resolve_net_payout

        return self._money(resolve_net_payout(obj))

    def get_payout_account(self, obj):
        if obj.type != WalletTransaction.Type.WITHDRAW:
            return None
        return obj.payout_account or {}
