from rest_framework import serializers

from decimal import Decimal, InvalidOperation

from meals.models import MealCategory
from orders.models import (
    MealDemandSnapshot,
    MealOffSettings,
    Order,
    OrderDelivery,
    OrderWalletSettings,
)
from orders.services.meal_off import can_meal_off, can_meal_on, meal_off_deadline
from orders.services.order_delivery import get_order_progress
from orders.services.order_service import (
    SUBSCRIBE_REQUIRED_ERROR,
    SubscribeRequiredError,
)
from user_management.validators import format_bd_phone_e164


class OrderCreateSerializer(serializers.Serializer):
    meal_public_id = serializers.UUIDField()
    customer_note = serializers.CharField(required=False, allow_blank=True, default='')
    year = serializers.IntegerField(required=False, allow_null=True)
    month = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=12)

    def validate_meal_public_id(self, value):
        try:
            meal = MealCategory.objects.get(public_id=value)
        except MealCategory.DoesNotExist:
            raise serializers.ValidationError('Meal not found.')
        if not meal.is_active:
            raise serializers.ValidationError('This meal package is not available for ordering.')
        if meal.total_price is None:
            raise serializers.ValidationError(
                'This meal package has no published price yet. Finalize a cycle plan first.'
            )
        self.context['meal'] = meal
        return value

    def validate(self, attrs):
        user = self.context['request'].user
        profile = getattr(user, 'customer_profile', None)
        if profile is None:
            raise serializers.ValidationError('Customer profile is required to place an order.')
        from user_management.services.identity_verification import (
            IDENTITY_VERIFICATION_REQUIRED_MESSAGE,
            is_customer_identity_verified,
        )

        if not is_customer_identity_verified(user):
            raise serializers.ValidationError(IDENTITY_VERIFICATION_REQUIRED_MESSAGE)

        year = attrs.get('year')
        month = attrs.get('month')
        year_provided = year is not None
        month_provided = month is not None
        if year_provided != month_provided:
            raise serializers.ValidationError(
                {
                    'year': ['Both year and month are required together.'],
                    'month': ['Both year and month are required together.'],
                }
            )
        return attrs

    def create(self, validated_data):
        raise SubscribeRequiredError(SUBSCRIBE_REQUIRED_ERROR)


class OrderableMonthsQuerySerializer(serializers.Serializer):
    meal_public_id = serializers.UUIDField()


class OrderProgressMixin:
    def _progress(self, obj):
        cache = self.context.setdefault('_order_progress_cache', {})
        if obj.pk not in cache:
            cache[obj.pk] = get_order_progress(obj)
        return cache[obj.pk]

    def get_expected_deliveries(self, obj):
        return self._progress(obj)['expected_deliveries']

    def get_delivered_count(self, obj):
        return self._progress(obj)['delivered_count']

    def get_remaining_count(self, obj):
        return self._progress(obj)['remaining_count']

    def get_active_days_this_month(self, obj):
        return self._progress(obj)['active_days_this_month']


class OrderDeliverySerializer(serializers.ModelSerializer):
    can_meal_off = serializers.SerializerMethodField()
    can_meal_on = serializers.SerializerMethodField()
    meal_off_deadline_at = serializers.SerializerMethodField()

    class Meta:
        model = OrderDelivery
        fields = (
            'public_id',
            'service_date',
            'meal_period',
            'status',
            'skip_source',
            'payment_status',
            'charged_amount',
            'can_meal_off',
            'can_meal_on',
            'meal_off_deadline_at',
            'delivery_label_snapshot',
            'delivery_full_address_snapshot',
            'delivery_area_snapshot',
            'delivery_city_snapshot',
            'delivery_latitude_snapshot',
            'delivery_longitude_snapshot',
            'marked_by',
            'marked_at',
            'note',
            'created_at',
            'updated_at',
        )
        read_only_fields = fields

    def get_can_meal_off(self, obj):
        return can_meal_off(obj)

    def get_can_meal_on(self, obj):
        return can_meal_on(obj)

    def get_meal_off_deadline_at(self, obj):
        try:
            deadline = meal_off_deadline(obj.service_date, obj.meal_period)
        except ValueError:
            return None
        return deadline.isoformat().replace('+00:00', 'Z')


class MealOffRequestSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default='')


class MealOnRequestSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default='')


class MealOffSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = MealOffSettings
        fields = (
            'timezone',
            'lunch_off_time',
            'dinner_off_time',
            'updated_at',
        )
        read_only_fields = ('updated_at',)

    def validate_timezone(self, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise serializers.ValidationError(f'Unknown timezone: {value}') from exc
        return value


class OrderWalletSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderWalletSettings
        fields = (
            'min_wallet_balance_to_order',
            'low_balance_reminder_threshold',
            'meal_stop_threshold',
            'minimum_recharge_amount',
            'guest_meal_box_price',
            'guest_meal_monthly_limit',
            'test_meal_box_price',
            'test_meal_lifetime_quota',
            'max_meal_block_days',
            'updated_at',
        )
        read_only_fields = ('updated_at',)

    def _validate_amount(self, value):
        try:
            amount = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise serializers.ValidationError('Amount must be a valid decimal number.') from exc
        if amount < 0:
            raise serializers.ValidationError('Amount must be greater than or equal to zero.')
        if amount.as_tuple().exponent < -2:
            raise serializers.ValidationError('Amount must have at most 2 decimal places.')
        return amount.quantize(Decimal('0.01'))

    def validate_min_wallet_balance_to_order(self, value):
        return self._validate_amount(value)

    def validate_low_balance_reminder_threshold(self, value):
        return self._validate_amount(value)

    def validate_meal_stop_threshold(self, value):
        return self._validate_amount(value)

    def validate_minimum_recharge_amount(self, value):
        amount = self._validate_amount(value)
        if amount > Decimal('100000.00'):
            raise serializers.ValidationError('Amount must not exceed 100000.00.')
        return amount

    def validate_guest_meal_box_price(self, value):
        return self._validate_amount(value)

    def validate_guest_meal_monthly_limit(self, value):
        try:
            limit = int(value)
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError('Must be a positive integer.') from exc
        if limit < 1:
            raise serializers.ValidationError('Must be a positive integer.')
        return limit

    def validate_test_meal_box_price(self, value):
        return self._validate_amount(value)

    def validate_test_meal_lifetime_quota(self, value):
        try:
            limit = int(value)
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError('Must be a positive integer.') from exc
        if limit < 1:
            raise serializers.ValidationError('Must be a positive integer.')
        return limit

    def validate_max_meal_block_days(self, value):
        try:
            days = int(value)
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError('Must be a positive integer.') from exc
        if days < 1:
            raise serializers.ValidationError('Must be a positive integer.')
        return days

    def validate(self, attrs):
        instance = getattr(self, 'instance', None)
        next_min = attrs.get(
            'min_wallet_balance_to_order',
            getattr(instance, 'min_wallet_balance_to_order', None),
        )
        next_reminder = attrs.get(
            'low_balance_reminder_threshold',
            getattr(instance, 'low_balance_reminder_threshold', None),
        )
        next_stop = attrs.get(
            'meal_stop_threshold',
            getattr(instance, 'meal_stop_threshold', None),
        )
        if next_min is None or next_reminder is None or next_stop is None:
            return attrs
        if not (next_min > next_reminder > next_stop >= 0):
            raise serializers.ValidationError(
                'Thresholds must satisfy: subscription minimum > '
                'low balance reminder > meal stop ≥ 0.'
            )
        return attrs


class OrderListSerializer(OrderProgressMixin, serializers.ModelSerializer):
    order_status_display = serializers.CharField(source='get_order_status_display', read_only=True)
    meal_type_display = serializers.SerializerMethodField()
    meal_public_id = serializers.UUIDField(source='meal.public_id', read_only=True)
    expected_deliveries = serializers.SerializerMethodField()
    delivered_count = serializers.SerializerMethodField()
    remaining_count = serializers.SerializerMethodField()
    active_days_this_month = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            'public_id',
            'meal_public_id',
            'meal_name_snapshot',
            'meal_type_snapshot',
            'meal_type_display',
            'meal_period_snapshot',
            'total_price_snapshot',
            'per_meal_price_snapshot',
            'order_status',
            'order_status_display',
            'order_start_date',
            'order_end_date',
            'service_days_count',
            'order_month',
            'customer_note',
            'expected_deliveries',
            'delivered_count',
            'remaining_count',
            'active_days_this_month',
            'created_at',
            'updated_at',
        )

    def get_meal_type_display(self, obj):
        return dict(MealCategory.MealType.choices).get(obj.meal_type_snapshot, obj.meal_type_snapshot)


