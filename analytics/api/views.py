from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from analytics.api.openapi import (
    ANALYTICS_TAG,
    BATCH_INGEST_EXAMPLE,
    EVENT_INGEST_EXAMPLE,
)
from analytics.api.serializers import (
    AnalyticsEventAckSerializer,
    AnalyticsEventBatchIngestSerializer,
    AnalyticsEventIngestSerializer,
)
from analytics.services.exceptions import AnalyticsConflictError, AnalyticsValidationError
from analytics.services.ingest import ingest_event, ingest_event_batch


class AnalyticsAnonIngestThrottle(AnonRateThrottle):
    rate = '60/min'


class AnalyticsUserIngestThrottle(UserRateThrottle):
    rate = '120/min'


def _error_response(exc, http_status=None):
    return Response(
        {
            'success': False,
            'message': str(exc),
            'errors': getattr(exc, 'errors', {}),
            'error_code': getattr(exc, 'code', 'ANALYTICS_ERROR'),
        },
        status=http_status or getattr(exc, 'http_status', status.HTTP_400_BAD_REQUEST),
    )


class AnalyticsEventIngestView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [AnalyticsAnonIngestThrottle, AnalyticsUserIngestThrottle]

    @extend_schema(
        tags=[ANALYTICS_TAG],
        operation_id='analyticsEventIngest',
        summary='Ingest a single analytics event',
        description=(
            'Accepts authenticated or anonymous product analytics events. '
            'Idempotent on event_id; conflicting payloads return 409.'
        ),
        request=AnalyticsEventIngestSerializer,
        responses={
            201: AnalyticsEventAckSerializer,
            200: AnalyticsEventAckSerializer,
            409: OpenApiResponse(description='event_id conflict'),
            422: OpenApiResponse(description='Validation failed'),
            429: OpenApiResponse(description='Rate limit exceeded'),
        },
        examples=[
            OpenApiExample(
                'Screen view',
                value=EVENT_INGEST_EXAMPLE,
                request_only=True,
            )
        ],
    )
    def post(self, request):
        serializer = AnalyticsEventIngestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'success': False,
                    'message': 'Validation failed.',
                    'errors': serializer.errors,
                    'error_code': 'ANALYTICS_VALIDATION_ERROR',
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        user = request.user if request.user.is_authenticated else None
        try:
            result = ingest_event(serializer.validated_data, user=user)
        except AnalyticsConflictError as exc:
            return _error_response(exc, status.HTTP_409_CONFLICT)
        except AnalyticsValidationError as exc:
            return _error_response(exc, status.HTTP_422_UNPROCESSABLE_ENTITY)

        body = {
            'event_id': str(result.event.event_id),
            'created': result.created,
            'duplicate': result.duplicate,
        }
        http_status = status.HTTP_200_OK if result.duplicate else status.HTTP_201_CREATED
        return Response(body, status=http_status)


class AnalyticsEventBatchIngestView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [AnalyticsAnonIngestThrottle, AnalyticsUserIngestThrottle]

    @extend_schema(
        tags=[ANALYTICS_TAG],
        operation_id='analyticsEventBatchIngest',
        summary='Ingest a batch of analytics events',
        request=AnalyticsEventBatchIngestSerializer,
        responses={
            200: OpenApiResponse(description='Batch results'),
            422: OpenApiResponse(description='Validation failed / oversized batch'),
            429: OpenApiResponse(description='Rate limit exceeded'),
        },
        examples=[
            OpenApiExample(
                'Batch',
                value=BATCH_INGEST_EXAMPLE,
                request_only=True,
            )
        ],
    )
    def post(self, request):
        serializer = AnalyticsEventBatchIngestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    'success': False,
                    'message': 'Validation failed.',
                    'errors': serializer.errors,
                    'error_code': 'ANALYTICS_VALIDATION_ERROR',
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        user = request.user if request.user.is_authenticated else None
        try:
            result = ingest_event_batch(serializer.validated_data['events'], user=user)
        except AnalyticsValidationError as exc:
            return _error_response(exc, status.HTTP_422_UNPROCESSABLE_ENTITY)
        return Response(result, status=status.HTTP_200_OK)
