from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from user_management.api.permissions import IsVerifiedAdmin

from ..filters import (
    IngredientFilter,
    MealCycleFilter,
    MealCyclePlanFilter,
    MealCyclePlanLineFilter,
)
from ..models import Ingredient, MealCycle, MealCyclePlan, MealCyclePlanLine
from ..services.cycle_calculations import (
    build_plan_cost_preview,
    build_plan_summary,
    finalize_plan,
    reopen_plan,
    replace_plan_lines,
)
from .cycle_serializers import (
    IngredientSerializer,
    MealCyclePlanCostPreviewSerializer,
    MealCyclePlanLineBulkSerializer,
    MealCyclePlanLineSerializer,
    MealCyclePlanSerializer,
    MealCyclePlanSummarySerializer,
    MealCycleSerializer,
)


def _django_validation_to_response(exc: DjangoValidationError):
    if hasattr(exc, 'message_dict'):
        return Response(exc.message_dict, status=status.HTTP_400_BAD_REQUEST)
    if hasattr(exc, 'messages'):
        return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


@extend_schema_view(
    list=extend_schema(tags=['Admin Meal Cycle'], summary='List ingredients'),
    retrieve=extend_schema(tags=['Admin Meal Cycle'], summary='Retrieve ingredient detail'),
    create=extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Create ingredient',
        description=(
            'Catalog pricing is optional: provide both price_per_kg and customers_per_kg, '
            'optional flat cost_per_customer (per customer/piece cooking cost), both together, '
            'or neither. resolved_cost_per_customer is kg-only (null without a kg pair). '
            'Plan line costing uses (resolved_cost_per_customer + cost_per_customer) × servings_count. '
            'Plan lines require at least one pricing source before attach.'
        ),
    ),
    partial_update=extend_schema(tags=['Admin Meal Cycle'], summary='Update ingredient'),
    destroy=extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Delete ingredient',
        responses={204: OpenApiResponse(description='Ingredient deleted')},
    ),
)
class IngredientViewSet(viewsets.ModelViewSet):
    queryset = Ingredient.objects.all()
    serializer_class = IngredientSerializer
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    permission_classes = [IsVerifiedAdmin]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = IngredientFilter
    ordering_fields = ['name', 'price_per_kg', 'created_at', 'is_customer_visible']
    ordering = ['name']
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']


@extend_schema_view(
    list=extend_schema(tags=['Admin Meal Cycle'], summary='List meal cycles'),
    retrieve=extend_schema(tags=['Admin Meal Cycle'], summary='Retrieve meal cycle'),
    create=extend_schema(tags=['Admin Meal Cycle'], summary='Create meal cycle'),
    partial_update=extend_schema(tags=['Admin Meal Cycle'], summary='Update meal cycle notes'),
    destroy=extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Delete meal cycle',
        responses={204: OpenApiResponse(description='Meal cycle deleted')},
    ),
)
class MealCycleViewSet(viewsets.ModelViewSet):
    queryset = MealCycle.objects.all()
    serializer_class = MealCycleSerializer
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    permission_classes = [IsVerifiedAdmin]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = MealCycleFilter
    ordering_fields = ['year', 'month', 'created_at']
    ordering = ['-year', '-month']
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']


