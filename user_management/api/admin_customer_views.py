from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from delivery_zones.api.serializers import CustomerDeliveryLocationAssignSerializer
from user_management.api.admin_customer_serializers import (
    AdminCancelSubscriptionRequestSerializer,
    AdminCancelSubscriptionResultSerializer,
    AdminCustomerActiveOrderSerializer,
    AdminCustomerActiveSubscriptionSerializer,
    AdminCustomerActivitySerializer,
    AdminCustomerAnalyticsSerializer,
    AdminCustomerDetailSerializer,
    AdminCustomerListSerializer,
    AdminCustomerMealHistorySerializer,
    AdminCustomerOrderHistorySerializer,
    AdminCustomerSubscriptionHistorySerializer,
    AdminCustomerWalletOverviewSerializer,
    AdminCustomerWalletTransactionSerializer,
    CustomerAdminNoteCreateSerializer,
    CustomerAdminNoteSerializer,
    CustomerAdminNoteUpdateSerializer,
)
from user_management.api.delivery_serializers import (
    CustomerDeliveryPlaceSerializer,
    CustomerDeliveryPlaceWriteSerializer,
    MealDeliveryPreferenceSerializer,
    MealDeliveryPreferenceWriteSerializer,
)
from user_management.api.delivery_views import _map_place_error, _map_pref_error
from user_management.api.permissions import IsVerifiedAdmin
from user_management.models import CustomerAdminNote, CustomerDeliveryPlace
from user_management.services.admin_customer import (
    MEAL_QUERY_ALLOWLIST,
    apply_customer_list_filters,
    build_active_order_payload,
    build_active_subscription_payload,
    build_activity_events,
    build_wallet_overview,
    customer_base_queryset,
    customer_deliveries_queryset,
    customer_orders_queryset,
    customer_subscriptions_queryset,
    customer_wallet_transactions_queryset,
)
from user_management.services.admin_customer_analytics import build_customer_analytics
from user_management.services.admin_customer_notes import update_customer_admin_note
from wallet.api.delivery_fee_serializers import (
    DeliveryFeeChargeSerializer,
    DeliveryFeeContextSerializer,
    DeliveryFeePaymentSerializer,
)
from wallet.services.delivery_fee import (
    DeliveryFeeAlreadyPaidError,
    DeliveryFeeError,
    DeliveryFeePeriodError,
    build_delivery_fee_context,
    charge_delivery_fee,
    list_customer_delivery_fee_payments,
    serialize_delivery_fee_payment,
)
from wallet.services.ledger import (
    IdempotencyConflictError,
    InsufficientFundsError,
    InvalidAmountError,
    WalletFrozenError,
)
from user_management.services.delivery_place import (
    DeliveryPlaceError,
    create_delivery_place,
    delete_delivery_place,
    get_place_or_error,
    update_delivery_place,
)
from user_management.services.delivery_preference import (
    get_or_create_preference,
    set_meal_delivery_preferences,
)


class AdminCustomerPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


def _with_deprecation(response, successor_path: str):
    response['Deprecation'] = 'true'
    response['Link'] = f'<{successor_path}>; rel="successor-version"'
    return response


def _actor_admin(request):
    return getattr(request.user, 'admin_profile', None)


def _idempotency_key(request, validated_data=None) -> str | None:
    header_key = request.headers.get('Idempotency-Key') or request.headers.get(
        'idempotency-key'
    )
    body_key = (validated_data or {}).get('idempotency_key')
    key = header_key or body_key
    if key is None:
        return None
    key = str(key).strip()
    return key or None


def _delivery_fee_error_response(exc):
    if isinstance(exc, (DeliveryFeeAlreadyPaidError, IdempotencyConflictError)):
        return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, InsufficientFundsError):
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(
        exc,
        (
            InvalidAmountError,
            WalletFrozenError,
            DeliveryFeePeriodError,
            DeliveryFeeError,
        ),
    ):
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