class OrderDetailSerializer(OrderListSerializer):
    customer = serializers.PrimaryKeyRelatedField(read_only=True)
    deliveries = OrderDeliverySerializer(many=True, read_only=True)

    class Meta(OrderListSerializer.Meta):
        fields = OrderListSerializer.Meta.fields + ('customer', 'deliveries')


class OrderCancelSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default='')


class AdminOrderListSerializer(OrderProgressMixin, serializers.ModelSerializer):
    order_status_display = serializers.CharField(source='get_order_status_display', read_only=True)
    meal_type_display = serializers.SerializerMethodField()
    meal_public_id = serializers.UUIDField(source='meal.public_id', read_only=True)
    customer_id = serializers.IntegerField(read_only=True)
    customer_email = serializers.EmailField(source='customer.user.email', read_only=True)
    customer_phone = serializers.SerializerMethodField()
    expected_deliveries = serializers.SerializerMethodField()
    delivered_count = serializers.SerializerMethodField()
    remaining_count = serializers.SerializerMethodField()
    active_days_this_month = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            'public_id',
            'customer_id',
            'customer_email',
            'customer_phone',
            'meal',
            'meal_public_id',
            'meal_name_snapshot',
            'meal_type_snapshot',
            'meal_type_display',
            'meal_period_snapshot',
            'total_price_snapshot',
            'per_meal_price_snapshot',
            'order_status',
            'order_status_display',
            'order_start_date',
            'order_end_date',
            'service_days_count',
            'order_month',
            'customer_note',
            'expected_deliveries',
            'delivered_count',
            'remaining_count',
            'active_days_this_month',
            'created_at',
            'updated_at',
        )

    def get_meal_type_display(self, obj):
        return dict(MealCategory.MealType.choices).get(obj.meal_type_snapshot, obj.meal_type_snapshot)

    def get_customer_phone(self, obj):
        if obj.customer_id is None:
            return None
        return format_bd_phone_e164(obj.customer.phone)


class AdminOrderDetailSerializer(AdminOrderListSerializer):
    deliveries = OrderDeliverySerializer(many=True, read_only=True)

    class Meta(AdminOrderListSerializer.Meta):
        fields = AdminOrderListSerializer.Meta.fields + ('deliveries',)


class MarkDeliverySerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            OrderDelivery.DeliveryStatus.DELIVERED,
            OrderDelivery.DeliveryStatus.SKIPPED,
        ]
    )
    note = serializers.CharField(required=False, allow_blank=True, default='')


class TodayBoardDeliverySerializer(serializers.ModelSerializer):
    order_public_id = serializers.SerializerMethodField()
    subscription_public_id = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()
    meal_name_snapshot = serializers.SerializerMethodField()
    meal_type_snapshot = serializers.SerializerMethodField()
    order_status = serializers.SerializerMethodField()
    guest_quantity = serializers.SerializerMethodField()
    meal_quantity = serializers.SerializerMethodField()
    total_meal_quantity = serializers.SerializerMethodField()

    class Meta:
        model = OrderDelivery
        fields = (
            'public_id',
            'order_public_id',
            'subscription_public_id',
            'customer_email',
            'meal_name_snapshot',
            'meal_type_snapshot',
            'order_status',
            'service_date',
            'meal_period',
            'status',
            'skip_source',
            'note',
            'marked_at',
            'delivery_label_snapshot',
            'delivery_full_address_snapshot',
            'delivery_area_snapshot',
            'delivery_city_snapshot',
            'meal_quantity',
            'guest_quantity',
            'total_meal_quantity',
        )
        read_only_fields = fields

    def get_order_public_id(self, obj):
        return str(obj.order.public_id) if obj.order_id else None

    def get_subscription_public_id(self, obj):
        return str(obj.subscription.public_id) if obj.subscription_id else None

    def get_customer_email(self, obj):
        from orders.services.subscription_parent import delivery_customer

        customer = delivery_customer(obj)
        if customer is None:
            return None
        return customer.user.email

    def get_meal_name_snapshot(self, obj):
        from orders.services.subscription_parent import delivery_meal_name

        return delivery_meal_name(obj)

    def get_meal_type_snapshot(self, obj):
        if obj.order_id:
            return obj.order.meal_type_snapshot
        return None

    def get_order_status(self, obj):
        if obj.order_id:
            return obj.order.order_status
        if obj.subscription_id:
            return obj.subscription.status
        return None

    def get_meal_quantity(self, obj):
        # Subscription slots are 1 meal; historical order items may carry quantity.
        if obj.order_id:
            items = list(obj.order.items.all())
            if items and items[0].quantity:
                return int(items[0].quantity)
        return 1

    def get_guest_quantity(self, obj):
        from orders.services.guest_meal import guest_quantity_for_delivery

        return guest_quantity_for_delivery(obj)

    def get_total_meal_quantity(self, obj):
        return self.get_meal_quantity(obj) + self.get_guest_quantity(obj)


