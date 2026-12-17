from rest_framework import serializers

from analytics.catalog import ALLOWED_ENVIRONMENTS, ALLOWED_PLATFORMS
from analytics.models import EventSource


class AnalyticsEventIngestSerializer(serializers.Serializer):
    event_id = serializers.UUIDField()
    event_name = serializers.CharField(max_length=128)
    platform = serializers.ChoiceField(choices=sorted(ALLOWED_PLATFORMS))
    occurred_at = serializers.DateTimeField()
    properties = serializers.DictField(required=False, default=dict)
    anonymous_id = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=''
    )
    installation_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    business_key = serializers.CharField(
        required=False, allow_blank=True, max_length=255, default=''
    )
    event_source = serializers.ChoiceField(
        choices=EventSource.choices,
        required=False,
        default=EventSource.CLIENT,
    )
    app_version = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=''
    )
    os_name = serializers.CharField(required=False, allow_blank=True, max_length=64, default='')
    os_version = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=''
    )
    device_type = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=''
    )
    browser = serializers.CharField(
        required=False, allow_blank=True, max_length=128, default=''
    )
    flow_id = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=''
    )
    environment = serializers.ChoiceField(
        choices=sorted(e for e in ALLOWED_ENVIRONMENTS if e),
        required=False,
        allow_blank=True,
        default='',
    )


class AnalyticsEventBatchIngestSerializer(serializers.Serializer):
    events = AnalyticsEventIngestSerializer(many=True)


class AnalyticsEventAckSerializer(serializers.Serializer):
    event_id = serializers.UUIDField()
    created = serializers.BooleanField()
    duplicate = serializers.BooleanField()
