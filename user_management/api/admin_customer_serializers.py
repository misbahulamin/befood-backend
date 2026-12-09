from rest_framework import serializers

from orders.models import CustomerSubscription, Order, OrderDelivery, SubscriptionCancellation
from orders.api.subscription_serializers import CLIENT_CANCEL_REASON_CHOICES
from user_management.models import CustomerAddress, CustomerAdminNote, CustomerProfile, SocialIdentity
from user_management.services.admin_customer import (
    build_active_order_payload,
    build_active_subscription_payload,
    build_current_package_summary,
    build_overview_metrics,
    build_wallet_summary,
    get_customer_wallet,
)
from user_management.services.admin_dashboard import build_current_meal_status
from user_management.validators import format_bd_phone_e164
from wallet.models import WalletTransaction


class AdminCustomerAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerAddress
        fields = (
            'public_id',
            'address_type',
            'full_address',
            'city',
            'area',
            'building_name',
            'floor',
            'flat_number',
            'landmark',
            'latitude',
            'longitude',
            'is_default_delivery',
        )
        read_only_fields = fields


class AdminCustomerListSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    name = serializers.SerializerMethodField()
    email = serializers.EmailField(source='user.email', read_only=True)
    phone = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(source='user.is_active', read_only=True)
    account_status = serializers.SerializerMethodField()
    verification_status = serializers.SerializerMethodField()
    registered_at = serializers.DateTimeField(source='user.date_joined', read_only=True)
    profile_picture_url = serializers.SerializerMethodField()
    current_package = serializers.SerializerMethodField()
    wallet_balance = serializers.SerializerMethodField()
    meal_service_blocked_low_balance = serializers.BooleanField(read_only=True)
    meal_service_blocked_at = serializers.DateTimeField(read_only=True, allow_null=True)
    delivery_sub_location = serializers.SerializerMethodField()
    delivery_location = serializers.SerializerMethodField()
    delivery_zone = serializers.SerializerMethodField()
    lifecycle = serializers.SerializerMethodField()
    last_subscription_package = serializers.SerializerMethodField()
    churn_date = serializers.SerializerMethodField()
    tenure_days = serializers.SerializerMethodField()
    total_meals_delivered = serializers.SerializerMethodField()
    last_cancel_reason = serializers.SerializerMethodField()

    class Meta:
        model = CustomerProfile
        fields = (
            'public_id',
            'user_id',
            'name',
            'email',
            'phone',
            'profile_picture_url',
            'is_active',
            'account_status',
            'is_email_verified',
            'verification_status',
            'email_verified_at',
            'registered_at',
            'current_package',
            'wallet_balance',
            'meal_service_blocked_low_balance',
            'meal_service_blocked_at',
            'delivery_sub_location',
            'delivery_location',
            'delivery_zone',
            'lifecycle',
            'last_subscription_package',
            'churn_date',
            'tenure_days',
            'total_meals_delivered',
            'last_cancel_reason',
        )
        read_only_fields = fields

    def get_name(self, obj):
        full = f'{obj.user.first_name} {obj.user.last_name}'.strip()
        return full or obj.user.email

    def get_phone(self, obj):
        return format_bd_phone_e164(obj.phone)

    def get_account_status(self, obj):
        return 'active' if obj.user.is_active else 'inactive'

    def get_verification_status(self, obj):
        return 'verified' if obj.is_email_verified else 'unverified'

    def get_profile_picture_url(self, obj):
        from user_management.services.profile_picture import get_profile_picture_url

        return get_profile_picture_url(obj, request=self.context.get('request'))

    def get_current_package(self, obj):
        return build_current_package_summary(obj)

    def get_wallet_balance(self, obj):
        wallet = get_customer_wallet(obj)
        if wallet is None:
            return None
        return f'{wallet.balance:.2f}'

    def get_delivery_sub_location(self, obj):
        from delivery_zones.services.assignment import (
            resolve_operational_sub_location,
            sub_location_summary,
        )

        return sub_location_summary(resolve_operational_sub_location(obj))

    def get_delivery_location(self, obj):
        from delivery_zones.services.assignment import (
            location_summary,
            resolve_operational_location,
        )

        return location_summary(resolve_operational_location(obj))

    def get_delivery_zone(self, obj):
        from delivery_zones.services.assignment import (
            resolve_operational_location,
            zone_summary_from_location,
        )

        return zone_summary_from_location(resolve_operational_location(obj))

    def get_lifecycle(self, obj):
        return getattr(obj, 'lifecycle', None)

    def get_last_subscription_package(self, obj):
        return getattr(obj, 'last_subscription_package', None)

    def get_churn_date(self, obj):
        value = getattr(obj, 'churn_date', None)
        return value.isoformat() if value else None

    def get_tenure_days(self, obj):
        value = getattr(obj, 'tenure_days', None)
        if value is not None:
            if hasattr(value, 'days'):
                return value.days
            return int(value)
        churn_date = getattr(obj, 'churn_date', None)
        started = getattr(obj, 'last_subscription_started_on', None)
        if churn_date is not None and started is not None:
            return max((churn_date - started).days, 0)
        return None

    def get_total_meals_delivered(self, obj):
        return getattr(obj, 'total_meals_delivered', None)

    def get_last_cancel_reason(self, obj):
        return getattr(obj, 'last_cancel_reason', None)


