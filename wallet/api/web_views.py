from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from user_management.api.permissions import IsVerifiedAdmin
from user_management.services.admin_people_search import build_customer_people_q
from wallet.api.serializers import (
    AdminFundingRequestSerializer,
    FundingRejectSerializer,
)
from wallet.api.views import _funding_error_response
from wallet.api.withdrawal_serializers import WithdrawApproveSerializer
from wallet.models import WalletTransaction
from wallet.services.funding import (
    FirstTimeFloorConflictError,
    FundingRequestConflictError,
    approve_recharge,
    approve_withdraw,
    reject_recharge,
    reject_withdraw,
)
from wallet.services.ledger import (
    PendingTransactionError,
    PlatformFloatError,
)


class AdminFundingPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class AdminFundingRequestViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    Verified-admin funding review queue.

    Not gated by WALLET_MANUAL_FUNDING_ENABLED so pending withdraws remain resolvable.
    """

    permission_classes = [IsVerifiedAdmin]
    serializer_class = AdminFundingRequestSerializer
    pagination_class = AdminFundingPagination
    lookup_field = 'public_id'
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = (
            WalletTransaction.objects.filter(
                type__in=[
                    WalletTransaction.Type.RECHARGE,
                    WalletTransaction.Type.WITHDRAW,
                ]
            )
            .select_related('wallet__customer__user', 'reviewed_by')
            .order_by('-created_at')
        )
        txn_type = self.request.query_params.get('type')
        if txn_type in {
            WalletTransaction.Type.RECHARGE,
            WalletTransaction.Type.WITHDRAW,
        }:
            qs = qs.filter(type=txn_type)
        status_filter = self.request.query_params.get('status')
        if status_filter in {
            WalletTransaction.Status.PENDING,
            WalletTransaction.Status.COMPLETED,
            WalletTransaction.Status.FAILED,
        }:
            qs = qs.filter(status=status_filter)
        q = (self.request.query_params.get('q') or '').strip()
        if q:
            qs = qs.filter(build_customer_people_q(q, customer_prefix='wallet__customer__'))
        return qs

    @extend_schema(
        tags=['Admin Wallet Funding Review'],
        summary='List customer funding requests',
        parameters=[
            OpenApiParameter(name='type', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='status', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='q',
                type=str,
                location=OpenApiParameter.QUERY,
                description=(
                    'Search customer name/email/username/phone (optional +880 prefix) '
                    'or exact customer public_id (UUID).'
                ),
            ),
            OpenApiParameter(name='page', type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='page_size', type=int, location=OpenApiParameter.QUERY),
        ],
        responses={
            200: AdminFundingRequestSerializer(many=True),
            401: OpenApiResponse(description='Unauthenticated'),
            403: OpenApiResponse(description='Not a verified admin'),
        },
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        tags=['Admin Wallet Funding Review'],
        summary='Get funding request detail',
        responses={
            200: AdminFundingRequestSerializer,
            404: OpenApiResponse(description='Not found'),
        },
    )
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)

    @extend_schema(
        tags=['Admin Wallet Funding Review'],
        summary='Approve pending funding request',
        description=(
            'On successful recharge approve, response includes meal_service_restored '
            '(true when this approve cleared low-balance meal-stop). '
            'For withdraw approve, optional external_ref and admin_note may be supplied; '
            'Admin Wallet custody is debited by net payout.'
        ),
        request=WithdrawApproveSerializer,
        responses={
            200: AdminFundingRequestSerializer,
            409: OpenApiResponse(
                description='Already processed, or Admin Wallet float insufficient for withdraw'
            ),
            404: OpenApiResponse(description='Not found'),
        },
    )
    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, public_id=None):
        txn = self.get_object()
        meal_service_restored = False
        approve_serializer = WithdrawApproveSerializer(data=request.data or {})
        approve_serializer.is_valid(raise_exception=True)
        try:
            if txn.type == WalletTransaction.Type.RECHARGE:
                txn = approve_recharge(txn, reviewed_by=request.user)
                meal_service_restored = bool(
                    getattr(txn, 'meal_service_restored', False)
                )
            elif txn.type == WalletTransaction.Type.WITHDRAW:
                txn = approve_withdraw(
                    txn,
                    reviewed_by=request.user,
                    external_ref=approve_serializer.validated_data.get('external_ref')
                    or '',
                    admin_note=approve_serializer.validated_data.get('admin_note') or '',
                )
            else:
                return Response(
                    {'detail': 'Unsupported funding type.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except (
            FundingRequestConflictError,
            FirstTimeFloorConflictError,
            PlatformFloatError,
            PendingTransactionError,
        ) as exc:
            return _funding_error_response(exc)
        txn = (
            WalletTransaction.objects.select_related(
                'wallet__customer__user',
                'reviewed_by',
            ).get(pk=txn.pk)
        )
        return Response(
            AdminFundingRequestSerializer(
                txn,
                context={
                    'request': request,
                    'meal_service_restored': meal_service_restored,
                },
            ).data
        )

    @extend_schema(
        tags=['Admin Wallet Funding Review'],
        summary='Reject pending funding request',
        description=(
            'On successful withdraw reject, response includes meal_service_restored '
            '(true when reservation release cleared low-balance meal-stop). '
            'Recharge reject always returns meal_service_restored=false.'
        ),
        request=FundingRejectSerializer,
        responses={
            200: AdminFundingRequestSerializer,
            409: OpenApiResponse(description='Already processed'),
            404: OpenApiResponse(description='Not found'),
        },
    )
    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, public_id=None):
        txn = self.get_object()
        serializer = FundingRejectSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get('reason') or ''
        meal_service_restored = False
        try:
            if txn.type == WalletTransaction.Type.RECHARGE:
                txn = reject_recharge(txn, reviewed_by=request.user, reason=reason)
            elif txn.type == WalletTransaction.Type.WITHDRAW:
                txn = reject_withdraw(txn, reviewed_by=request.user, reason=reason)
                meal_service_restored = bool(
                    getattr(txn, 'meal_service_restored', False)
                )
            else:
                return Response(
                    {'detail': 'Unsupported funding type.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except (FundingRequestConflictError, PendingTransactionError) as exc:
            return _funding_error_response(exc)
        txn = (
            WalletTransaction.objects.select_related(
                'wallet__customer__user',
                'reviewed_by',
            ).get(pk=txn.pk)
        )
        return Response(
            AdminFundingRequestSerializer(
                txn,
                context={
                    'request': request,
                    'meal_service_restored': meal_service_restored,
                },
            ).data
        )
