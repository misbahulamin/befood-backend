from datetime import date

from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.api.guest_meal_serializers import (
    GuestMealCancelRequestSerializer,
    GuestMealOrderSerializer,
    GuestMealPreviewResponseSerializer,
    GuestMealRequestSerializer,
    GuestMealUsageSerializer,
)
from orders.api.permissions import IsVerifiedCustomer
from orders.models import GuestMealOrder
from orders.services.guest_meal import (
    GuestMealError,
    GuestMealNotEligibleError,
    GuestMealQuotaError,
    GuestMealValidationError,
    GuestMealWalletError,
    cancel_customer_guest_meal_order,
    create_guest_meal_order,
    guest_usage_summary,
    preview_guest_meal,
    serialize_guest_meal_order,
)

GUEST_MEAL_TAG = 'Guest Meals'


class GuestMealPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


def _guest_meal_error_response(exc: GuestMealError) -> Response:
    payload = {'detail': str(exc), 'error_code': getattr(exc, 'code', 'GUEST_MEAL_ERROR')}
    if getattr(exc, 'code', None) == 'ORDER_NOT_FOUND':
        return Response(payload, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, GuestMealValidationError) and exc.code == 'IDEMPOTENCY_CONFLICT':
        return Response(payload, status=status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            GuestMealNotEligibleError,
            GuestMealQuotaError,
            GuestMealWalletError,
            GuestMealValidationError,
        ),
    ):
        return Response(payload, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return Response(payload, status=status.HTTP_400_BAD_REQUEST)


class GuestMealUsageView(APIView):
    permission_classes = [IsVerifiedCustomer]

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='Guest meal monthly usage',
        description=(
            'Returns the authenticated customer\'s countable guest meal quantity for the '
            'current Asia/Dhaka calendar month, plus configured monthly_limit and remaining. '
            'order_window.periods describe service_date, or the default date when omitted.'
        ),
        parameters=[
            OpenApiParameter(
                name='service_date',
                type=date,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Date to describe in order_window.periods (YYYY-MM-DD).',
            ),
        ],
        responses={
            200: GuestMealUsageSerializer,
            400: OpenApiResponse(description='Invalid service_date'),
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
        },
        examples=[
            OpenApiExample(
                'Usage',
                value={
                    'calendar_month': '2026-09',
                    'monthly_limit': 10,
                    'used_quantity': 6,
                    'remaining_quantity': 4,
                },
                response_only=True,
            ),
        ],
    )
    def get(self, request):
        service_date = None
        service_date_raw = request.query_params.get('service_date')
        if service_date_raw:
            try:
                service_date = date.fromisoformat(service_date_raw)
            except ValueError:
                return Response(
                    {
                        'detail': 'service_date must be YYYY-MM-DD.',
                        'error_code': 'INVALID_DATE',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response(
            guest_usage_summary(
                request.user.customer_profile,
                service_date=service_date,
            )
        )


class GuestMealPreviewView(APIView):
    permission_classes = [IsVerifiedCustomer]

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='Preview guest meal pricing and eligibility',
        description=(
            'Read-only quote for a guest meal. Does not debit the wallet or create a record. '
            'Create always revalidates; never treat preview as authorization. '
            'Rejected with PERSONAL_MEAL_OFF (422) when the regular meal for that date/period '
            'is customer Meal-OFF.'
        ),
        request=GuestMealRequestSerializer,
        responses={
            200: GuestMealPreviewResponseSerializer,
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
            422: OpenApiResponse(
                description=(
                    'Not eligible / validation / quota / wallet floor / PERSONAL_MEAL_OFF'
                )
            ),
        },
        examples=[
            OpenApiExample(
                'Preview request',
                value={'date': '2026-09-30', 'meal_period': 'lunch', 'quantity': 2},
                request_only=True,
            ),
            OpenApiExample(
                'Personal meal off',
                value={
                    'detail': (
                        'Guest Meal cannot be ordered because your regular meal '
                        'is OFF for this date.'
                    ),
                    'error_code': 'PERSONAL_MEAL_OFF',
                },
                response_only=True,
                status_codes=['422'],
            ),
        ],
    )
    def post(self, request):
        serializer = GuestMealRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = preview_guest_meal(
                request.user.customer_profile,
                service_date=serializer.validated_data['date'],
                meal_period=serializer.validated_data['meal_period'],
                quantity=serializer.validated_data['quantity'],
            )
        except GuestMealError as exc:
            return _guest_meal_error_response(exc)
        return Response(payload)


class GuestMealListCreateView(APIView):
    permission_classes = [IsVerifiedCustomer]
    pagination_class = GuestMealPagination

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='List own guest meal orders',
        responses={
            200: GuestMealOrderSerializer(many=True),
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
        },
    )
    def get(self, request):
        qs = (
            GuestMealOrder.objects.filter(customer=request.user.customer_profile)
            .select_related(
                'subscription',
                'delivery',
                'wallet_transaction',
                'refund_wallet_transaction',
            )
            .order_by('-created_at', '-id')
        )
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        data = [serialize_guest_meal_order(order) for order in page]
        return paginator.get_paginated_response(data)

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='Create a prepaid guest meal order',
        description=(
            'Validates eligibility (including personal Meal-OFF), enforces monthly quota '
            'and meal-stop recharge floor, requires a resolvable subscription delivery stop, '
            'debits the wallet (PAYMENT / commission_first), and creates a GuestMealOrder. '
            'Optional Idempotency-Key header replays the original result for the same payload. '
            'Create revalidates Meal-OFF under row locks; do not trust a prior preview.'
        ),
        request=GuestMealRequestSerializer,
        parameters=[
            OpenApiParameter(
                name='Idempotency-Key',
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description='Optional client retry key (scoped per customer).',
            ),
        ],
        responses={
            201: GuestMealOrderSerializer,
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
            409: OpenApiResponse(description='Idempotency key conflict'),
            422: OpenApiResponse(
                description=(
                    'Not eligible / validation / quota / wallet / PERSONAL_MEAL_OFF / '
                    'DELIVERY_UNAVAILABLE'
                )
            ),
        },
        examples=[
            OpenApiExample(
                'Create request',
                value={'date': '2026-09-30', 'meal_period': 'lunch', 'quantity': 1},
                request_only=True,
            ),
            OpenApiExample(
                'Personal meal off',
                value={
                    'detail': (
                        'Guest Meal cannot be ordered because your regular meal '
                        'is OFF for this date.'
                    ),
                    'error_code': 'PERSONAL_MEAL_OFF',
                },
                response_only=True,
                status_codes=['422'],
            ),
        ],
    )
    def post(self, request):
        serializer = GuestMealRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        idempotency_key = request.headers.get('Idempotency-Key') or request.META.get(
            'HTTP_IDEMPOTENCY_KEY'
        )
        try:
            _order, payload = create_guest_meal_order(
                request.user.customer_profile,
                service_date=serializer.validated_data['date'],
                meal_period=serializer.validated_data['meal_period'],
                quantity=serializer.validated_data['quantity'],
                idempotency_key=idempotency_key,
            )
        except GuestMealError as exc:
            return _guest_meal_error_response(exc)
        http_status = status.HTTP_200_OK if payload.get('idempotent_replay') else status.HTTP_201_CREATED
        return Response(payload, status=http_status)


