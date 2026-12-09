"""Verified-admin delivery fee settings, tiers, and billing preview APIs."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from delivery_zones.models import DeliverySubLocation
from user_management.api.permissions import IsVerifiedAdmin
from wallet.api.delivery_fee_settings_serializers import (
    DeliveryFeeBillingPreviewSerializer,
    DeliveryFeePricingTierSerializer,
    DeliveryFeePricingTierWriteSerializer,
    DeliveryFeeSettingsSerializer,
    DeliveryFeeSettingsUpdateSerializer,
)
from wallet.models import DeliveryFeePricingTier
from wallet.services.delivery_fee_settings import (
    DeliveryFeeSettingsError,
    get_delivery_fee_settings,
    save_pricing_tier,
    update_delivery_fee_settings,
)
from wallet.services.monthly_delivery_fee_billing import preview_sub_location_billing

SETTINGS_TAG = 'Admin Delivery Fee Settings'


class DeliveryFeeSettingsView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeSettingsRetrieve',
        summary='Get delivery fee configuration',
        responses={200: DeliveryFeeSettingsSerializer},
    )
    def get(self, request):
        settings_obj = get_delivery_fee_settings()
        return Response(DeliveryFeeSettingsSerializer(settings_obj).data)

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeSettingsUpdate',
        summary='Update delivery fee configuration',
        request=DeliveryFeeSettingsUpdateSerializer,
        responses={
            200: DeliveryFeeSettingsSerializer,
            400: OpenApiResponse(description='Validation error'),
        },
    )
    def patch(self, request):
        settings_obj = get_delivery_fee_settings()
        serializer = DeliveryFeeSettingsUpdateSerializer(
            data=request.data,
            context={'settings': settings_obj},
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            updated = update_delivery_fee_settings(**serializer.validated_data)
        except DeliveryFeeSettingsError as exc:
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                    'error_code': getattr(exc, 'code', 'INVALID_DELIVERY_FEE_SETTINGS'),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(DeliveryFeeSettingsSerializer(updated).data)


class DeliveryFeePricingTierListCreateView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeTierList',
        summary='List Both pricing tiers',
        responses={200: DeliveryFeePricingTierSerializer(many=True)},
    )
    def get(self, request):
        qs = DeliveryFeePricingTier.objects.order_by(
            'sort_order', 'min_subscribers', 'id'
        )
        return Response(DeliveryFeePricingTierSerializer(qs, many=True).data)

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeTierCreate',
        summary='Create a Both pricing tier',
        request=DeliveryFeePricingTierWriteSerializer,
        responses={201: DeliveryFeePricingTierSerializer},
    )
    def post(self, request):
        serializer = DeliveryFeePricingTierWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            tier = save_pricing_tier(**serializer.validated_data)
        except DeliveryFeeSettingsError as exc:
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                    'error_code': getattr(exc, 'code', 'INVALID_TIER'),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(
            DeliveryFeePricingTierSerializer(tier).data,
            status=status.HTTP_201_CREATED,
        )


class DeliveryFeePricingTierDetailView(APIView):
    permission_classes = [IsVerifiedAdmin]

    def _get(self, tier_id: int) -> DeliveryFeePricingTier:
        return get_object_or_404(DeliveryFeePricingTier, pk=tier_id)

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeTierUpdate',
        summary='Update a Both pricing tier',
        request=DeliveryFeePricingTierWriteSerializer,
        responses={200: DeliveryFeePricingTierSerializer},
    )
    def patch(self, request, tier_id: int):
        tier = self._get(tier_id)
        serializer = DeliveryFeePricingTierWriteSerializer(
            data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            updated = save_pricing_tier(
                tier=tier,
                min_subscribers=data.get('min_subscribers', tier.min_subscribers),
                max_subscribers=data.get(
                    'max_subscribers',
                    tier.max_subscribers,
                ),
                amount=data.get('amount', tier.amount),
                is_active=data.get('is_active', tier.is_active),
                sort_order=data.get('sort_order', tier.sort_order),
                code=data.get('code', tier.code),
            )
        except DeliveryFeeSettingsError as exc:
            return Response(
                {
                    'success': False,
                    'message': str(exc),
                    'errors': getattr(exc, 'message_dict', {'detail': [str(exc)]}),
                    'error_code': getattr(exc, 'code', 'INVALID_TIER'),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(DeliveryFeePricingTierSerializer(updated).data)

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeTierDelete',
        summary='Delete a Both pricing tier',
        responses={204: OpenApiResponse(description='Deleted')},
    )
    def delete(self, request, tier_id: int):
        tier = self._get(tier_id)
        tier.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeliveryFeeBillingPreviewView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        tags=[SETTINGS_TAG],
        operation_id='adminDeliveryFeeBillingPreview',
        summary='Read-only monthly billing preview for a sub-location',
        request=DeliveryFeeBillingPreviewSerializer,
        responses={200: OpenApiResponse(description='Preview payload (no debit)')},
    )
    def post(self, request):
        serializer = DeliveryFeeBillingPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sub = get_object_or_404(
            DeliverySubLocation,
            public_id=serializer.validated_data['sub_location_public_id'],
        )
        preview = preview_sub_location_billing(sub)
        preview['sub_location_public_id'] = str(sub.public_id)
        preview['sub_location_name'] = sub.name
        return Response(preview)
