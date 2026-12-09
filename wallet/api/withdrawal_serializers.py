"""Serializers for withdrawal methods, charge preview, and admin settings."""

from decimal import Decimal

from rest_framework import serializers

from wallet.models import WITHDRAWAL_METHOD_CODES, WithdrawalMethodSettings
from wallet.services.ledger import MAX_FUNDING_AMOUNT, MIN_FUNDING_AMOUNT


def _validate_funding_amount(value: Decimal) -> Decimal:
    if value < MIN_FUNDING_AMOUNT:
        raise serializers.ValidationError(
            f'Amount must be at least {MIN_FUNDING_AMOUNT:.2f}.'
        )
    if value > MAX_FUNDING_AMOUNT:
        raise serializers.ValidationError(
            f'Amount must not exceed {MAX_FUNDING_AMOUNT:.2f}.'
        )
    return value.quantize(Decimal('0.01'))


class WithdrawalMethodFieldDescriptorSerializer(serializers.Serializer):
    name = serializers.CharField()
    label = serializers.CharField()
    input_type = serializers.CharField()
    required = serializers.BooleanField()


class CustomerWithdrawalMethodSerializer(serializers.Serializer):
    method = serializers.CharField()
    display_name = serializers.CharField()
    is_enabled = serializers.BooleanField()
    fixed_fee = serializers.CharField()
    percent_fee = serializers.CharField()
    percent_base_adjustment = serializers.CharField()
    min_amount = serializers.CharField(allow_null=True)
    max_amount = serializers.CharField(allow_null=True)
    required_fields = WithdrawalMethodFieldDescriptorSerializer(many=True)


class WithdrawChargePreviewSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.ChoiceField(choices=list(WITHDRAWAL_METHOD_CODES))

    def validate_amount(self, value: Decimal) -> Decimal:
        return _validate_funding_amount(value)


class WithdrawChargePreviewResponseSerializer(serializers.Serializer):
    method = serializers.CharField()
    amount = serializers.CharField()
    withdrawal_charge = serializers.CharField()
    net_payout_amount = serializers.CharField()
    currency = serializers.CharField(default='BDT')


class WithdrawRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.ChoiceField(choices=list(WITHDRAWAL_METHOD_CODES))
    payout_account = serializers.DictField(child=serializers.CharField(allow_blank=True))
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

    def validate_idempotency_key(self, value):
        if value is None or value == '':
            return None
        return value


class WithdrawalMethodSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = WithdrawalMethodSettings
        fields = (
            'method',
            'display_name',
            'is_enabled',
            'fixed_fee',
            'percent_fee',
            'percent_base_adjustment',
            'min_amount',
            'max_amount',
            'routing_number_required',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class WithdrawalMethodSettingsPatchItemSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=list(WITHDRAWAL_METHOD_CODES))
    display_name = serializers.CharField(required=False, max_length=64)
    is_enabled = serializers.BooleanField(required=False)
    fixed_fee = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=Decimal('0.00')
    )
    percent_fee = serializers.DecimalField(
        max_digits=8, decimal_places=4, required=False, min_value=Decimal('0.00')
    )
    percent_base_adjustment = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, min_value=Decimal('0.00')
    )
    min_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal('0.01'),
    )
    max_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal('0.01'),
    )
    routing_number_required = serializers.BooleanField(required=False)


class WithdrawalSettingsUpdateSerializer(serializers.Serializer):
    methods = WithdrawalMethodSettingsPatchItemSerializer(many=True)

    def validate_methods(self, value):
        if not value:
            raise serializers.ValidationError('At least one method update is required.')
        return value

    def validate(self, attrs):
        raw_methods = self.initial_data.get('methods') or []
        if isinstance(raw_methods, list):
            for row in raw_methods:
                if isinstance(row, dict) and 'formula' in row:
                    raise serializers.ValidationError(
                        {
                            'methods': [
                                {
                                    'formula': [
                                        'Arbitrary formula fields are not supported.'
                                    ]
                                }
                            ]
                        }
                    )
        return attrs


class WithdrawApproveSerializer(serializers.Serializer):
    external_ref = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default='',
    )
    admin_note = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default='',
    )
