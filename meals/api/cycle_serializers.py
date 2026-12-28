from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from meals.models import Ingredient, MealCategory, MealCycle, MealCyclePlan, MealCyclePlanLine
from meals.services.cycle_calculations import (
    ingredient_has_resolvable_cost,
    resolved_kg_cost_per_customer,
)


class IngredientSerializer(serializers.ModelSerializer):
    resolved_cost_per_customer = serializers.SerializerMethodField()

    class Meta:
        model = Ingredient
        fields = (
            'id',
            'public_id',
            'name',
            'price_per_kg',
            'customers_per_kg',
            'cost_per_customer',
            'resolved_cost_per_customer',
            'pieces_per_kg',
            'is_active',
            'is_customer_visible',
            'notes',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'public_id', 'resolved_cost_per_customer', 'created_at', 'updated_at')

    @extend_schema_field(
        serializers.CharField(
            allow_null=True,
            help_text=(
                'Kg-derived unit cost (price_per_kg / customers_per_kg). '
                'Null when no complete kg pair. Does not include flat cost_per_customer; '
                'line costing adds both: (resolved + flat) × servings_count.'
            ),
        )
    )
    def get_resolved_cost_per_customer(self, obj):
        kg = resolved_kg_cost_per_customer(obj)
        return str(kg) if kg is not None else None

    def validate_name(self, value):
        return value.strip()

    def validate_pieces_per_kg(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError('Pieces per kg must be greater than 0 when provided.')
        return value

    def validate(self, attrs):
        instance = self.instance
        price = attrs['price_per_kg'] if 'price_per_kg' in attrs else getattr(instance, 'price_per_kg', None)
        customers = (
            attrs['customers_per_kg']
            if 'customers_per_kg' in attrs
            else getattr(instance, 'customers_per_kg', None)
        )
        flat_cost = (
            attrs['cost_per_customer']
            if 'cost_per_customer' in attrs
            else getattr(instance, 'cost_per_customer', None)
        )

        has_price = price is not None
        has_customers = customers is not None
        if has_price != has_customers:
            raise serializers.ValidationError(
                {
                    'price_per_kg': 'Provide both price_per_kg and customers_per_kg, or neither.',
                    'customers_per_kg': 'Provide both price_per_kg and customers_per_kg, or neither.',
                }
            )
        if has_price and price <= Decimal('0'):
            raise serializers.ValidationError({'price_per_kg': 'Price per kg must be greater than 0.'})
        if has_customers and customers <= Decimal('0'):
            raise serializers.ValidationError(
                {'customers_per_kg': 'Customers per kg must be greater than 0.'}
            )
        if flat_cost is not None and flat_cost <= Decimal('0'):
            raise serializers.ValidationError(
                {'cost_per_customer': 'Cost per customer must be greater than 0 when provided.'}
            )
        return attrs


class MealCycleSerializer(serializers.ModelSerializer):
    class Meta:
        model = MealCycle
        fields = (
            'id',
            'public_id',
            'year',
            'month',
            'cycle_days',
            'total_meals',
            'notes',
            'created_at',
            'updated_at',
        )
        read_only_fields = ('id', 'public_id', 'cycle_days', 'total_meals', 'created_at', 'updated_at')

    def validate_year(self, value):
        if value < 2000 or value > 2100:
            raise serializers.ValidationError('Year must be between 2000 and 2100.')
        return value

    def validate_month(self, value):
        if value < 1 or value > 12:
            raise serializers.ValidationError('Month must be between 1 and 12.')
        return value

    def validate(self, attrs):
        year = attrs.get('year') or getattr(self.instance, 'year', None)
        month = attrs.get('month') or getattr(self.instance, 'month', None)
        if year and month:
            qs = MealCycle.objects.filter(year=year, month=month)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'month': 'A meal cycle already exists for this year and month.'}
                )
        return attrs


class MealCategoryBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = MealCategory
        fields = ('id', 'public_id', 'meal_name', 'meal_type', 'meal_period', 'is_active')


class MealCycleBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = MealCycle
        fields = ('id', 'public_id', 'year', 'month', 'cycle_days', 'total_meals')


