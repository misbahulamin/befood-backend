from rest_framework import serializers


class MealOrdersDailySummarySerializer(serializers.Serializer):
    date = serializers.CharField(help_text='Business date YYYY-MM-DD used for counts')
    current_meal_period = serializers.ChoiceField(choices=['lunch', 'dinner'])
    test_meal_count = serializers.IntegerField()
    guest_meal_count = serializers.IntegerField()
    meal_period_ends_at = serializers.CharField(
        required=False,
        help_text='ISO timestamp when the returned period selection changes',
    )
    cancelled_orders_excluded = serializers.BooleanField()