@extend_schema_view(
    list=extend_schema(
        tags=['Admin Customers'],
        summary='List customers',
        description=(
            'Verified admin only. Paginated customer directory with search and filters. '
            'Verification status maps to email verification (`is_email_verified`), not admin is_verified.'
        ),
        parameters=[
            OpenApiParameter(name='q', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='is_active', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='is_email_verified', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='has_active_subscription', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='has_active_order',
                type=bool,
                location=OpenApiParameter.QUERY,
                description='Deprecated. Prefer has_active_subscription.',
            ),
            OpenApiParameter(name='has_wallet', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='has_pending_recharge', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='subscription_expiring_soon',
                type=bool,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(name='inactive_subscription', type=bool, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='meal_public_id',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Filter customers whose active subscription or legacy order uses this package UUID.',
            ),
            OpenApiParameter(name='registered_from', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='registered_to', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='sort',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Allowlisted sort, default -date_joined.',
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=['Admin Customers'],
        summary='Customer detail / overview',
        description=(
            'Lean overview: profile, summary metrics, active subscription summary, and wallet summary. '
            'History arrays are not embedded; use paginated sub-resources.'
        ),
        responses={200: AdminCustomerDetailSerializer},
    ),
)
class AdminCustomerViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Admin SPA customer management (read + nested delivery-place writes)."""

    permission_classes = [IsVerifiedAdmin]
    pagination_class = AdminCustomerPagination
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        return customer_base_queryset()

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return AdminCustomerDetailSerializer
        return AdminCustomerListSerializer

    def list(self, request, *args, **kwargs):
        queryset = apply_customer_list_filters(self.get_queryset(), request.query_params)
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerListSerializer(page, many=True, context={'request': request})
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Active subscription for customer',
        responses={200: AdminCustomerActiveSubscriptionSerializer},
    )
    @action(detail=True, methods=['get'], url_path='active-subscription')
    def active_subscription(self, request, public_id=None):
        customer = self.get_object()
        payload = {'active_subscription': build_active_subscription_payload(customer)}
        return Response(payload)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Customer subscription history',
        responses={200: AdminCustomerSubscriptionHistorySerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='subscriptions')
    def subscriptions(self, request, public_id=None):
        customer = self.get_object()
        queryset = customer_subscriptions_queryset(customer)
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerSubscriptionHistorySerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Wallet overview for customer',
        responses={200: AdminCustomerWalletOverviewSerializer},
    )
    @action(detail=True, methods=['get'], url_path='wallet-overview')
    def wallet_overview(self, request, public_id=None):
        customer = self.get_object()
        return Response({'wallet_overview': build_wallet_overview(customer)})

    @extend_schema(
        tags=['Admin Customers'],
        operation_id='adminCustomerAnalytics',
        summary='Customer 360 analytics',
        description=(
            'Verified admin only. Lifetime + window consumption, preference meal-offs, '
            'low-balance block estimates, wallet recharge behavior, and compact matrix. '
            'Allowlisted query params: from, to (YYYY-MM-DD). Defaults to current '
            'Asia/Dhaka calendar month.'
        ),
        parameters=[
            OpenApiParameter(
                name='from',
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Inclusive window start (YYYY-MM-DD, Asia/Dhaka).',
            ),
            OpenApiParameter(
                name='to',
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Inclusive window end (YYYY-MM-DD, Asia/Dhaka).',
            ),
        ],
        responses={200: AdminCustomerAnalyticsSerializer},
    )
    @action(detail=True, methods=['get'], url_path='analytics')
    def analytics(self, request, public_id=None):
        customer = self.get_object()
        payload = build_customer_analytics(customer, request.query_params)
        return Response(AdminCustomerAnalyticsSerializer(payload).data)

    @extend_schema(
        tags=['Admin Customers'],
        operation_id='adminCustomerCancelSubscriptionPreview',
        summary='Preview subscription cancel impact',
        description=(
            'Verified admin only. Read-only classification of meals that would be '
            'cancelled vs preserved (past meal-off cutoff) and post-cancel wallet '
            'figures. Does not mutate subscription, deliveries, or wallet.'
        ),
        responses={
            200: AdminCancelSubscriptionResultSerializer,
            404: OpenApiResponse(description='No active subscription'),
        },
    )
    @action(detail=True, methods=['get'], url_path='cancel-subscription-preview')
    def cancel_subscription_preview(self, request, public_id=None):
        from orders.services.subscription_service import (
            build_subscription_cancel_response,
            get_active_subscription,
        )

        customer = self.get_object()
        subscription = get_active_subscription(customer)
        if subscription is None:
            return Response(
                {'detail': 'No active meal subscription.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        payload = build_subscription_cancel_response(
            subscription,
            assume_cancelled=True,
        )
        # Preview must not imply the subscription is already cancelled.
        payload['subscription'] = {
            **payload['subscription'],
            'status': subscription.status,
            'cancelled_at': None,
            'cancel_effective_on': None,
            'cancel_source': None,
            'cancelled_by': None,
        }
        return Response(payload)

    @extend_schema(
        tags=['Admin Customers'],
        operation_id='adminCustomerCancelSubscription',
        summary='Cancel customer active subscription',
        description=(
            'Verified admin only. Invokes the canonical cancel domain service '
            '(same meal-off cutoff rules as customer self-cancel) with '
            'cancel_source=admin. Soft-skips cancellable SCHEDULED slots; '
            'preserves past-cutoff finalized meals.'
        ),
        request=AdminCancelSubscriptionRequestSerializer,
        responses={
            200: AdminCancelSubscriptionResultSerializer,
            404: OpenApiResponse(description='No active subscription'),
        },
    )
    @action(detail=True, methods=['post'], url_path='cancel-subscription')
    def cancel_subscription(self, request, public_id=None):
        from orders.models import CustomerSubscription
        from orders.services.subscription_service import (
            build_cancel_classification_payload,
            build_subscription_cancel_response,
            cancel_subscription,
            get_active_subscription,
        )

        customer = self.get_object()
        subscription = get_active_subscription(customer)
        if subscription is None:
            return Response(
                {'detail': 'No active meal subscription.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = AdminCancelSubscriptionRequestSerializer(data=request.data or {})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        # Classify before cancel so response meal lists match preview semantics.
        classification = build_cancel_classification_payload(subscription)
        updated = cancel_subscription(
            subscription,
            cancelled_by=request.user,
            cancel_source=CustomerSubscription.CancelSource.ADMIN,
            reason_code=serializer.validated_data['reason_code'],
            reason_text=serializer.validated_data.get('reason_text') or '',
        )
        payload = build_subscription_cancel_response(
            updated,
            cancelled_meals=classification['cancelled_meals'],
            preserved_finalized_meals=classification['preserved_finalized_meals'],
        )
        return Response(payload)

    @extend_schema(
        tags=['Admin Delivery Fees'],
        operation_id='adminCustomerDeliveryFeeContext',
        summary='Delivery-fee deduct context for customer',
        description=(
            'Verified admin only. Returns name, phone, wallet balances, active '
            'subscription, current-month paid amount, and prior delivery-fee history.'
        ),
        responses={200: DeliveryFeeContextSerializer},
    )
    @action(detail=True, methods=['get'], url_path='delivery-fee-context')
    def delivery_fee_context(self, request, public_id=None):
        customer = self.get_object()
        return Response(build_delivery_fee_context(customer))

    @extend_schema(
        tags=['Admin Customers'],
        operation_id='adminCustomerDeliveryLocationAssign',
        summary='Assign or clear customer operational delivery sub-location',
        request=CustomerDeliveryLocationAssignSerializer,
        responses={
            200: OpenApiResponse(
                description='Updated sub-location and derived location/zone'
            )
        },
    )
    @action(detail=True, methods=['patch'], url_path='delivery-location')
    def delivery_location(self, request, public_id=None):
        from delivery_zones.services.assignment import (
            assign_customer_location,
            assign_customer_sub_location,
            customer_delivery_hierarchy,
        )
        from delivery_zones.services.errors import DeliveryZoneError

        customer = self.get_object()
        serializer = CustomerDeliveryLocationAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            if 'delivery_sub_location_public_id' in data:
                customer = assign_customer_sub_location(
                    customer,
                    sub_location_public_id=data.get('delivery_sub_location_public_id'),
                )
            else:
                customer = assign_customer_location(
                    customer,
                    location_public_id=data.get('delivery_location_public_id'),
                )
            customer = type(customer).objects.select_related(
                'delivery_location',
                'delivery_location__zone',
                'delivery_sub_location',
                'delivery_sub_location__location',
                'delivery_sub_location__location__zone',
            ).get(pk=customer.pk)
        except DeliveryZoneError as exc:
            http_status = status.HTTP_422_UNPROCESSABLE_ENTITY
            code = getattr(exc, 'code', 'DELIVERY_ZONE_ERROR')
            if code in {'LOCATION_NOT_FOUND', 'SUB_LOCATION_NOT_FOUND'}:
                http_status = status.HTTP_404_NOT_FOUND
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': {},
                    'error_code': code,
                },
                status=http_status,
            )
        return Response(customer_delivery_hierarchy(customer))

    @extend_schema(
        tags=['Admin Delivery Fees'],
        operation_id='adminCustomerDeliveryFeePayments',
        summary='List or create customer delivery-fee payments',
        description=(
            'GET: paginated delivery-fee payment history. '
            'POST: manually deduct delivery fee from customer wallet. '
            'Send Idempotency-Key header (or body idempotency_key) to safely retry.'
        ),
        request=DeliveryFeeChargeSerializer,
        responses={
            200: DeliveryFeePaymentSerializer(many=True),
            201: DeliveryFeePaymentSerializer,
        },
    )
    @action(detail=True, methods=['get', 'post'], url_path='delivery-fee-payments')
    def delivery_fee_payments(self, request, public_id=None):
        customer = self.get_object()
        if request.method.lower() == 'get':
            queryset = list_customer_delivery_fee_payments(customer)
            page = self.paginate_queryset(queryset)
            payload = [serialize_delivery_fee_payment(p) for p in page]
            return self.get_paginated_response(payload)

        serializer = DeliveryFeeChargeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        actor = _actor_admin(request)
        if actor is None:
            return Response(
                {'detail': 'Verified admin profile required.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            payment, created = charge_delivery_fee(
                customer,
                data['amount'],
                payment_month=data['payment_month'],
                payment_year=data['payment_year'],
                reason=data['reason'],
                actor_admin=actor,
                idempotency_key=_idempotency_key(request, data),
            )
        except Exception as exc:
            if isinstance(
                exc,
                (
                    DeliveryFeeAlreadyPaidError,
                    IdempotencyConflictError,
                    InsufficientFundsError,
                    InvalidAmountError,
                    WalletFrozenError,
                    DeliveryFeePeriodError,
                    DeliveryFeeError,
                ),
            ):
                return _delivery_fee_error_response(exc)
            raise

        payload = serialize_delivery_fee_payment(payment)
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @extend_schema(
        tags=['Admin Customers'],
        summary='Active order for customer (deprecated)',
        deprecated=True,
        responses={200: AdminCustomerActiveOrderSerializer},
    )
    @action(detail=True, methods=['get'], url_path='active-order')
    def active_order(self, request, public_id=None):
        customer = self.get_object()
        payload = {'active_order': build_active_order_payload(customer)}
        successor = request.build_absolute_uri(
            f'/api/v1/web/customers/{customer.public_id}/active-subscription/'
        )
        return _with_deprecation(Response(payload), successor)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Customer order history (deprecated legacy)',
        deprecated=True,
        responses={200: AdminCustomerOrderHistorySerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='orders')
    def orders(self, request, public_id=None):
        customer = self.get_object()
        queryset = customer_orders_queryset(customer)
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerOrderHistorySerializer(page, many=True)
        successor = request.build_absolute_uri(
            f'/api/v1/web/customers/{customer.public_id}/subscriptions/'
        )
        return _with_deprecation(self.get_paginated_response(serializer.data), successor)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Customer meal / delivery history',
        parameters=[
            OpenApiParameter(name='status', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='meal_period', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='service_date_from', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='service_date_to', type=str, location=OpenApiParameter.QUERY),
        ],
        responses={200: AdminCustomerMealHistorySerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='meals')
    def meals(self, request, public_id=None):
        customer = self.get_object()
        queryset = customer_deliveries_queryset(customer, request.query_params)
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerMealHistorySerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Customer meal-off history',
        parameters=[
            OpenApiParameter(name='meal_period', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='service_date_from', type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='service_date_to', type=str, location=OpenApiParameter.QUERY),
        ],
        responses={200: AdminCustomerMealHistorySerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='meal-offs')
    def meal_offs(self, request, public_id=None):
        customer = self.get_object()
        meal_off_allowlist = (MEAL_QUERY_ALLOWLIST - {'status'}) | frozenset(
            {'page', 'page_size'}
        )
        queryset = customer_deliveries_queryset(
            customer,
            request.query_params,
            meal_offs_only=True,
            param_allowlist=meal_off_allowlist,
        )
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerMealHistorySerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Customer wallet transaction history',
        responses={200: AdminCustomerWalletTransactionSerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='wallet-transactions')
    def wallet_transactions(self, request, public_id=None):
        customer = self.get_object()
        queryset = customer_wallet_transactions_queryset(customer)
        page = self.paginate_queryset(queryset)
        serializer = AdminCustomerWalletTransactionSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Composed customer activity feed',
        responses={200: AdminCustomerActivitySerializer(many=True)},
    )
    @action(detail=True, methods=['get'], url_path='activity')
    def activity(self, request, public_id=None):
        customer = self.get_object()
        events = build_activity_events(customer)
        page = self.paginate_queryset(events)
        serializer = AdminCustomerActivitySerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='List or create meal delivery places for a customer',
    )
    @action(detail=True, methods=['get', 'post'], url_path='delivery-places')
    def delivery_places(self, request, public_id=None):
        customer = self.get_object()
        if request.method == 'GET':
            places = CustomerDeliveryPlace.objects.filter(
                customer_profile=customer,
            ).order_by('-created_at')
            return Response(CustomerDeliveryPlaceSerializer(places, many=True).data)

        serializer = CustomerDeliveryPlaceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            place = create_delivery_place(customer, **serializer.validated_data)
        except DeliveryPlaceError as exc:
            mapped = _map_place_error(exc)
            if isinstance(mapped, Response):
                return mapped
            raise
        return Response(
            CustomerDeliveryPlaceSerializer(place).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=['Admin Customers'],
        summary='List or append admin CRM notes for a customer',
        responses={
            200: CustomerAdminNoteSerializer(many=True),
            201: CustomerAdminNoteSerializer,
        },
    )
    @action(detail=True, methods=['get', 'post'], url_path='notes')
    def notes(self, request, public_id=None):
        customer = self.get_object()
        if request.method.lower() == 'get':
            queryset = CustomerAdminNote.objects.filter(
                customer=customer,
            ).select_related('created_by', 'updated_by')
            page = self.paginate_queryset(queryset)
            serializer = CustomerAdminNoteSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = CustomerAdminNoteCreateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        note = CustomerAdminNote.objects.create(
            customer=customer,
            body=serializer.validated_data['body'],
            created_by=request.user,
        )
        return Response(
            CustomerAdminNoteSerializer(note).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=['Admin Customers'],
        summary='Update one admin CRM note in place',
        request=CustomerAdminNoteUpdateSerializer,
        responses={
            200: CustomerAdminNoteSerializer,
            400: OpenApiResponse(description='Validation error'),
            404: OpenApiResponse(
                description=(
                    'Customer not found (ViewSet object 404) or note not found '
                    '(`detail`: "Note not found.")'
                )
            ),
        },
    )
    @action(
        detail=True,
        methods=['patch'],
        url_path=r'notes/(?P<note_public_id>[^/.]+)',
    )
    def note_detail(self, request, public_id=None, note_public_id=None):
        customer = self.get_object()
        try:
            note = CustomerAdminNote.objects.select_related(
                'created_by',
                'updated_by',
            ).get(customer=customer, public_id=note_public_id)
        except CustomerAdminNote.DoesNotExist:
            return Response(
                {'detail': 'Note not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = CustomerAdminNoteUpdateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        note = update_customer_admin_note(
            note,
            body=serializer.validated_data['body'],
            actor=request.user,
        )
        note = CustomerAdminNote.objects.select_related(
            'created_by',
            'updated_by',
        ).get(pk=note.pk)
        return Response(CustomerAdminNoteSerializer(note).data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Retrieve, update, or delete one meal delivery place',
    )
    @action(
        detail=True,
        methods=['get', 'patch', 'delete'],
        url_path=r'delivery-places/(?P<place_public_id>[^/.]+)',
    )
    def delivery_place_detail(self, request, public_id=None, place_public_id=None):
        customer = self.get_object()
        try:
            place = get_place_or_error(customer, place_public_id)
        except DeliveryPlaceError as exc:
            mapped = _map_place_error(exc)
            if isinstance(mapped, Response):
                return mapped
            raise

        if request.method == 'GET':
            return Response(CustomerDeliveryPlaceSerializer(place).data)

        if request.method == 'DELETE':
            try:
                delete_delivery_place(place)
            except DeliveryPlaceError as exc:
                mapped = _map_place_error(exc)
                if isinstance(mapped, Response):
                    return mapped
                raise
            return Response(status=status.HTTP_204_NO_CONTENT)

        serializer = CustomerDeliveryPlaceWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            place = update_delivery_place(place, **serializer.validated_data)
        except DeliveryPlaceError as exc:
            mapped = _map_place_error(exc)
            if isinstance(mapped, Response):
                return mapped
            raise
        return Response(CustomerDeliveryPlaceSerializer(place).data)

    @extend_schema(
        tags=['Admin Customers'],
        summary='Get or update usual lunch/dinner delivery preferences',
    )
    @action(detail=True, methods=['get', 'put'], url_path='delivery-preferences')
    def delivery_preferences(self, request, public_id=None):
        customer = self.get_object()
        if request.method == 'GET':
            pref = get_or_create_preference(customer)
            return Response(MealDeliveryPreferenceSerializer(pref).data)

        serializer = MealDeliveryPreferenceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        lunch = None
        dinner = None
        clear_lunch = False
        clear_dinner = False

        if 'lunch_place_id' in data:
            if data['lunch_place_id'] is None:
                clear_lunch = True
            else:
                try:
                    lunch = get_place_or_error(customer, data['lunch_place_id'])
                except DeliveryPlaceError as exc:
                    mapped = _map_place_error(exc)
                    if isinstance(mapped, Response):
                        return mapped
                    raise

        if 'dinner_place_id' in data:
            if data['dinner_place_id'] is None:
                clear_dinner = True
            else:
                try:
                    dinner = get_place_or_error(customer, data['dinner_place_id'])
                except DeliveryPlaceError as exc:
                    mapped = _map_place_error(exc)
                    if isinstance(mapped, Response):
                        return mapped
                    raise

        try:
            pref = set_meal_delivery_preferences(
                customer,
                lunch_place=lunch,
                dinner_place=dinner,
                clear_lunch=clear_lunch,
                clear_dinner=clear_dinner,
            )
        except DeliveryPlaceError as exc:
            mapped = _map_pref_error(exc)
            if isinstance(mapped, Response):
                return mapped
            raise
        return Response(MealDeliveryPreferenceSerializer(pref).data)
