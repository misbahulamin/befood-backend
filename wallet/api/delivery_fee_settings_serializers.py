"""Admin serializers for delivery fee settings and Both pricing tiers."""

from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from wallet.models import DeliveryFeePricingTier, DeliveryFeeSettings
from wallet.services.delivery_fee_settings import (
    DeliveryFeeSettingsError,
    validate_billing_window,
)
from wallet.services.ledger import MAX_FUNDING_AMOUNT, MIN_FUNDING_AMOUNT


def _positive_amount(value) -> Decimal:
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise serializers.ValidationError('Amount must be a valid decimal.') from exc
    if amount <= 0:
        raise serializers.ValidationError('Amount must be greater than zero.')
    if amount < MIN_FUNDING_AMOUNT:
        raise serializers.ValidationError(f'Amount must be at least {MIN_FUNDING_AMOUNT}.')
    if amount > MAX_FUNDING_AMOUNT:
        raise serializers.ValidationError(f'Amount must not exceed {MAX_FUNDING_AMOUNT}.')
    return amount.quantize(Decimal('0.01'))


class DeliveryFeePricingTierSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryFeePricingTier
        fields = (
            'id',
            'min_subscribers',
            'max_subscribers',
            'amount',
            'is_active',
            'sort_order',
            'code',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'created_at', 'updated_at')


class DeliveryFeePricingTierWriteSerializer(serializers.Serializer):
    min_subscribers = serializers.IntegerField(min_value=1)
    max_subscribers = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    is_active = serializers.BooleanField(required=False, default=True)
    sort_order = serializers.IntegerField(required=False, default=0)
    code = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_amount(self, value):
        return _positive_amount(value)


class DeliveryFeeSettingsSerializer(serializers.ModelSerializer):
    tiers = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryFeeSettings
        fields = (
            'per_meal_enabled',
            'monthly_enabled',
            'per_meal_amount',
            'monthly_lunch_amount',
            'monthly_dinner_amount',
            'billing_start_day',
            'billing_end_day',
            'min_wallet_balance_for_fee',
            'automation_enabled',
            'retry_delay_minutes',
            'billing_timezone',
            'updated_at',
            'tiers',
        )
        read_only_fields = fields

    def get_tiers(self, obj):
        qs = DeliveryFeePricingTier.objects.order_by('sort_order', 'min_subscribers', 'id')
        return DeliveryFeePricingTierSerializer(qs, many=True).data


class DeliveryFeeSettingsUpdateSerializer(serializers.Serializer):
    per_meal_enabled = serializers.BooleanField(required=False)
    monthly_enabled = serializers.BooleanField(required=False)
    per_meal_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    monthly_lunch_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    monthly_dinner_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    billing_start_day = serializers.IntegerField(min_value=1, max_value=28, required=False)
    billing_end_day = serializers.IntegerField(min_value=1, max_value=28, required=False)
    min_wallet_balance_for_fee = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False
    )
    automation_enabled = serializers.BooleanField(required=False)
    retry_delay_minutes = serializers.IntegerField(min_value=1, max_value=1440, required=False)
    billing_timezone = serializers.CharField(required=False, max_length=64)

    def validate_per_meal_amount(self, value):
        return _positive_amount(value)

    def validate_monthly_lunch_amount(self, value):
        return _positive_amount(value)

    def validate_monthly_dinner_amount(self, value):
        return _positive_amount(value)

    def validate(self, attrs):
        settings_obj = self.context.get('settings')
        start = attrs.get(
            'billing_start_day',
            getattr(settings_obj, 'billing_start_day', 5),
        )
        end = attrs.get(
            'billing_end_day',
            getattr(settings_obj, 'billing_end_day', 15),
        )
        try:
            validate_billing_window(start, end)
        except DeliveryFeeSettingsError as exc:
            raise serializers.ValidationError({'billing_window': list(exc.messages)}) from exc
        return attrs


class DeliveryFeeBillingPreviewSerializer(serializers.Serializer):
    sub_location_public_id = serializers.UUIDField()
