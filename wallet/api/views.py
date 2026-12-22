from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from wallet.api.permissions import IsVerifiedWalletCustomer
from wallet.models import WalletTransaction
from wallet.services.funding import (
    BelowRegularRechargePendingError,
    DuplicateProviderRefError,
    FirstTimeFloorConflictError,
    FundingRequestConflictError,
    RechargeBelowMinimumError,
    approve_recharge,
    approve_withdraw,
    reject_recharge,
    reject_withdraw,
    request_recharge,
    request_withdraw,
)
from wallet.services.ledger import (
    IdempotencyConflictError,
    InsufficientFundsError,
    InvalidAmountError,
    ManualFundingDisabledError,
    PendingTransactionError,
    PlatformFloatError,
    WalletFrozenError,
    get_or_create_wallet,
)

from wallet.api.withdrawal_serializers import WithdrawRequestSerializer
from wallet.services.withdrawal_accounts import WithdrawalAccountError
from wallet.services.withdrawal_charges import WithdrawalChargeError
from wallet.services.withdrawal_settings import WithdrawalSettingsError

from .serializers import (
    FundingRejectSerializer,
    FundingResponseSerializer,
    RechargeRequestSerializer,
    WalletSerializer,
    WalletTransactionSerializer,
)


class WalletTransactionPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50


def _customer_profile(request):
    return getattr(request.user, 'customer_profile', None)


