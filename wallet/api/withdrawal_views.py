"""Customer and admin withdrawal method / charge preview / settings APIs."""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from user_management.api.permissions import IsVerifiedAdmin
from wallet.api.permissions import IsVerifiedWalletCustomer
from wallet.api.withdrawal_serializers import (
    CustomerWithdrawalMethodSerializer,
    WithdrawChargePreviewResponseSerializer,
    WithdrawChargePreviewSerializer,
    WithdrawalMethodSettingsSerializer,
    WithdrawalSettingsUpdateSerializer,
)
from wallet.services.withdrawal_accounts import customer_method_descriptor
from wallet.services.withdrawal_charges import (
    WithdrawalChargeError,
    calculate_withdrawal_charge_for_method,
)
from wallet.services.withdrawal_settings import (
    WithdrawalSettingsError,
    list_withdrawal_method_settings,
    update_withdrawal_methods_bulk,
)

CUSTOMER_TAG = 'Customer Wallet'
ADMIN_TAG = 'Admin Wallet Withdrawal Settings'


class WalletWithdrawalMethodsView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=[CUSTOMER_TAG],
        operation_id='customerWalletWithdrawalMethodsList',
        summary='List enabled withdrawal payout methods',
        responses={
            200: CustomerWithdrawalMethodSerializer(many=True),
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(description='Identity not verified'),
        },
    )
    def get(self, request):
        methods = [
            customer_method_descriptor(row)
            for row in list_withdrawal_method_settings()
            if row.is_enabled
        ]
        return Response(CustomerWithdrawalMethodSerializer(methods, many=True).data)


class WalletWithdrawPreviewView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=[CUSTOMER_TAG],
        operation_id='customerWalletWithdrawPreview',
        summary='Preview withdrawal charge and net payout',
        request=WithdrawChargePreviewSerializer,
        responses={
            200: WithdrawChargePreviewResponseSerializer,
            400: OpenApiResponse(description='Validation or charge error'),
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(description='Identity not verified'),
            422: OpenApiResponse(description='Business validation failed'),
        },
    )
    def post(self, request):
        serializer = WithdrawChargePreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = calculate_withdrawal_charge_for_method(
                serializer.validated_data['amount'],
                serializer.validated_data['method'],
            )
        except (WithdrawalChargeError, WithdrawalSettingsError) as exc:
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                    'error_code': getattr(exc, 'code', 'INVALID_WITHDRAWAL_CHARGE'),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(
            {
                'method': result.method,
                'amount': f'{result.gross_amount:.2f}',
                'withdrawal_charge': f'{result.withdrawal_charge:.2f}',
                'net_payout_amount': f'{result.net_payout_amount:.2f}',
                'currency': 'BDT',
            }
        )


class AdminWithdrawalSettingsView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ADMIN_TAG],
        operation_id='adminWalletWithdrawalSettingsRetrieve',
        summary='Get withdrawal method configuration',
        responses={200: WithdrawalMethodSettingsSerializer(many=True)},
    )
    def get(self, request):
        rows = list_withdrawal_method_settings()
        return Response(WithdrawalMethodSettingsSerializer(rows, many=True).data)

    @extend_schema(
        tags=[ADMIN_TAG],
        operation_id='adminWalletWithdrawalSettingsUpdate',
        summary='Update withdrawal method configuration',
        request=WithdrawalSettingsUpdateSerializer,
        responses={
            200: WithdrawalMethodSettingsSerializer(many=True),
            400: OpenApiResponse(description='Validation error'),
            422: OpenApiResponse(description='Business validation failed'),
        },
    )
    def patch(self, request):
        serializer = WithdrawalSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            rows = update_withdrawal_methods_bulk(serializer.validated_data['methods'])
        except WithdrawalSettingsError as exc:
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                    'error_code': getattr(exc, 'code', 'INVALID_WITHDRAWAL_SETTINGS'),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(WithdrawalMethodSettingsSerializer(rows, many=True).data)