class AdminCustomerDetailSerializer(AdminCustomerListSerializer):
    first_name = serializers.CharField(source='user.first_name', read_only=True)
    last_name = serializers.CharField(source='user.last_name', read_only=True)
    occupation = serializers.CharField(read_only=True)
    gender = serializers.CharField(read_only=True, allow_null=True)
    birth_date = serializers.DateField(read_only=True, allow_null=True)
    is_bachelor = serializers.BooleanField(read_only=True)
    organization_name = serializers.CharField(read_only=True, allow_null=True)
    academic_year_or_position = serializers.CharField(read_only=True, allow_null=True)
    has_allergy = serializers.BooleanField(read_only=True)
    allergy_details = serializers.CharField(read_only=True)
    restricted_foods = serializers.CharField(read_only=True)
    preferred_food_type = serializers.CharField(read_only=True, allow_null=True)
    spice_level = serializers.CharField(read_only=True, allow_null=True)
    religious = serializers.CharField(read_only=True, allow_null=True)
    delivery_instruction = serializers.CharField(read_only=True)
    preferred_delivery_time = serializers.TimeField(read_only=True, allow_null=True)
    profile_completed = serializers.BooleanField(read_only=True)
    profile_completion_percentage = serializers.IntegerField(read_only=True)
    addresses = AdminCustomerAddressSerializer(many=True, read_only=True)
    summary = serializers.SerializerMethodField()
    active_subscription = serializers.SerializerMethodField()
    wallet_summary = serializers.SerializerMethodField()
    active_order = serializers.SerializerMethodField()
    is_phone_verified = serializers.BooleanField(read_only=True)
    phone_verified_at = serializers.DateTimeField(read_only=True, allow_null=True)
    last_login = serializers.DateTimeField(source='user.last_login', read_only=True, allow_null=True)
    social_identities = serializers.SerializerMethodField()
    google_connected = serializers.SerializerMethodField()
    facebook_connected = serializers.SerializerMethodField()
    apple_connected = serializers.SerializerMethodField()
    current_meal_status = serializers.SerializerMethodField()

    class Meta(AdminCustomerListSerializer.Meta):
        fields = AdminCustomerListSerializer.Meta.fields + (
            'first_name',
            'last_name',
            'occupation',
            'gender',
            'birth_date',
            'is_bachelor',
            'organization_name',
            'academic_year_or_position',
            'has_allergy',
            'allergy_details',
            'restricted_foods',
            'preferred_food_type',
            'spice_level',
            'religious',
            'delivery_instruction',
            'preferred_delivery_time',
            'profile_completed',
            'profile_completion_percentage',
            'addresses',
            'summary',
            'active_subscription',
            'wallet_summary',
            'active_order',
            'is_phone_verified',
            'phone_verified_at',
            'last_login',
            'social_identities',
            'google_connected',
            'facebook_connected',
            'apple_connected',
            'current_meal_status',
            'created_at',
            'updated_at',
        )

    def get_summary(self, obj):
        return build_overview_metrics(obj)

    def get_active_subscription(self, obj):
        return build_active_subscription_payload(obj)

    def get_wallet_summary(self, obj):
        return build_wallet_summary(obj)

    def get_active_order(self, obj):
        return build_active_order_payload(obj)

    def get_current_meal_status(self, obj):
        return build_current_meal_status(obj)

    def _linked_providers(self, obj) -> set[str]:
        cached = getattr(obj, '_admin_linked_providers', None)
        if cached is not None:
            return cached
        providers = set(
            SocialIdentity.objects.filter(user_id=obj.user_id).values_list('provider', flat=True)
        )
        obj._admin_linked_providers = providers
        return providers

    def get_social_identities(self, obj):
        linked = self._linked_providers(obj)
        return [
            {
                'provider': provider,
                'connected': provider in linked,
            }
            for provider in (
                SocialIdentity.Provider.GOOGLE,
                SocialIdentity.Provider.FACEBOOK,
                SocialIdentity.Provider.APPLE,
            )
        ]

    def get_google_connected(self, obj):
        return SocialIdentity.Provider.GOOGLE in self._linked_providers(obj)

    def get_facebook_connected(self, obj):
        return SocialIdentity.Provider.FACEBOOK in self._linked_providers(obj)

    def get_apple_connected(self, obj):
        return SocialIdentity.Provider.APPLE in self._linked_providers(obj)