class MealCyclePlanLineSerializer(serializers.ModelSerializer):
    ingredient_name = serializers.CharField(source='ingredient.name', read_only=True)

    class Meta:
        model = MealCyclePlanLine
        fields = (
            'id',
            'public_id',
            'plan',
            'ingredient',
            'ingredient_name',
            'product_role',
            'servings_count',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'id',
            'public_id',
            'ingredient_name',
            'created_at',
            'updated_at',
        )

    def validate_servings_count(self, value):
        if value is None or value < 0:
            raise serializers.ValidationError('Servings count must be 0 or greater.')
        return value

    def validate_product_role(self, value):
        valid = {choice for choice, _ in MealCyclePlanLine.ProductRole.choices}
        if value not in valid:
            raise serializers.ValidationError(
                f'Invalid product_role. Choose from: {", ".join(sorted(valid))}.'
            )
        return value

    def validate(self, attrs):
        plan = attrs.get('plan') or getattr(self.instance, 'plan', None)
        ingredient = attrs.get('ingredient') or getattr(self.instance, 'ingredient', None)

        if plan is not None and plan.is_finalized:
            raise serializers.ValidationError(
                {'plan': 'Finalized plans cannot be edited. Reopen the plan first.'}
            )
        if ingredient is not None and not ingredient.is_active and self.instance is None:
            raise serializers.ValidationError({'ingredient': 'Ingredient must be active.'})
        if ingredient is not None and not ingredient_has_resolvable_cost(ingredient):
            raise serializers.ValidationError(
                {
                    'ingredient': (
                        f'Ingredient "{ingredient.name}" has no resolvable cost. '
                        'Provide kg pricing (price_per_kg and customers_per_kg) '
                        'or a flat cost_per_customer before using it on a plan.'
                    )
                }
            )
        if plan and ingredient:
            qs = MealCyclePlanLine.objects.filter(plan=plan, ingredient=ingredient)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'ingredient': 'This ingredient is already on the selected plan.'}
                )
        return attrs


class MealCyclePlanLineBulkItemSerializer(serializers.Serializer):
    ingredient = serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects.all())
    servings_count = serializers.IntegerField(min_value=0)
    product_role = serializers.ChoiceField(choices=MealCyclePlanLine.ProductRole.choices)


class MealCyclePlanLineBulkSerializer(serializers.Serializer):
    lines = MealCyclePlanLineBulkItemSerializer(many=True)


