from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from analytics.api.openapi import ANALYTICS_ADMIN_TAG
from analytics.services.admin_queries import (
    build_customer_installations,
    build_customer_product_summary,
    build_engagement_analytics,
    build_event_explorer,
    build_feature_analytics,
    build_funnel_analytics,
    build_installation_analytics,
    build_overview,
    build_package_analytics,
    build_platform_analytics,
    build_registration_analytics,
    build_retention_analytics,
    build_screen_analytics,
    csv_export,
    customer_activity_timeline_queryset,
    serialize_explorer_item,
    serialize_timeline_item,
)
from user_management.api.permissions import IsVerifiedAdmin


class AnalyticsPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


def _handle(exc):
    if isinstance(exc, NotFound):
        return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, ValidationError):
        return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
    raise exc


class AdminAnalyticsOverviewView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsOverview',
        summary='User analytics overview KPIs with previous-period comparison',
        parameters=[
            OpenApiParameter(name='preset', type=str, required=False),
            OpenApiParameter(name='from', type=str, required=False),
            OpenApiParameter(name='to', type=str, required=False),
            OpenApiParameter(name='platform', type=str, required=False),
            OpenApiParameter(name='registration_source', type=str, required=False),
        ],
        responses={200: OpenApiResponse(description='KPI payload')},
    )
    def get(self, request):
        try:
            return Response(build_overview(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsRegistrationView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsRegistration',
        summary='Registration source trends',
        responses={200: OpenApiResponse(description='Registration analytics')},
    )
    def get(self, request):
        try:
            return Response(build_registration_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsPlatformView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsPlatform',
        summary='Platform / session / version breakdown',
        responses={200: OpenApiResponse(description='Platform analytics')},
    )
    def get(self, request):
        try:
            return Response(build_platform_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsInstallationsView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsInstallations',
        summary='Installation lifecycle analytics',
        responses={200: OpenApiResponse(description='Installation analytics')},
    )
    def get(self, request):
        try:
            return Response(build_installation_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsEngagementView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsEngagement',
        summary='DAU / new vs returning engagement series',
        responses={200: OpenApiResponse(description='Engagement analytics')},
    )
    def get(self, request):
        try:
            return Response(build_engagement_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsFeaturesView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsFeatures',
        summary='Feature usage aggregates',
        responses={200: OpenApiResponse(description='Feature analytics')},
    )
    def get(self, request):
        try:
            return Response(build_feature_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsFunnelView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsFunnel',
        summary='Conversion funnel with drop-off',
        responses={200: OpenApiResponse(description='Funnel analytics')},
    )
    def get(self, request):
        try:
            return Response(build_funnel_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsRetentionView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsRetention',
        summary='Cohort retention analytics',
        responses={200: OpenApiResponse(description='Retention analytics')},
    )
    def get(self, request):
        try:
            return Response(build_retention_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsExplorerView(APIView):
    permission_classes = [IsVerifiedAdmin]
    pagination_class = AnalyticsPagination

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsEventExplorer',
        summary='Paginated raw event explorer (no aggregation wait)',
        parameters=[
            OpenApiParameter(name='preset', type=str, required=False),
            OpenApiParameter(name='from', type=str, required=False),
            OpenApiParameter(name='to', type=str, required=False),
            OpenApiParameter(name='event_name', type=str, required=False),
            OpenApiParameter(name='event_category', type=str, required=False),
            OpenApiParameter(name='platform', type=str, required=False),
            OpenApiParameter(name='environment', type=str, required=False),
            OpenApiParameter(name='flow_id', type=str, required=False),
            OpenApiParameter(name='customer_public_id', type=str, required=False),
            OpenApiParameter(name='event_source', type=str, required=False),
        ],
        responses={200: OpenApiResponse(description='Paginated events')},
    )
    def get(self, request):
        try:
            qs = build_event_explorer(request.query_params)
        except (ValidationError, NotFound) as exc:
            return _handle(exc)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        rows = [serialize_explorer_item(event) for event in page]
        return paginator.get_paginated_response(rows)


class AdminAnalyticsPackagesView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsPackages',
        summary='Package impression/view/subscribe performance',
        responses={200: OpenApiResponse(description='Package analytics')},
    )
    def get(self, request):
        try:
            return Response(build_package_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsScreensView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsScreens',
        summary='Screen/navigation analytics with scroll depth',
        responses={200: OpenApiResponse(description='Screen analytics')},
    )
    def get(self, request):
        try:
            return Response(build_screen_analytics(request.query_params))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminAnalyticsExportView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminAnalyticsExport',
        summary='CSV export for allowlisted analytics datasets',
        parameters=[
            OpenApiParameter(name='dataset', type=str, required=True),
            OpenApiParameter(name='preset', type=str, required=False),
            OpenApiParameter(name='from', type=str, required=False),
            OpenApiParameter(name='to', type=str, required=False),
        ],
        responses={200: OpenApiResponse(description='CSV file')},
    )
    def get(self, request):
        dataset = (request.query_params.get('dataset') or '').strip().lower()
        try:
            return csv_export(dataset, request.query_params)
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminCustomerProductSummaryView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminCustomerProductSummary',
        summary='Per-customer product analytics summary',
        responses={
            200: OpenApiResponse(description='Summary'),
            404: OpenApiResponse(description='Customer not found'),
        },
    )
    def get(self, request, public_id):
        try:
            return Response(build_customer_product_summary(public_id))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminCustomerProductInstallationsView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminCustomerProductInstallations',
        summary='Per-customer device installations',
        responses={200: OpenApiResponse(description='Installations')},
    )
    def get(self, request, public_id):
        try:
            return Response(build_customer_installations(public_id))
        except (ValidationError, NotFound) as exc:
            return _handle(exc)


class AdminCustomerProductTimelineView(APIView):
    permission_classes = [IsVerifiedAdmin]
    pagination_class = AnalyticsPagination

    @extend_schema(
        tags=[ANALYTICS_ADMIN_TAG],
        operation_id='adminCustomerProductTimeline',
        summary='Paginated chronological product activity timeline',
        responses={200: OpenApiResponse(description='Timeline page')},
    )
    def get(self, request, public_id):
        try:
            qs = customer_activity_timeline_queryset(public_id)
        except (ValidationError, NotFound) as exc:
            return _handle(exc)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        rows = [serialize_timeline_item(event) for event in page]
        return paginator.get_paginated_response(rows)