class AdminCustomerActiveSubscriptionSerializer(serializers.Serializer):
    active_subscription = serializers.JSONField(allow_null=True)


class AdminCustomerActiveOrderSerializer(serializers.Serializer):
    active_order = serializers.JSONField(allow_null=True)


class AdminCustomerWalletOverviewSerializer(serializers.Serializer):
    wallet_overview = serializers.JSONField()


class AdminCustomerSubscriptionHistorySerializer(serializers.ModelSerializer):
    meal_public_id = serializers.UUIDField(source='meal.public_id', read_only=True)
    delivered_count = serializers.IntegerField(read_only=True)
    skipped_count = serializers.IntegerField(read_only=True)
    remaining_meals = serializers.IntegerField(source='scheduled_count', read_only=True)

    class Meta:
        model = CustomerSubscription
        fields = (
            'public_id',
            'meal_public_id',
            'meal_name_snapshot',
            'meal_period_snapshot',
            'status',
            'started_on',
            'cancel_effective_on',
            'cancelled_at',
            'delivered_count',
            'skipped_count',
            'remaining_meals',
            'customer_note',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class AdminCustomerOrderHistorySerializer(serializers.ModelSerializer):
    meal_public_id = serializers.UUIDField(source='meal.public_id', read_only=True)
    delivered_count = serializers.IntegerField(read_only=True)
    skipped_count = serializers.IntegerField(read_only=True)
    remaining_meals = serializers.IntegerField(source='scheduled_count', read_only=True)

    class Meta:
        model = Order
        fields = (
            'public_id',
            'meal_public_id',
            'meal_name_snapshot',
            'meal_type_snapshot',
            'meal_period_snapshot',
            'total_price_snapshot',
            'per_meal_price_snapshot',
            'order_status',
            'order_start_date',
            'order_end_date',
            'order_month',
            'service_days_count',
            'delivered_count',
            'skipped_count',
            'remaining_meals',
            'customer_note',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class AdminCustomerMealHistorySerializer(serializers.ModelSerializer):
    order_public_id = serializers.SerializerMethodField()
    subscription_public_id = serializers.SerializerMethodField()
    package_name = serializers.SerializerMethodField()

    class Meta:
        model = OrderDelivery
        fields = (
            'public_id',
            'order_public_id',
            'subscription_public_id',
            'package_name',
            'service_date',
            'meal_period',
            'status',
            'skip_source',
            'note',
            'payment_status',
            'charged_amount',
            'marked_at',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_order_public_id(self, obj):
        if obj.order_id:
            return str(obj.order.public_id)
        return None

    def get_subscription_public_id(self, obj):
        if obj.subscription_id:
            return str(obj.subscription.public_id)
        return None

    def get_package_name(self, obj):
        if obj.order_id:
            return obj.order.meal_name_snapshot
        if obj.subscription_id:
            return obj.subscription.meal_name_snapshot
        return None


class AdminCustomerWalletTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = WalletTransaction
        fields = (
            'public_id',
            'type',
            'direction',
            'amount',
            'balance_after',
            'status',
            'method',
            'external_ref',
            'note',
            'reviewed_at',
            'rejection_reason',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields


class AdminCustomerActivitySerializer(serializers.Serializer):
    event_type = serializers.CharField()
    occurred_at = serializers.DateTimeField()
    summary = serializers.CharField()
    refs = serializers.DictField()


class AdminCancelSubscriptionMealSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    service_date = serializers.DateField()
    meal_period = serializers.CharField()
    estimated_charge = serializers.CharField()


class AdminCancelSubscriptionActorSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()


class AdminCancelSubscriptionInfoSerializer(serializers.Serializer):
    public_id = serializers.UUIDField()
    status = serializers.CharField()
    cancelled_at = serializers.DateTimeField(allow_null=True)
    cancel_effective_on = serializers.DateField(allow_null=True)
    cancel_source = serializers.CharField(allow_null=True)
    cancelled_by = AdminCancelSubscriptionActorSerializer(allow_null=True)


class AdminCancelSubscriptionWalletSerializer(serializers.Serializer):
    balance = serializers.CharField()
    recharge_balance = serializers.CharField()
    meal_stop_threshold = serializers.CharField()
    finalized_meal_liability = serializers.CharField()
    withdrawable_balance = serializers.CharField()


class AdminCancelSubscriptionResultSerializer(serializers.Serializer):
    subscription = AdminCancelSubscriptionInfoSerializer()
    cancelled_meals = AdminCancelSubscriptionMealSerializer(many=True)
    preserved_finalized_meals = AdminCancelSubscriptionMealSerializer(many=True)
    wallet = AdminCancelSubscriptionWalletSerializer()


class AdminCancelSubscriptionRequestSerializer(serializers.Serializer):
    reason_code = serializers.ChoiceField(choices=CLIENT_CANCEL_REASON_CHOICES)
    reason_text = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
        default='',
    )
    # Legacy optional free-text; mapped to reason_text when reason_text omitted.
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, attrs):
        text = attrs.get('reason_text') or attrs.get('reason') or ''
        attrs['reason_text'] = text
        return attrs


class AdminCustomerAnalyticsNamedCountSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    count = serializers.IntegerField()


class AdminCustomerAnalyticsConsumptionSerializer(serializers.Serializer):
    lifetime_total = serializers.IntegerField()
    window_total = serializers.IntegerField()
    by_meal_period = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    by_meal_type = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    top_meals = AdminCustomerAnalyticsNamedCountSerializer(many=True)


class AdminCustomerAnalyticsMealOffSerializer(serializers.Serializer):
    lifetime_total = serializers.IntegerField()
    window_total = serializers.IntegerField()
    by_meal_period = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    by_weekday = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    top_off_meals_lifetime = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    top_off_meals_window = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    top_off_menus_window = AdminCustomerAnalyticsNamedCountSerializer(many=True)


class AdminCustomerAnalyticsBlockedSerializer(serializers.Serializer):
    currently_blocked = serializers.BooleanField()
    blocked_at = serializers.CharField(allow_null=True)
    blocked_meals_estimate = serializers.IntegerField()
    blocked_meals_window_estimate = serializers.IntegerField()
    note = serializers.CharField()


class AdminCustomerAnalyticsRechargeSampleSerializer(serializers.Serializer):
    public_id = serializers.CharField()
    amount = serializers.CharField()
    method = serializers.CharField()
    created_at = serializers.CharField(allow_null=True)
    reviewed_at = serializers.CharField(allow_null=True)


class AdminCustomerAnalyticsWalletRechargeSerializer(serializers.Serializer):
    recharge_count = serializers.IntegerField()
    total_recharged = serializers.CharField()
    average_amount = serializers.CharField(allow_null=True)
    last_recharge_at = serializers.CharField(allow_null=True)
    on_time_count = serializers.IntegerField()
    recharges_after_block_count = serializers.IntegerField()
    median_gap_days = serializers.FloatField(allow_null=True)
    by_method = AdminCustomerAnalyticsNamedCountSerializer(many=True)
    recent = AdminCustomerAnalyticsRechargeSampleSerializer(many=True)
    note = serializers.CharField(allow_null=True)


class AdminCustomerAnalyticsMatrixSerializer(serializers.Serializer):
    delivery_rate = serializers.FloatField(allow_null=True)
    preference_off_rate = serializers.FloatField(allow_null=True)
    block_rate_estimate = serializers.FloatField(allow_null=True)
    recharges_per_30d = serializers.FloatField(allow_null=True)


class AdminCustomerAnalyticsSerializer(serializers.Serializer):
    generated_at = serializers.CharField()
    timezone = serializers.CharField()
    window = serializers.DictField()
    consumption = AdminCustomerAnalyticsConsumptionSerializer()
    meal_off = AdminCustomerAnalyticsMealOffSerializer()
    blocked_low_balance = AdminCustomerAnalyticsBlockedSerializer()
    wallet_recharge = AdminCustomerAnalyticsWalletRechargeSerializer()
    matrix = AdminCustomerAnalyticsMatrixSerializer()


def _admin_display_name(user):
    if user is None:
        return 'Former admin'
    full = f'{user.first_name} {user.last_name}'.strip()
    return full or user.email or 'Former admin'


class CustomerAdminNoteSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()
    updated_by = serializers.SerializerMethodField()

    class Meta:
        model = CustomerAdminNote
        fields = (
            'public_id',
            'body',
            'created_by',
            'created_at',
            'updated_by',
            'updated_at',
        )
        read_only_fields = fields

    def get_created_by(self, obj):
        return _admin_display_name(obj.created_by)

    def get_updated_by(self, obj):
        if obj.updated_at is None and obj.updated_by_id is None:
            return None
        return _admin_display_name(obj.updated_by)


class CustomerAdminNoteCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000, allow_blank=False, trim_whitespace=True)


class CustomerAdminNoteUpdateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000, allow_blank=False, trim_whitespace=True)