class MealCyclePlanSerializer(serializers.ModelSerializer):
    cycle_detail = MealCycleBriefSerializer(source='cycle', read_only=True)
    meal_category_detail = MealCategoryBriefSerializer(source='meal_category', read_only=True)
    lines = MealCyclePlanLineSerializer(many=True, read_only=True)
    meal_public_id = serializers.UUIDField(write_only=True, required=False)

    class Meta:
        model = MealCyclePlan
        fields = (
            'id',
            'public_id',
            'cycle',
            'cycle_detail',
            'meal_category',
            'meal_category_detail',
            'meal_public_id',
            'profit_percent',
            'status',
            'snapshot_product_cost',
            'snapshot_other_cost',
            'snapshot_profit',
            'snapshot_total_cost',
            'snapshot_per_meal_rate',
            'finalized_at',
            'notes',
            'lines',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'id',
            'public_id',
            'cycle_detail',
            'meal_category',
            'meal_category_detail',
            'status',
            'snapshot_product_cost',
            'snapshot_other_cost',
            'snapshot_profit',
            'snapshot_total_cost',
            'snapshot_per_meal_rate',
            'finalized_at',
            'lines',
            'created_at',
            'updated_at',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is None:
            self.fields['meal_public_id'].required = True

    def validate_meal_public_id(self, value):
        try:
            meal = MealCategory.objects.get(public_id=value)
        except MealCategory.DoesNotExist:
            raise serializers.ValidationError('Meal not found.')
        if not meal.is_active:
            raise serializers.ValidationError('This meal package is not available.')
        self.context['resolved_meal_category'] = meal
        return value

    def validate_profit_percent(self, value):
        if value is None or value < 0 or value > 100:
            raise serializers.ValidationError('profit_percent must be between 0 and 100.')
        return value

    def validate(self, attrs):
        attrs.pop('meal_public_id', None)
        if self.instance is None:
            meal_category = self.context.get('resolved_meal_category')
            if meal_category is None:
                raise serializers.ValidationError({'meal_public_id': 'This field is required.'})
            attrs['meal_category'] = meal_category

        cycle = attrs.get('cycle') or getattr(self.instance, 'cycle', None)
        meal_category = attrs.get('meal_category') or getattr(self.instance, 'meal_category', None)

        if self.instance is not None and self.instance.is_finalized:
            editable = set(attrs.keys()) - {'notes'}
            # Allow notes-only patch on finalized; block margin/identity changes
            blocked = editable & {'cycle', 'meal_category', 'profit_percent'}
            if blocked:
                raise serializers.ValidationError(
                    {'status': 'Finalized plans cannot be edited. Reopen the plan first.'}
                )
        if cycle and meal_category:
            qs = MealCyclePlan.objects.filter(cycle=cycle, meal_category=meal_category)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                error_key = 'meal_public_id' if self.instance is None else 'meal_category'
                raise serializers.ValidationError(
                    {error_key: 'A plan already exists for this meal package in the selected cycle.'}
                )
        return attrs


class MealCyclePlanSummaryCycleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    cycle_days = serializers.IntegerField(
        help_text='Calendar days in the cycle month (capacity basis).',
    )
    total_meals = serializers.IntegerField(
        help_text='Kitchen calendar capacity (cycle_days × 2). Not the package finalize target.',
    )


class MealCyclePlanSummaryMealCategorySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    meal_name = serializers.CharField()
    meal_type = serializers.CharField()
    meal_period = serializers.CharField()
    total_price = serializers.CharField(allow_null=True)
    pricing_status = serializers.CharField()


class MealCyclePlanSummaryLineSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    ingredient_id = serializers.IntegerField()
    ingredient_name = serializers.CharField()
    product_role = serializers.CharField()
    servings_count = serializers.IntegerField()
    resolved_cost_per_customer = serializers.CharField(allow_null=True)
    cost_per_customer = serializers.CharField(allow_null=True)
    line_product_cost = serializers.CharField()
    estimated_kg = serializers.CharField(allow_null=True)
    price_per_kg = serializers.CharField(allow_null=True)
    customers_per_kg = serializers.CharField(allow_null=True)


class MealCyclePlanSummarySerializer(serializers.Serializer):
    """OpenAPI / response documentation for build_plan_summary()."""

    plan_id = serializers.IntegerField()
    status = serializers.CharField()
    cycle = MealCyclePlanSummaryCycleSerializer()
    meal_category = MealCyclePlanSummaryMealCategorySerializer()
    profit_percent = serializers.CharField()
    per_meal_operational_cost = serializers.CharField()
    service_days = serializers.IntegerField(
        help_text=(
            'Package service days used for expected_servings '
            '(service_days_for_meal_type × periods_per_day). Distinct from cycle_days.'
        ),
    )
    main_servings_total = serializers.IntegerField()
    main_servings_expected = serializers.IntegerField()
    expected_servings = serializers.IntegerField()
    lines = MealCyclePlanSummaryLineSerializer(many=True)
    product_cost = serializers.CharField()
    other_cost = serializers.CharField()
    profit = serializers.CharField()
    total_cost = serializers.CharField()
    per_meal_rate = serializers.CharField()
    suggested_package_price = serializers.CharField()
    published_meal_total_price = serializers.CharField(allow_null=True)
    published_price_status = serializers.CharField()
    published_price_delta = serializers.CharField(allow_null=True)
    realized_profit_margin_percent = serializers.CharField(allow_null=True)
    finalized_at = serializers.CharField(allow_null=True)
    using_snapshot = serializers.BooleanField()


class MealCyclePlanCostPreviewSerializer(serializers.Serializer):
    ingredient_public_ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
        help_text='Ingredient public_ids selected for one-meal cost preview.',
    )

    def validate_ingredient_public_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError('Duplicate ingredient_public_ids are not allowed.')
        ingredients = list(Ingredient.objects.filter(public_id__in=value))
        found = {ingredient.public_id for ingredient in ingredients}
        missing = [str(item) for item in value if item not in found]
        if missing:
            raise serializers.ValidationError(
                f'Unknown ingredient_public_ids: {", ".join(missing)}.'
            )
        # Preserve request order
        by_id = {ingredient.public_id: ingredient for ingredient in ingredients}
        self.context['resolved_ingredients'] = [by_id[item] for item in value]
        return value
