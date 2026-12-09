"""Delivery fee settings, tier validation, and subscriber-count pricing tests."""

from decimal import Decimal

from django.test import TestCase

from wallet.models import DeliveryFeePricingTier, DeliveryFeeSettings
from wallet.services.delivery_fee_settings import (
    DeliveryFeeSettingsError,
    ensure_delivery_fee_defaults,
    get_delivery_fee_settings,
    save_pricing_tier,
    update_delivery_fee_settings,
    validate_active_tier_ranges,
    validate_billing_window,
)
from wallet.services.subscription_delivery_fee import (
    SubscriptionDeliveryFeeError,
    calculate_subscription_delivery_fee,
    find_active_both_tier,
)


class DeliveryFeeSettingsDefaultsTest(TestCase):
    def test_seed_defaults(self):
        settings_obj = ensure_delivery_fee_defaults()
        self.assertEqual(settings_obj.pk, 1)
        self.assertEqual(settings_obj.billing_start_day, 5)
        self.assertEqual(settings_obj.billing_end_day, 15)
        self.assertEqual(settings_obj.min_wallet_balance_for_fee, Decimal('400.00'))
        self.assertEqual(settings_obj.billing_timezone, 'Asia/Dhaka')
        self.assertFalse(settings_obj.automation_enabled)
        self.assertEqual(settings_obj.monthly_lunch_amount, Decimal('200.00'))
        self.assertEqual(settings_obj.per_meal_amount, Decimal('20.00'))

        tiers = list(
            DeliveryFeePricingTier.objects.filter(is_active=True).order_by(
                'sort_order'
            )
        )
        self.assertEqual(len(tiers), 3)
        self.assertEqual(tiers[0].min_subscribers, 1)
        self.assertEqual(tiers[0].max_subscribers, 2)
        self.assertEqual(tiers[0].amount, Decimal('400.00'))
        self.assertEqual(tiers[1].min_subscribers, 3)
        self.assertEqual(tiers[1].max_subscribers, 4)
        self.assertEqual(tiers[1].amount, Decimal('350.00'))
        self.assertEqual(tiers[2].min_subscribers, 5)
        self.assertIsNone(tiers[2].max_subscribers)
        self.assertEqual(tiers[2].amount, Decimal('300.00'))

    def test_load_idempotent(self):
        a = get_delivery_fee_settings()
        b = DeliveryFeeSettings.load()
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(DeliveryFeePricingTier.objects.count(), 3)


class DeliveryFeeSettingsValidationTest(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()

    def test_invalid_billing_window_rejected(self):
        with self.assertRaises(DeliveryFeeSettingsError) as ctx:
            validate_billing_window(15, 5)
        self.assertEqual(ctx.exception.code, 'INVALID_BILLING_WINDOW')

        with self.assertRaises(DeliveryFeeSettingsError):
            update_delivery_fee_settings(billing_start_day=20, billing_end_day=10)

    def test_valid_billing_window_updates(self):
        obj = update_delivery_fee_settings(billing_start_day=1, billing_end_day=10)
        self.assertEqual(obj.billing_start_day, 1)
        self.assertEqual(obj.billing_end_day, 10)

    def test_overlapping_tiers_rejected(self):
        with self.assertRaises(DeliveryFeeSettingsError) as ctx:
            save_pricing_tier(
                min_subscribers=2,
                max_subscribers=3,
                amount=Decimal('375.00'),
                is_active=True,
            )
        self.assertEqual(ctx.exception.code, 'OVERLAPPING_TIERS')

    def test_inactive_overlap_allowed(self):
        tier = save_pricing_tier(
            min_subscribers=2,
            max_subscribers=3,
            amount=Decimal('375.00'),
            is_active=False,
            code='both_sub_inactive',
        )
        self.assertFalse(tier.is_active)

    def test_validate_active_tier_ranges_direct(self):
        tiers = [
            DeliveryFeePricingTier(
                min_subscribers=1, max_subscribers=5, amount=Decimal('400'), is_active=True
            ),
            DeliveryFeePricingTier(
                min_subscribers=5, max_subscribers=None, amount=Decimal('300'), is_active=True
            ),
        ]
        with self.assertRaises(DeliveryFeeSettingsError):
            validate_active_tier_ranges(tiers)


class SubscriberCountPricingTest(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()
        self.settings = get_delivery_fee_settings()

    def test_lunch_dinner_ignore_subscriber_count(self):
        lunch = calculate_subscription_delivery_fee(
            'lunch', 9, settings_obj=self.settings
        )
        dinner = calculate_subscription_delivery_fee(
            'dinner', 1, settings_obj=self.settings
        )
        self.assertEqual(lunch['amount'], Decimal('200.00'))
        self.assertEqual(dinner['amount'], Decimal('200.00'))
        self.assertEqual(lunch['fee_rule_code'], 'monthly_lunch')
        self.assertEqual(dinner['fee_rule_code'], 'monthly_dinner')

    def test_both_tiers_by_subscriber_count(self):
        self.assertEqual(
            calculate_subscription_delivery_fee(
                'both', 1, subscriber_count=1, settings_obj=self.settings
            )['amount'],
            Decimal('400.00'),
        )
        self.assertEqual(
            calculate_subscription_delivery_fee(
                'both', 99, subscriber_count=2, settings_obj=self.settings
            )['amount'],
            Decimal('400.00'),
        )
        self.assertEqual(
            calculate_subscription_delivery_fee(
                'both', 1, subscriber_count=3, settings_obj=self.settings
            )['amount'],
            Decimal('350.00'),
        )
        self.assertEqual(
            calculate_subscription_delivery_fee(
                'both', 1, subscriber_count=4, settings_obj=self.settings
            )['amount'],
            Decimal('350.00'),
        )
        result = calculate_subscription_delivery_fee(
            'both', 1, subscriber_count=5, settings_obj=self.settings
        )
        self.assertEqual(result['amount'], Decimal('300.00'))
        self.assertEqual(result['fee_rule_code'], 'both_sub_5_plus')
        self.assertEqual(result['subscriber_count'], 5)

    def test_both_requires_subscriber_count(self):
        with self.assertRaises(SubscriptionDeliveryFeeError) as ctx:
            calculate_subscription_delivery_fee('both', 1, settings_obj=self.settings)
        self.assertEqual(ctx.exception.code, 'MISSING_SUBSCRIBER_COUNT')

    def test_find_active_both_tier(self):
        self.assertEqual(find_active_both_tier(2).code, 'both_sub_1_2')
        self.assertEqual(find_active_both_tier(3).code, 'both_sub_3_4')
        self.assertEqual(find_active_both_tier(10).code, 'both_sub_5_plus')
        self.assertIsNone(find_active_both_tier(0))

    def test_per_meal_method(self):
        result = calculate_subscription_delivery_fee(
            'both',
            1,
            delivery_fee_method='per_meal',
            settings_obj=self.settings,
        )
        self.assertEqual(result['amount'], Decimal('20.00'))
        self.assertEqual(result['fee_rule_code'], 'per_meal')

    def test_free_delivery(self):
        result = calculate_subscription_delivery_fee(
            'both', 4, is_free_delivery=True, settings_obj=self.settings
        )
        self.assertEqual(result['amount'], Decimal('0.00'))
        self.assertEqual(result['fee_rule_code'], 'free_delivery')
