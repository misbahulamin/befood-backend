from rest_framework import serializers

from support.models import SupportConversation, SupportMessage
from support.services.presence import customer_online_for_conversation, support_agent_online


class SupportMessageSerializer(serializers.ModelSerializer):
    public_id = serializers.UUIDField(read_only=True)
    faq_question_public_id = serializers.SerializerMethodField()

    class Meta:
        model = SupportMessage
        fields = (
            'public_id',
            'sender_type',
            'body',
            'is_read_by_customer',
            'is_read_by_admin',
            'is_auto_reply',
            'message_origin',
            'faq_question_public_id',
            'created_at',
        )
        read_only_fields = fields

    def get_faq_question_public_id(self, obj) -> str | None:
        faq = getattr(obj, 'faq_question', None)
        if faq is None:
            return None
        return str(faq.public_id)


class FaqReplyCreateSerializer(serializers.Serializer):
    faq_question_public_id = serializers.UUIDField()
    client_request_id = serializers.CharField(max_length=128, allow_blank=False)

    def validate_client_request_id(self, value: str) -> str:
        key = (value or '').strip()
        if not key:
            raise serializers.ValidationError('This field is required.')
        return key


class FaqReplyResponseSerializer(serializers.Serializer):
    customer_message = SupportMessageSerializer()
    reply_message = SupportMessageSerializer()


class SupportAutoReplySettingsSerializer(serializers.Serializer):
    is_enabled = serializers.BooleanField(required=False)
    open_time = serializers.CharField(required=False, max_length=8)
    close_time = serializers.CharField(required=False, max_length=8)
    delay_minutes = serializers.IntegerField(required=False, min_value=1)
    during_hours_template = serializers.CharField(required=False, allow_blank=False)
    outside_hours_template = serializers.CharField(required=False, allow_blank=False)


class SupportMessageCreateSerializer(serializers.Serializer):
    message = serializers.CharField(required=False, allow_blank=False)
    body = serializers.CharField(required=False, allow_blank=False)

    def validate(self, attrs):
        text = attrs.get('message') or attrs.get('body') or ''
        text = text.strip()
        if not text:
            raise serializers.ValidationError({'message': ['This field is required.']})
        attrs['message'] = text
        return attrs


class CustomerConversationSerializer(serializers.ModelSerializer):
    public_id = serializers.UUIDField(read_only=True)
    support_agent_online = serializers.SerializerMethodField()

    class Meta:
        model = SupportConversation
        fields = (
            'public_id',
            'status',
            'last_message',
            'last_message_at',
            'customer_unread_count',
            'created_at',
            'updated_at',
            'support_agent_online',
        )
        read_only_fields = fields

    def get_support_agent_online(self, obj) -> bool:
        return support_agent_online()


class AdminConversationListSerializer(serializers.ModelSerializer):
    public_id = serializers.UUIDField(read_only=True)
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()
    customer_public_id = serializers.SerializerMethodField()
    customer_online = serializers.SerializerMethodField()
    profile_picture_url = serializers.SerializerMethodField()

    class Meta:
        model = SupportConversation
        fields = (
            'public_id',
            'status',
            'last_message',
            'last_message_at',
            'last_message_sender',
            'admin_unread_count',
            'customer_unread_count',
            'customer_public_id',
            'customer_name',
            'customer_phone',
            'customer_email',
            'customer_online',
            'profile_picture_url',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_customer_name(self, obj) -> str:
        user = obj.customer.user
        return (user.get_full_name() or user.username or '').strip()

    def get_customer_phone(self, obj) -> str:
        return obj.customer.phone or ''

    def get_customer_email(self, obj) -> str:
        return obj.customer.user.email or ''

    def get_customer_public_id(self, obj) -> str:
        return str(obj.customer.public_id)

    def get_customer_online(self, obj) -> bool:
        return customer_online_for_conversation(str(obj.public_id))

    def get_profile_picture_url(self, obj):
        from user_management.services.profile_picture import get_profile_picture_url

        return get_profile_picture_url(obj.customer, request=self.context.get('request'))


class AdminConversationDetailSerializer(AdminConversationListSerializer):
    pass


class AdminReplySerializer(serializers.Serializer):
    message = serializers.CharField(required=False, allow_blank=False)
    body = serializers.CharField(required=False, allow_blank=False)

    def validate(self, attrs):
        text = attrs.get('message') or attrs.get('body') or ''
        text = text.strip()
        if not text:
            raise serializers.ValidationError({'message': ['This field is required.']})
        attrs['message'] = text
        return attrs


class AdminStartConversationSerializer(serializers.Serializer):
    """Start (or resume) the single conversation for a customer.

    ``message`` / ``body`` are optional. When either key is present and
    non-null, it uses the same non-empty normalization as ``AdminReplySerializer``.
    """

    customer_public_id = serializers.UUIDField()
    message = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    body = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        initial = self.initial_data if isinstance(self.initial_data, dict) else {}
        message_provided = 'message' in initial and initial.get('message') is not None
        body_provided = 'body' in initial and initial.get('body') is not None
        if not message_provided and not body_provided:
            attrs['message'] = None
            return attrs

        raw_message = attrs.get('message') if message_provided else None
        raw_body = attrs.get('body') if body_provided else None
        text = raw_message or raw_body or ''
        if not isinstance(text, str):
            raise serializers.ValidationError({'message': ['This field is required.']})
        text = text.strip()
        if not text:
            raise serializers.ValidationError({'message': ['This field is required.']})
        attrs['message'] = text
        return attrs


class AdminStartConversationResponseSerializer(serializers.Serializer):
    conversation = AdminConversationDetailSerializer()
    message = SupportMessageSerializer(allow_null=True)
    created = serializers.BooleanField()


class AdminStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SupportConversation.Status.choices)
