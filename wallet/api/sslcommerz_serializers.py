from rest_framework import serializers

from wallet.api.serializers import _validate_funding_amount
from wallet.models import GatewayRechargeSession


class SslcommerzConfigSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    is_sandbox = serializers.BooleanField()


class SslcommerzSessionRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)

    def validate_amount(self, value):
        return _validate_funding_amount(value)


class SslcommerzSessionSerializer(serializers.ModelSerializer):
    gateway_url = serializers.SerializerMethodField(
        help_text='Hosted payment page. Null once the session is no longer payable.'
    )
    transaction_id = serializers.CharField(source='tran_id')
    wallet_transaction_public_id = serializers.UUIDField(
        source='wallet_transaction.public_id', default=None, allow_null=True
    )

    class Meta:
        model = GatewayRechargeSession
        fields = (
            'public_id',
            'status',
            'amount',
            'currency',
            'is_sandbox',
            'gateway_url',
            'transaction_id',
            'failure_reason',
            'wallet_transaction_public_id',
            'created_at',
            'completed_at',
        )
        read_only_fields = fields

    def get_gateway_url(self, obj) -> str | None:
        if obj.status != GatewayRechargeSession.Status.PENDING:
            return None
        return obj.gateway_url or None