class MealDemandPackageSerializer(serializers.Serializer):
    package_public_id = serializers.UUIDField()
    package_name = serializers.CharField()
    total_customers = serializers.IntegerField()
    expected_meal_count = serializers.IntegerField()
    subscription_expected_meal_count = serializers.IntegerField(required=False)
    meal_off_count = serializers.IntegerField()
    customer_meal_off_count = serializers.IntegerField(required=False)
    low_balance_blocked_count = serializers.IntegerField(required=False)
    final_cooking_count = serializers.IntegerField()
    subscription_final_cooking_count = serializers.IntegerField(required=False)
    guest_meal_count = serializers.IntegerField(required=False)


class PackageContributionSerializer(serializers.Serializer):
    package_public_id = serializers.UUIDField()
    package_name = serializers.CharField()
    customer_count = serializers.IntegerField()


class MealDemandPeriodSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    confirmation_status = serializers.ChoiceField(choices=['estimated', 'confirmed'])
    meal_off_deadline_at = serializers.DateTimeField()
    total_customers = serializers.IntegerField()
    expected_meal_count = serializers.IntegerField()
    subscription_expected_meal_count = serializers.IntegerField(required=False)
    meal_off_count = serializers.IntegerField()
    customer_meal_off_count = serializers.IntegerField(required=False)
    low_balance_blocked_count = serializers.IntegerField(required=False)
    final_cooking_count = serializers.IntegerField()
    subscription_final_cooking_count = serializers.IntegerField(required=False)
    guest_meal_count = serializers.IntegerField(required=False)
    remaining_meal_count = serializers.IntegerField()
    packages = MealDemandPackageSerializer(many=True)


class MealStatisticsResponseSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    periods = MealDemandPeriodSerializer(many=True)


class IngredientRequirementSerializer(serializers.Serializer):
    ingredient_public_id = serializers.UUIDField()
    name = serializers.CharField()
    unit = serializers.CharField(allow_null=True)
    quantity = serializers.CharField(allow_null=True)
    kg_per_person = serializers.CharField(allow_null=True)
    quantity_available = serializers.BooleanField()
    customer_count = serializers.IntegerField()
    package_contributions = PackageContributionSerializer(many=True)


class KitchenTodayRequirementSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    confirmation_status = serializers.ChoiceField(choices=['estimated', 'confirmed'])
    expected_meal_count = serializers.IntegerField()
    subscription_expected_meal_count = serializers.IntegerField(
        required=False,
        help_text='Subscription boxes before guest; expected_meal_count stays guest-inclusive.',
    )
    meal_off_count = serializers.IntegerField()
    customer_meal_off_count = serializers.IntegerField(required=False)
    low_balance_blocked_count = serializers.IntegerField(required=False)
    excluded_other_period_count = serializers.IntegerField(
        help_text=(
            'Active subscriptions whose meal_period_snapshot does not include '
            'this slot (diagnostic; does not alter expected/cook counts).'
        ),
    )
    final_cooking_count = serializers.IntegerField(
        help_text='Guest-inclusive meals to prepare (subscription + guest boxes).',
    )
    subscription_final_cooking_count = serializers.IntegerField(
        required=False,
        help_text='Subscription cooking boxes only; do not add onto final_cooking_count.',
    )
    guest_meal_count = serializers.IntegerField(
        required=False,
        help_text='Guest meal boxes in COOKING_STATUSES for this slot.',
    )
    total_customers = serializers.IntegerField()
    packages = MealDemandPackageSerializer(many=True)
    ingredients_incomplete = serializers.BooleanField()
    ingredients = IngredientRequirementSerializer(many=True)


class KitchenOrderDetailsCustomerSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    package_name = serializers.CharField(allow_blank=True)
    address = serializers.CharField(allow_blank=True)
    ingredient_names = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=True,
    )
    menu_items_label = serializers.CharField(allow_blank=True)


class KitchenTodayOrderDetailsSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    count = serializers.IntegerField()
    customers = KitchenOrderDetailsCustomerSerializer(many=True)


class MealDemandHistoryItemSerializer(serializers.ModelSerializer):
    package_public_id = serializers.UUIDField(source='package.public_id', read_only=True)
    package_name = serializers.CharField(source='package.meal_name', read_only=True)

    class Meta:
        model = MealDemandSnapshot
        fields = (
            'service_date',
            'meal_period',
            'package_public_id',
            'package_name',
            'total_customers',
            'expected_meal_count',
            'meal_off_count',
            'final_cooking_count',
            'confirmation_status',
            'ingredient_requirements',
            'captured_at',
            'confirmed_at',
        )


class MealCloseMealOffRowSerializer(serializers.Serializer):
    delivery_public_id = serializers.UUIDField()
    order_public_id = serializers.UUIDField(allow_null=True)
    subscription_public_id = serializers.UUIDField(allow_null=True)
    customer_public_id = serializers.UUIDField(allow_null=True)
    customer_name = serializers.CharField(allow_null=True)
    customer_phone = serializers.CharField(allow_null=True)
    customer_email = serializers.EmailField(allow_null=True)
    package_name = serializers.CharField(allow_null=True, required=False)
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    status = serializers.CharField()
    skip_source = serializers.CharField(allow_null=True)
    note = serializers.CharField(allow_null=True)
    reason = serializers.CharField(allow_null=True, required=False)


class MealCloseMealOffResponseSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'], required=False)
    count = serializers.IntegerField()
    results = MealCloseMealOffRowSerializer(many=True)


class MealCloseLowBalanceRowSerializer(serializers.Serializer):
    customer_public_id = serializers.UUIDField()
    customer_name = serializers.CharField(allow_null=True)
    customer_phone = serializers.CharField(allow_null=True)
    customer_email = serializers.EmailField(allow_null=True)
    package_name = serializers.CharField(allow_null=True, required=False)
    wallet_balance = serializers.CharField()
    meal_stop_threshold = serializers.CharField(required=False)
    meal_service_blocked_low_balance = serializers.BooleanField()
    meal_service_blocked_at = serializers.DateTimeField(allow_null=True)
    meal_status = serializers.CharField(required=False)
    service_date = serializers.DateField(required=False)
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'], required=False)


class MealCloseLowBalanceResponseSerializer(serializers.Serializer):
    service_date = serializers.DateField(required=False)
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'], required=False)
    meal_stop_threshold = serializers.CharField()
    count = serializers.IntegerField()
    results = MealCloseLowBalanceRowSerializer(many=True)


class KitchenExclusionCustomerSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    package_name = serializers.CharField(allow_blank=True, allow_null=True)
    package_public_id = serializers.UUIDField(allow_null=True, required=False)
    customer_public_id = serializers.UUIDField(allow_null=True, required=False)
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    reason = serializers.CharField(required=False)
    skip_source = serializers.CharField(allow_null=True, required=False)
    note = serializers.CharField(allow_null=True, required=False)
    wallet_balance = serializers.CharField(allow_null=True, required=False)
    meal_stop_threshold = serializers.CharField(allow_null=True, required=False)
    meal_status = serializers.CharField(required=False)
    meal_service_blocked_low_balance = serializers.BooleanField(required=False)
    # Low-balance decision metrics (additive; null when not computable).
    meal_block_days = serializers.IntegerField(allow_null=True, required=False)
    total_meals_delivered = serializers.IntegerField(allow_null=True, required=False)
    meals_delivered_this_month = serializers.IntegerField(allow_null=True, required=False)
    subscribed_at = serializers.DateTimeField(allow_null=True, required=False)
    balance_shortfall = serializers.CharField(allow_null=True, required=False)
    meal_service_blocked_at = serializers.DateTimeField(allow_null=True, required=False)


class KitchenTodayExclusionDetailsSerializer(serializers.Serializer):
    service_date = serializers.DateField()
    meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    exclusion_type = serializers.ChoiceField(
        choices=['customer_meal_off', 'low_balance']
    )
    count = serializers.IntegerField()
    customers = KitchenExclusionCustomerSerializer(many=True)