def _funding_error_response(exc):
    if isinstance(exc, RechargeBelowMinimumError):
        return Response(
            {
                'detail': str(exc),
                'code': 'RECHARGE_BELOW_MINIMUM',
                'minimum_recharge_amount': f'{exc.minimum:.2f}',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(
        exc,
        (
            IdempotencyConflictError,
            PlatformFloatError,
            DuplicateProviderRefError,
            FundingRequestConflictError,
            BelowRegularRechargePendingError,
            FirstTimeFloorConflictError,
        ),
    ):
        payload = {'detail': str(exc)}
        code = getattr(exc, 'code', None)
        if code:
            payload['code'] = code
        return Response(payload, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, (InvalidAmountError, InsufficientFundsError, WalletFrozenError)):
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(
        exc,
        (WithdrawalAccountError, WithdrawalChargeError, WithdrawalSettingsError),
    ):
        return Response(
            {
                'success': False,
                'message': str(exc),
                'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                'error_code': getattr(exc, 'code', 'INVALID_WITHDRAWAL'),
            },
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if isinstance(exc, ManualFundingDisabledError):
        return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
    if isinstance(exc, PendingTransactionError):
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


def _resolve_idempotency_key(request, validated_data):
    header_key = request.headers.get('Idempotency-Key') or request.META.get('HTTP_IDEMPOTENCY_KEY')
    body_key = validated_data.get('idempotency_key')
    return header_key or body_key or None


class WalletDetailView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Get caller wallet summary',
        description=(
            'Returns the authenticated identity-verified customer\'s wallet '
            '(phone or email or social — email not required for phone users). '
            'Creates an active BDT wallet with balance 0.00 on first access. '
            'Includes admin-configured thresholds: min_wallet_balance_to_order '
            '(subscribe floor), low_balance_reminder_threshold, meal_stop_threshold, '
            'and minimum_recharge_amount (regular recharge floor). Also exposes '
            'is_first_time_recharge and effective_minimum_recharge_amount '
            '(Subscription Minimum when first-time, otherwise regular minimum). '
            'withdrawable_balance is max(0, recharge_balance - meal_stop_threshold) '
            'while subscribed; after cancel it is max(0, recharge_balance - '
            'finalized_meal_liability) using the same per-meal charge amounts as '
            'delivery charging. '
            '(commission is never withdrawable). '
            'Clients must use public_id, never the integer primary key.'
        ),
        responses={
            200: WalletSerializer,
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(
                description=(
                    'Identity not verified (phone/email/social) or not a customer; '
                    'detail uses wallet identity message'
                )
            ),
        },
    )
    def get(self, request):
        profile = _customer_profile(request)
        if profile is None:
            return Response(
                {'detail': 'Customer profile is required.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        wallet = get_or_create_wallet(profile)
        return Response(WalletSerializer(wallet).data)


class WalletTransactionViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsVerifiedWalletCustomer]
    serializer_class = WalletTransactionSerializer
    pagination_class = WalletTransactionPagination
    lookup_field = 'public_id'
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        profile = _customer_profile(self.request)
        if profile is None:
            return WalletTransaction.objects.none()
        wallet = get_or_create_wallet(profile)
        return WalletTransaction.objects.filter(wallet=wallet).order_by('-created_at')

    @extend_schema(
        tags=['Customer Wallet'],
        summary='List wallet transactions',
        description=(
            'Paginated ledger newest-first. Meal charges use type=payment with meal_payment. '
            'Delivery-fee debits use type=delivery_fee_payment with delivery_fee '
            '(billing month/year, amount, processed_by_admin).'
        ),
        parameters=[
            OpenApiParameter(name='page', type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='page_size', type=int, location=OpenApiParameter.QUERY),
        ],
        responses={200: WalletTransactionSerializer(many=True)},
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Get wallet transaction by public_id',
        responses={
            200: WalletTransactionSerializer,
            404: OpenApiResponse(description='Transaction not found for this wallet'),
        },
    )
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)


class WalletRechargeView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Submit wallet recharge request (manual verification)',
        description=(
            'Creates a pending recharge request. Balance is NOT credited until a verified '
            'admin approves. Requires payment_method (bkash|nagad|bank) and transaction_id. '
            'Optional Idempotency-Key prevents duplicate creates on retries. '
            'Phone-verified customers may submit without email verification.'
        ),
        request=RechargeRequestSerializer,
        parameters=[
            OpenApiParameter(
                name='Idempotency-Key',
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
            ),
        ],
        responses={
            200: FundingResponseSerializer,
            400: OpenApiResponse(description='Invalid amount/method/transaction_id or frozen wallet'),
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(
                description=(
                    'Manual funding disabled, or identity not verified '
                    '(phone/email/social required; email not mandatory for phone users)'
                )
            ),
            409: OpenApiResponse(
                description='Idempotency conflict or duplicate provider transaction id'
            ),
        },
        examples=[
            OpenApiExample(
                'Recharge via bKash',
                value={
                    'amount': '500.00',
                    'payment_method': 'bkash',
                    'transaction_id': 'TX123456',
                    'note': 'Sent from personal bKash',
                },
                request_only=True,
            ),
        ],
    )
    def post(self, request):
        profile = _customer_profile(request)
        if profile is None:
            return Response(
                {'detail': 'Customer profile is required.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = RechargeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = _resolve_idempotency_key(request, serializer.validated_data)
        try:
            wallet, txn, _created = request_recharge(
                profile,
                serializer.validated_data['amount'],
                payment_method=serializer.validated_data['payment_method'],
                transaction_id=serializer.validated_data['transaction_id'],
                note=serializer.validated_data.get('note') or '',
                idempotency_key=idempotency_key,
            )
        except (
            IdempotencyConflictError,
            DuplicateProviderRefError,
            RechargeBelowMinimumError,
            InvalidAmountError,
            InsufficientFundsError,
            WalletFrozenError,
            ManualFundingDisabledError,
            PlatformFloatError,
        ) as exc:
            return _funding_error_response(exc)

        return Response(
            {
                'wallet': WalletSerializer(wallet).data,
                'transaction': WalletTransactionSerializer(txn).data,
            }
        )


class WalletWithdrawView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Submit wallet withdraw request (manual verification)',
        description=(
            'Creates a pending withdraw for an enabled payout method with account '
            'details, computes charge/net snapshot, and immediately reserves (debits) '
            'gross amount from recharge_balance only. Amount must not exceed '
            'subscription-aware maximum withdrawable. Admin Wallet custody is debited '
            'by net payout only on approve. Reject restores the gross reservation. '
            'Commission balance is never withdrawn. Amount-only payloads are rejected.'
        ),
        request=WithdrawRequestSerializer,
        parameters=[
            OpenApiParameter(
                name='Idempotency-Key',
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
            ),
        ],
        responses={
            200: FundingResponseSerializer,
            400: OpenApiResponse(
                description=(
                    'Invalid amount, exceeds meal-stop-aware maximum withdrawable, '
                    'or frozen wallet'
                )
            ),
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(
                description=(
                    'Manual funding disabled, or identity not verified '
                    '(phone/email/social required; email not mandatory for phone users)'
                )
            ),
            409: OpenApiResponse(description='Idempotency key conflict'),
            422: OpenApiResponse(
                description='Method/account/charge validation failed'
            ),
        },
        examples=[
            OpenApiExample(
                'Withdraw 500 via bKash',
                value={
                    'amount': '500.00',
                    'method': 'bkash',
                    'payout_account': {
                        'account_number': '01712345678',
                        'confirm_account_number': '01712345678',
                    },
                },
                request_only=True,
            ),
        ],
    )
    def post(self, request):
        profile = _customer_profile(request)
        if profile is None:
            return Response(
                {'detail': 'Customer profile is required.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = WithdrawRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = _resolve_idempotency_key(request, serializer.validated_data)
        try:
            wallet, txn, _created = request_withdraw(
                profile,
                serializer.validated_data['amount'],
                method=serializer.validated_data['method'],
                payout_account=serializer.validated_data['payout_account'],
                note=serializer.validated_data.get('note') or '',
                idempotency_key=idempotency_key,
            )
        except (
            IdempotencyConflictError,
            InvalidAmountError,
            InsufficientFundsError,
            WalletFrozenError,
            ManualFundingDisabledError,
            PlatformFloatError,
            WithdrawalAccountError,
            WithdrawalChargeError,
            WithdrawalSettingsError,
        ) as exc:
            return _funding_error_response(exc)

        return Response(
            {
                'wallet': WalletSerializer(wallet).data,
                'transaction': WalletTransactionSerializer(txn).data,
            }
        )