class GuestMealDetailView(APIView):
    permission_classes = [IsVerifiedCustomer]

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='Get own guest meal order detail',
        responses={
            200: GuestMealOrderSerializer,
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
            404: OpenApiResponse(description='Not found'),
        },
    )
    def get(self, request, public_id):
        order = (
            GuestMealOrder.objects.filter(
                customer=request.user.customer_profile,
                public_id=public_id,
            )
            .select_related(
                'subscription',
                'delivery',
                'wallet_transaction',
                'refund_wallet_transaction',
            )
            .first()
        )
        if order is None:
            return Response({'detail': 'Guest meal not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(serialize_guest_meal_order(order))


class GuestMealCancelView(APIView):
    permission_classes = [IsVerifiedCustomer]

    @extend_schema(
        tags=[GUEST_MEAL_TAG],
        summary='Cancel own guest meal order before the meal-off deadline',
        description=(
            'Cancels a SCHEDULED guest meal before the meal-period Meal OFF deadline. '
            'Atomically marks the order cancelled and refunds total_amount into the '
            'recharge bucket. Repeating the cancel returns success without a second refund.'
        ),
        request=GuestMealCancelRequestSerializer,
        responses={
            200: GuestMealOrderSerializer,
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified customer required'),
            404: OpenApiResponse(description='Not found'),
            422: OpenApiResponse(description='Non-cancellable status or deadline passed'),
        },
    )
    def post(self, request, public_id):
        serializer = GuestMealCancelRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            _order, payload = cancel_customer_guest_meal_order(
                request.user.customer_profile,
                public_id,
                reason=serializer.validated_data.get('reason', ''),
            )
        except GuestMealError as exc:
            return _guest_meal_error_response(exc)
        return Response(payload)
