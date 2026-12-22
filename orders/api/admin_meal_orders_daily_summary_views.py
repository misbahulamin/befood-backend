from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.api.admin_meal_orders_daily_summary_serializers import (
    MealOrdersDailySummarySerializer,
)
from orders.services.meal_orders_daily_summary import build_meal_orders_daily_summary
from user_management.api.permissions import IsVerifiedAdmin

ADMIN_MEAL_ORDERS_SUMMARY_TAG = 'Admin Meal Orders Daily Summary'


class MealOrdersDailySummaryView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[ADMIN_MEAL_ORDERS_SUMMARY_TAG],
        summary='Current-period Test/Guest meal order counts (admin)',
        description=(
            'Lightweight verified-admin summary for Operations sidebar badges. '
            'Counts are order rows for the server business date + current meal period '
            '(cancelled/failed Test Meals and cancelled Guest Meals excluded). '
            'When meal-off returns no active period (pre-lunch), period is mapped to lunch.'
        ),
        responses={
            200: MealOrdersDailySummarySerializer,
            401: OpenApiResponse(description='Authentication required'),
            403: OpenApiResponse(description='Verified admin required'),
        },
    )
    def get(self, request):
        return Response(build_meal_orders_daily_summary())