@extend_schema_view(
    list=extend_schema(tags=['Admin Meal Cycle'], summary='List meal cycle plans'),
    retrieve=extend_schema(tags=['Admin Meal Cycle'], summary='Retrieve meal cycle plan'),
    create=extend_schema(tags=['Admin Meal Cycle'], summary='Create meal cycle plan'),
    partial_update=extend_schema(tags=['Admin Meal Cycle'], summary='Update meal cycle plan'),
    destroy=extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Delete meal cycle plan',
        responses={204: OpenApiResponse(description='Meal cycle plan deleted')},
    ),
)
class MealCyclePlanViewSet(viewsets.ModelViewSet):
    queryset = MealCyclePlan.objects.select_related('cycle', 'meal_category').prefetch_related(
        'lines__ingredient'
    )
    serializer_class = MealCyclePlanSerializer
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    permission_classes = [IsVerifiedAdmin]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = MealCyclePlanFilter
    ordering_fields = ['created_at', 'status']
    ordering = ['-created_at']
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        plan = self.get_object()
        if plan.is_finalized:
            return Response(
                {'status': ['Finalized plans cannot be deleted. Reopen first.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Get cycle plan cost summary',
        description=(
            'Returns package costing totals. Draft plans use live ingredient and '
            'operational costs; finalized plans use snapshots. Includes '
            '`service_days` (package duration basis for `expected_servings`, distinct from '
            '`cycle.cycle_days`), `published_meal_total_price` (last published '
            '`MealCategory.total_price`), `published_price_status` (`in_sync` | `stale`), '
            '`published_price_delta` when stale, `realized_profit_margin_percent` when stale, '
            'and `suggested_package_price` equal to `total_cost`.'
        ),
        responses={200: MealCyclePlanSummarySerializer},
    )
    @action(detail=True, methods=['get'], url_path='summary')
    def summary(self, request, public_id=None):
        plan = self.get_object()
        try:
            return Response(build_plan_summary(plan))
        except DjangoValidationError as exc:
            return _django_validation_to_response(exc)

    @extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Finalize cycle plan',
        description=(
            'Locks the plan, persists cost snapshots, publishes `snapshot_total_cost` to '
            'the linked meal `total_price`, and returns the summary with '
            '`published_price_status` `in_sync`.'
        ),
        request=None,
        responses={200: MealCyclePlanSummarySerializer},
    )
    @action(detail=True, methods=['post'], url_path='finalize')
    def finalize(self, request, public_id=None):
        plan = self.get_object()
        try:
            plan = finalize_plan(plan)
        except DjangoValidationError as exc:
            return _django_validation_to_response(exc)
        return Response(build_plan_summary(plan))

    @extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Reopen finalized cycle plan',
        request=None,
        responses={200: MealCyclePlanSerializer},
    )
    @action(detail=True, methods=['post'], url_path='reopen')
    def reopen(self, request, public_id=None):
        plan = self.get_object()
        try:
            plan = reopen_plan(plan)
        except DjangoValidationError as exc:
            return _django_validation_to_response(exc)
        serializer = self.get_serializer(plan)
        return Response(serializer.data)

    @extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Replace all servings lines for a plan',
        request=MealCyclePlanLineBulkSerializer,
        responses={200: MealCyclePlanLineSerializer(many=True)},
    )
    @action(detail=True, methods=['put'], url_path='lines')
    def replace_lines(self, request, public_id=None):
        plan = self.get_object()
        serializer = MealCyclePlanLineBulkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            lines, reconciliation = replace_plan_lines(plan, serializer.validated_data['lines'])
        except DjangoValidationError as exc:
            return _django_validation_to_response(exc)
        return Response(
            {
                'lines': MealCyclePlanLineSerializer(lines, many=True).data,
                'schedule_reconciliation': reconciliation,
            }
        )

    @extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Preview one-meal cost for selected ingredients',
        description=(
            'Verified-admin only. Returns selected ingredients cost, '
            'per_meal_operational_cost for the plan cycle month, profit_percent, '
            'and final_meal_price for one serving.'
        ),
        request=MealCyclePlanCostPreviewSerializer,
        responses={200: OpenApiResponse(description='One-meal cost preview')},
    )
    @action(detail=True, methods=['post'], url_path='cost-preview')
    def cost_preview(self, request, public_id=None):
        plan = self.get_object()
        serializer = MealCyclePlanCostPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ingredients = serializer.context['resolved_ingredients']
        try:
            return Response(build_plan_cost_preview(plan, ingredients))
        except DjangoValidationError as exc:
            return _django_validation_to_response(exc)


@extend_schema_view(
    list=extend_schema(tags=['Admin Meal Cycle'], summary='List cycle plan lines'),
    retrieve=extend_schema(tags=['Admin Meal Cycle'], summary='Retrieve cycle plan line'),
    create=extend_schema(tags=['Admin Meal Cycle'], summary='Create cycle plan line'),
    partial_update=extend_schema(tags=['Admin Meal Cycle'], summary='Update cycle plan line'),
    destroy=extend_schema(
        tags=['Admin Meal Cycle'],
        summary='Delete cycle plan line',
        responses={204: OpenApiResponse(description='Plan line deleted')},
    ),
)
class MealCyclePlanLineViewSet(viewsets.ModelViewSet):
    queryset = MealCyclePlanLine.objects.select_related('plan', 'ingredient', 'plan__cycle')
    serializer_class = MealCyclePlanLineSerializer
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    permission_classes = [IsVerifiedAdmin]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = MealCyclePlanLineFilter
    ordering_fields = ['servings_count', 'created_at']
    ordering = ['ingredient__name']
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        line = self.get_object()
        if line.plan.is_finalized:
            return Response(
                {'plan': ['Finalized plans cannot be edited. Reopen the plan first.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)
