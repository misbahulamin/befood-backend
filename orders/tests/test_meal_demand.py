from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from meals.models import (
    Ingredient,
    MealCategory,
    MealCycle,
    MealCyclePlan,
    MonthlyMenuSchedule,
    MonthlyMenuSlot,
    MonthlyMenuSlotItem,
)
from orders.models import (
    CustomerSubscription,
    MealDemandSnapshot,
    MealOffSettings,
    Order,
    OrderDelivery,
)
from orders.services.meal_demand import (
    CONFIRMATION_CONFIRMED,
    CONFIRMATION_ESTIMATED,
    KITCHEN_EXCLUSION_ORDERING_KEYS,
    confirmation_status,
    get_demand,
    get_ingredient_requirements,
    parse_kitchen_exclusion_sort,
    resolve_default_kitchen_slot,
    sort_kitchen_exclusion_customers,
    upsert_demand_snapshots_for_slot,
)
from user_management.models import AdminProfile, CustomerProfile
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


class MealDemandHelperTests(SimpleTestCase):
    def setUp(self):
        self.settings_obj = MealOffSettings(
            timezone='Asia/Dhaka',
            lunch_off_time=time(0, 0),
            dinner_off_time=time(16, 0),
        )

    def test_parse_kitchen_exclusion_sort_allowlist_and_defaults(self):
        self.assertEqual(parse_kitchen_exclusion_sort(None, None), (None, None))
        self.assertEqual(parse_kitchen_exclusion_sort('', None), (None, None))
        self.assertEqual(
            parse_kitchen_exclusion_sort('balance', 'desc'),
            ('balance', 'desc'),
        )
        with self.assertRaises(ValueError):
            parse_kitchen_exclusion_sort('balance', None)
        with self.assertRaises(ValueError):
            parse_kitchen_exclusion_sort('wallet_balance', 'asc')
        with self.assertRaises(ValueError):
            parse_kitchen_exclusion_sort('balance', 'up')
        self.assertEqual(
            KITCHEN_EXCLUSION_ORDERING_KEYS,
            {
                'name',
                'phone',
                'package',
                'balance',
                'meal_block_days',
                'total_meals',
                'this_month',
                'subscribed',
            },
        )

    def test_sort_kitchen_exclusion_customers_typed_balance_and_nulls(self):
        rows = [
            {'name': 'B', 'phone': '2', 'wallet_balance': '100.00', 'subscribed_at': None},
            {'name': 'A', 'phone': '1', 'wallet_balance': '9.00', 'subscribed_at': '2026-01-02T00:00:00+06:00'},
            {'name': 'C', 'phone': '3', 'wallet_balance': None, 'subscribed_at': '2026-01-01T00:00:00+06:00'},
        ]
        by_balance_asc = sort_kitchen_exclusion_customers(
            rows, ordering='balance', direction='asc'
        )
        self.assertEqual(
            [row['wallet_balance'] for row in by_balance_asc],
            ['9.00', '100.00', None],
        )
        by_balance_desc = sort_kitchen_exclusion_customers(
            rows, ordering='balance', direction='desc'
        )
        self.assertEqual(
            [row['wallet_balance'] for row in by_balance_desc],
            ['100.00', '9.00', None],
        )
        by_subscribed_desc = sort_kitchen_exclusion_customers(
            rows, ordering='subscribed', direction='desc'
        )
        self.assertEqual(
            [row['name'] for row in by_subscribed_desc],
            ['A', 'C', 'B'],
        )
        default_order = sort_kitchen_exclusion_customers(rows)
        self.assertEqual([row['name'] for row in default_order], ['A', 'B', 'C'])

    def test_confirmation_estimated_before_dinner_deadline(self):
        now = datetime(2026, 8, 5, 15, 59, tzinfo=ZoneInfo('Asia/Dhaka'))
        self.assertEqual(
            confirmation_status(date(2026, 8, 5), 'dinner', now=now, settings_obj=self.settings_obj),
            CONFIRMATION_ESTIMATED,
        )

    def test_confirmation_confirmed_after_dinner_deadline(self):
        now = datetime(2026, 8, 5, 16, 0, 1, tzinfo=ZoneInfo('Asia/Dhaka'))
        self.assertEqual(
            confirmation_status(date(2026, 8, 5), 'dinner', now=now, settings_obj=self.settings_obj),
            CONFIRMATION_CONFIRMED,
        )

    def test_default_kitchen_slot_morning_lunch(self):
        now = datetime(2026, 8, 5, 10, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        service_date, period = resolve_default_kitchen_slot(now, settings_obj=self.settings_obj)
        self.assertEqual(service_date, date(2026, 8, 5))
        self.assertEqual(period, 'lunch')

    def test_default_kitchen_slot_afternoon_dinner(self):
        now = datetime(2026, 8, 5, 16, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        service_date, period = resolve_default_kitchen_slot(now, settings_obj=self.settings_obj)
        self.assertEqual(service_date, date(2026, 8, 5))
        self.assertEqual(period, 'dinner')


@override_settings(MEDIA_ROOT='test_media', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class MealDemandServiceTestCase(TestCase):
    def setUp(self):
        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.settings_obj = MealOffSettings.load()
        self.settings_obj.timezone = 'Asia/Dhaka'
        self.settings_obj.lunch_off_time = time(0, 0)
        self.settings_obj.dinner_off_time = time(16, 0)
        self.settings_obj.save()

        self.premium = MealCategory.objects.create(
            meal_name='Premium Package',
            total_price=Decimal('4000.00'),
            meal_thumbnail=make_test_image('premium-demand.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
        )
        self.regular = MealCategory.objects.create(
            meal_name='Regular Package',
            total_price=Decimal('3000.00'),
            meal_thumbnail=make_test_image('regular-demand.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
        )

        self.rice = Ingredient.objects.create(
            name='Rice Demand',
            price_per_kg=Decimal('80.00'),
            customers_per_kg=Decimal('5.00'),  # 0.2 kg per person
            is_active=True,
        )
        self.spice = Ingredient.objects.create(
            name='Spice Demand',
            cost_per_customer=Decimal('2.00'),
            is_active=True,
        )

        self.service_date = date(2026, 8, 5)
        self._seed_orders_and_menu()

    def _make_customer(self, suffix: str) -> CustomerProfile:
        user = User.objects.create_user(
            username=f'demand_{suffix}',
            email=f'demand_{suffix}@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        user.groups.add(self.customer_group)
        return CustomerProfile.objects.create(
            user=user,
            phone=f'{1000000000 + (abs(hash(suffix)) % 900000000):d}'[:10],
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )

    def _create_order_with_dinner(self, customer, meal, *, skipped=False, cancelled=False):
        order = Order.objects.create(
            customer=customer,
            meal=meal,
            meal_name_snapshot=meal.meal_name,
            meal_type_snapshot=meal.meal_type,
            meal_period_snapshot=meal.meal_period,
            total_price_snapshot=meal.total_price,
            per_meal_price_snapshot=Decimal('100.00'),
            order_status=(
                Order.OrderStatus.CANCELLED if cancelled else Order.OrderStatus.ACTIVE
            ),
            order_start_date=self.service_date,
            order_end_date=self.service_date,
            service_days_count=1,
            order_month='2026-08',
        )
        OrderDelivery.objects.create(
            order=order,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
            status=(
                OrderDelivery.DeliveryStatus.SKIPPED
                if skipped
                else OrderDelivery.DeliveryStatus.SCHEDULED
            ),
            skip_source=OrderDelivery.SkipSource.CUSTOMER if skipped else None,
        )
        return order

    def _seed_orders_and_menu(self):
        # Premium: 3 expected, 1 off → final 2
        for i in range(3):
            self._create_order_with_dinner(
                self._make_customer(f'p{i}'),
                self.premium,
                skipped=(i == 0),
            )
        # Regular: 2 expected, 0 off → final 2
        for i in range(2):
            self._create_order_with_dinner(self._make_customer(f'r{i}'), self.regular)
        # Cancelled order must be ignored
        self._create_order_with_dinner(
            self._make_customer('cx'),
            self.premium,
            cancelled=True,
        )

        cycle = MealCycle.objects.create(year=2026, month=8)
        for meal in (self.premium, self.regular):
            plan = MealCyclePlan.objects.create(
                cycle=cycle,
                meal_category=meal,
                status=MealCyclePlan.Status.FINALIZED,
            )
            schedule = MonthlyMenuSchedule.objects.create(
                plan=plan,
                status=MonthlyMenuSchedule.Status.PUBLISHED,
                published_at=timezone.now(),
            )
            slot = MonthlyMenuSlot.objects.create(
                schedule=schedule,
                service_date=self.service_date,
                meal_period=MonthlyMenuSlot.MealPeriod.DINNER,
            )
            MonthlyMenuSlotItem.objects.create(slot=slot, ingredient=self.rice)
            MonthlyMenuSlotItem.objects.create(slot=slot, ingredient=self.spice)

    def test_get_demand_counts_and_package_isolation(self):
        demand = get_demand(
            self.service_date,
            'dinner',
            settings_obj=self.settings_obj,
        )
        self.assertEqual(demand.expected_meal_count, 5)
        self.assertEqual(demand.meal_off_count, 1)
        self.assertEqual(demand.final_cooking_count, 4)
        by_name = {row.package_name: row for row in demand.packages}
        self.assertEqual(by_name['Premium Package'].expected_meal_count, 3)
        self.assertEqual(by_name['Premium Package'].meal_off_count, 1)
        self.assertEqual(by_name['Premium Package'].final_cooking_count, 2)
        self.assertEqual(by_name['Regular Package'].final_cooking_count, 2)

    def test_package_filter(self):
        demand = get_demand(
            self.service_date,
            'dinner',
            package_public_id=self.premium.public_id,
            settings_obj=self.settings_obj,
        )
        self.assertEqual(demand.expected_meal_count, 3)
        self.assertEqual(len(demand.packages), 1)

    def test_ingredient_scaling_and_flat_only(self):
        demand = get_demand(self.service_date, 'dinner', settings_obj=self.settings_obj)
        ingredients, incomplete = get_ingredient_requirements(demand)
        self.assertFalse(incomplete)
        by_name = {row.name: row for row in ingredients}
        self.assertTrue(by_name['Rice Demand'].quantity_available)
        # 0.2 kg × 4 people (2 premium + 2 regular final)
        self.assertEqual(by_name['Rice Demand'].quantity, Decimal('0.800000'))
        self.assertEqual(by_name['Rice Demand'].kg_per_person, Decimal('0.200000'))
        self.assertEqual(by_name['Rice Demand'].customer_count, 4)
        self.assertEqual(len(by_name['Rice Demand'].package_contributions), 2)
        self.assertFalse(by_name['Spice Demand'].quantity_available)
        self.assertIsNone(by_name['Spice Demand'].quantity)
        self.assertEqual(by_name['Spice Demand'].customer_count, 4)

    def test_item_wise_contributions_shared_and_exclusive(self):
        """Student-style vs Regular-style menus: shared Dal/Rice, exclusive Vegetable/Fish."""
        dal = Ingredient.objects.create(
            name='Dal Shared',
            price_per_kg=Decimal('100.00'),
            customers_per_kg=Decimal('10.00'),
            is_active=True,
        )
        vegetable = Ingredient.objects.create(
            name='Vegetable Only',
            price_per_kg=Decimal('60.00'),
            customers_per_kg=Decimal('5.00'),
            is_active=True,
        )
        fish = Ingredient.objects.create(
            name='Fish Only',
            price_per_kg=Decimal('400.00'),
            customers_per_kg=Decimal('2.00'),
            is_active=True,
        )
        MonthlyMenuSlotItem.objects.filter(slot__service_date=self.service_date).delete()
        premium_slot = MonthlyMenuSlot.objects.get(
            schedule__plan__meal_category=self.premium,
            service_date=self.service_date,
        )
        regular_slot = MonthlyMenuSlot.objects.get(
            schedule__plan__meal_category=self.regular,
            service_date=self.service_date,
        )
        for ingredient in (dal, vegetable, self.rice):
            MonthlyMenuSlotItem.objects.create(slot=premium_slot, ingredient=ingredient)
        for ingredient in (dal, fish, self.rice):
            MonthlyMenuSlotItem.objects.create(slot=regular_slot, ingredient=ingredient)

        demand = get_demand(self.service_date, 'dinner', settings_obj=self.settings_obj)
        ingredients, incomplete = get_ingredient_requirements(demand)
        self.assertFalse(incomplete)
        by_name = {row.name: row for row in ingredients}

        self.assertEqual(by_name['Dal Shared'].customer_count, 4)
        dal_by_pkg = {
            c.package_name: c.customer_count
            for c in by_name['Dal Shared'].package_contributions
        }
        self.assertEqual(dal_by_pkg['Premium Package'], 2)
        self.assertEqual(dal_by_pkg['Regular Package'], 2)

        self.assertEqual(by_name['Rice Demand'].customer_count, 4)
        self.assertEqual(by_name['Vegetable Only'].customer_count, 2)
        self.assertEqual(len(by_name['Vegetable Only'].package_contributions), 1)
        self.assertEqual(
            by_name['Vegetable Only'].package_contributions[0].package_name,
            'Premium Package',
        )
        self.assertEqual(by_name['Fish Only'].customer_count, 2)
        self.assertEqual(
            by_name['Fish Only'].package_contributions[0].package_name,
            'Regular Package',
        )
        # 0.1 kg × 4 for Dal
        self.assertEqual(by_name['Dal Shared'].quantity, Decimal('0.400000'))

    def test_build_kitchen_requirement_packages_and_filter(self):
        from orders.services.meal_demand import build_kitchen_requirement

        payload = build_kitchen_requirement(
            self.service_date,
            'dinner',
            settings_obj=self.settings_obj,
        )
        self.assertEqual(len(payload['packages']), 2)
        self.assertEqual(payload['final_cooking_count'], 4)
        self.assertIn('excluded_other_period_count', payload)
        self.assertGreaterEqual(payload['excluded_other_period_count'], 0)
        rice = next(i for i in payload['ingredients'] if i['name'] == 'Rice Demand')
        self.assertEqual(rice['customer_count'], 4)
        self.assertEqual(len(rice['package_contributions']), 2)
        self.assertIn('quantity_available', rice)

        filtered = build_kitchen_requirement(
            self.service_date,
            'dinner',
            package_public_id=self.premium.public_id,
            settings_obj=self.settings_obj,
        )
        self.assertEqual(len(filtered['packages']), 1)
        self.assertEqual(filtered['packages'][0]['package_name'], 'Premium Package')
        self.assertEqual(filtered['final_cooking_count'], 2)
        rice_f = next(i for i in filtered['ingredients'] if i['name'] == 'Rice Demand')
        self.assertEqual(rice_f['customer_count'], 2)
        self.assertEqual(len(rice_f['package_contributions']), 1)

    def test_freeze_ingredients_omits_contributions(self):
        demand = get_demand(self.service_date, 'dinner', settings_obj=self.settings_obj)
        ingredients, _ = get_ingredient_requirements(demand)
        from orders.services.meal_demand import _freeze_ingredients

        frozen = _freeze_ingredients(ingredients)
        self.assertTrue(frozen)
        self.assertNotIn('customer_count', frozen[0])
        self.assertNotIn('package_contributions', frozen[0])
        self.assertIn('quantity_available', frozen[0])

    def test_missing_menu_marks_incomplete(self):
        MonthlyMenuSlot.objects.filter(service_date=self.service_date).delete()
        demand = get_demand(self.service_date, 'dinner', settings_obj=self.settings_obj)
        ingredients, incomplete = get_ingredient_requirements(demand)
        self.assertTrue(incomplete)
        self.assertEqual(ingredients, [])

    def test_upsert_snapshot_idempotent_and_frozen(self):
        # After dinner cut-off (16:00) so confirmation_status is confirmed
        now = datetime(2026, 8, 5, 16, 1, tzinfo=ZoneInfo('Asia/Dhaka'))
        first = upsert_demand_snapshots_for_slot(
            self.service_date, 'dinner', now=now, settings_obj=self.settings_obj
        )
        self.assertEqual(len(first), 2)
        rice_qty = first[0].ingredient_requirements
        self.rice.customers_per_kg = Decimal('10.00')
        self.rice.save(update_fields=['customers_per_kg'])
        second = upsert_demand_snapshots_for_slot(
            self.service_date, 'dinner', now=now, settings_obj=self.settings_obj
        )
        self.assertEqual(MealDemandSnapshot.objects.count(), 2)
        # Live recompute would change rice qty, but we re-freeze from live on upsert;
        # history API still returns DB rows. Verify row count stable:
        self.assertEqual(len(second), 2)
        # After yield change, upsert refreshes frozen payload from live math:
        refreshed = MealDemandSnapshot.objects.get(package=self.premium)
        self.assertNotEqual(refreshed.ingredient_requirements, rice_qty)

    def test_low_balance_blocked_meal_on_counted_separately_from_cooking(self):
        from orders.services.meal_demand import build_kitchen_requirement

        blocked = self._make_customer('blocked_on')
        blocked.meal_service_blocked_low_balance = True
        blocked.save(update_fields=['meal_service_blocked_low_balance'])
        self._create_order_with_dinner(blocked, self.premium, skipped=False)

        demand = get_demand(
            self.service_date,
            'dinner',
            settings_obj=self.settings_obj,
        )
        # Seed baseline: 5 expected, 1 off, 4 final — blocked meal-on adds to expected + LB.
        self.assertEqual(demand.expected_meal_count, 6)
        self.assertEqual(demand.meal_off_count, 1)
        self.assertEqual(demand.low_balance_blocked_count, 1)
        self.assertEqual(demand.final_cooking_count, 4)
        self.assertEqual(
            demand.expected_meal_count,
            demand.final_cooking_count
            + demand.meal_off_count
            + demand.low_balance_blocked_count,
        )

        payload = build_kitchen_requirement(
            self.service_date,
            'dinner',
            settings_obj=self.settings_obj,
        )
        self.assertEqual(payload['final_cooking_count'], 4)
        self.assertEqual(payload['customer_meal_off_count'], 1)
        self.assertEqual(payload['low_balance_blocked_count'], 1)
        rice = next(i for i in payload['ingredients'] if i['name'] == 'Rice Demand')
        self.assertEqual(rice['customer_count'], 4)
        self.assertEqual(rice['quantity'], '0.800000')

    def test_low_balance_blocked_skipped_counts_as_low_balance_only(self):
        blocked = self._make_customer('blocked_off')
        blocked.meal_service_blocked_low_balance = True
        blocked.save(update_fields=['meal_service_blocked_low_balance'])
        self._create_order_with_dinner(blocked, self.premium, skipped=True)

        demand = get_demand(
            self.service_date,
            'dinner',
            settings_obj=self.settings_obj,
        )
        # Blocked+skipped must not inflate customer meal-off; only low-balance bucket.
        self.assertEqual(demand.expected_meal_count, 6)
        self.assertEqual(demand.meal_off_count, 1)
        self.assertEqual(demand.low_balance_blocked_count, 1)
        self.assertEqual(demand.final_cooking_count, 4)

    def test_build_kitchen_order_details_excludes_low_balance_blocked(self):
        from orders.services.meal_demand import build_kitchen_order_details

        blocked = self._make_customer('blocked_list')
        blocked.user.first_name = 'Blocked'
        blocked.user.last_name = 'Customer'
        blocked.user.save(update_fields=['first_name', 'last_name'])
        blocked.meal_service_blocked_low_balance = True
        blocked.save(update_fields=['meal_service_blocked_low_balance'])
        self._create_order_with_dinner(blocked, self.regular, skipped=False)

        unblocked = self._make_customer('ok_list')
        unblocked.user.first_name = 'Ok'
        unblocked.user.last_name = 'Customer'
        unblocked.user.save(update_fields=['first_name', 'last_name'])
        self._create_order_with_dinner(unblocked, self.regular, skipped=False)

        payload = build_kitchen_order_details(self.service_date, 'dinner')
        names = {row['name'] for row in payload['customers']}
        self.assertNotIn('Blocked Customer', names)
        self.assertIn('Ok Customer', names)
        # Seed: 4 non-skipped unblocked finals + 1 new unblocked = 5 listed
        self.assertEqual(payload['count'], 5)
        self.assertEqual(len(payload['customers']), payload['count'])

    def test_build_kitchen_exclusion_details_split_cohorts(self):
        from orders.services.meal_demand import build_kitchen_exclusion_details

        blocked = self._make_customer('blocked_excl')
        blocked.user.first_name = 'Wallet'
        blocked.user.last_name = 'Blocked'
        blocked.user.save(update_fields=['first_name', 'last_name'])
        blocked.meal_service_blocked_low_balance = True
        blocked.save(update_fields=['meal_service_blocked_low_balance'])
        self._create_order_with_dinner(blocked, self.premium, skipped=False)

        meal_off = build_kitchen_exclusion_details(
            self.service_date,
            'dinner',
            'customer_meal_off',
        )
        self.assertEqual(meal_off['count'], 1)
        self.assertEqual(len(meal_off['customers']), 1)
        meal_off_row = meal_off['customers'][0]
        self.assertIn('reason', meal_off_row)
        # Meal-off payload shape stays lean (no low-balance-only decision fields).
        self.assertNotIn('meal_block_days', meal_off_row)
        self.assertNotIn('total_meals_delivered', meal_off_row)
        self.assertNotIn('meals_delivered_this_month', meal_off_row)
        self.assertNotIn('subscribed_at', meal_off_row)

        low_balance = build_kitchen_exclusion_details(
            self.service_date,
            'dinner',
            'low_balance',
        )
        names = {row['name'] for row in low_balance['customers']}
        self.assertIn('Wallet Blocked', names)
        self.assertEqual(low_balance['count'], 1)

    def test_build_kitchen_exclusion_details_low_balance_decision_fields(self):
        from orders.services.meal_demand import build_kitchen_exclusion_details

        blocked = self._make_customer('blocked_metrics')
        blocked.user.first_name = 'Metrics'
        blocked.user.last_name = 'Blocked'
        blocked.user.save(update_fields=['first_name', 'last_name'])
        blocked_at = timezone.make_aware(
            datetime.combine(self.service_date - timedelta(days=3), time(10, 0)),
            timezone=ZoneInfo('Asia/Dhaka'),
        )
        blocked.meal_service_blocked_low_balance = True
        blocked.meal_service_blocked_at = blocked_at
        blocked.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
            ]
        )
        credit_wallet(get_or_create_wallet(blocked), Decimal('50.00'))
        CustomerSubscription.objects.create(
            customer=blocked,
            meal=self.premium,
            meal_name_snapshot=self.premium.meal_name,
            meal_period_snapshot=MealCategory.MealPeriod.BOTH,
            quantity=1,
            status=CustomerSubscription.Status.ACTIVE,
            started_on=self.service_date - timedelta(days=40),
        )
        # One August order: 2 prior DELIVERED + service_date dinner SCHEDULED (blocked).
        august_order = Order.objects.create(
            customer=blocked,
            meal=self.premium,
            meal_name_snapshot=self.premium.meal_name,
            meal_type_snapshot=self.premium.meal_type,
            meal_period_snapshot=self.premium.meal_period,
            total_price_snapshot=self.premium.total_price,
            per_meal_price_snapshot=Decimal('100.00'),
            order_status=Order.OrderStatus.ACTIVE,
            order_start_date=self.service_date - timedelta(days=5),
            order_end_date=self.service_date,
            service_days_count=3,
            order_month='2026-08',
        )
        for offset, period in (
            (3, OrderDelivery.MealPeriod.LUNCH),
            (1, OrderDelivery.MealPeriod.DINNER),
        ):
            OrderDelivery.objects.create(
                order=august_order,
                service_date=self.service_date - timedelta(days=offset),
                meal_period=period,
                status=OrderDelivery.DeliveryStatus.DELIVERED,
            )
        OrderDelivery.objects.create(
            order=august_order,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )
        # Outside current month — must not count in meals_delivered_this_month.
        old_order = Order.objects.create(
            customer=blocked,
            meal=self.premium,
            meal_name_snapshot=self.premium.meal_name,
            meal_type_snapshot=self.premium.meal_type,
            meal_period_snapshot=self.premium.meal_period,
            total_price_snapshot=self.premium.total_price,
            per_meal_price_snapshot=Decimal('100.00'),
            order_status=Order.OrderStatus.COMPLETED,
            order_start_date=date(2026, 7, 1),
            order_end_date=date(2026, 7, 1),
            service_days_count=1,
            order_month='2026-07',
        )
        OrderDelivery.objects.create(
            order=old_order,
            service_date=date(2026, 7, 1),
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.DELIVERED,
        )

        payload = build_kitchen_exclusion_details(
            self.service_date,
            'dinner',
            'low_balance',
        )
        row = next(r for r in payload['customers'] if r['name'] == 'Metrics Blocked')
        self.assertEqual(row['meal_block_days'], 4)  # Aug 2..Aug 5 inclusive
        self.assertEqual(row['total_meals_delivered'], 3)
        self.assertEqual(row['meals_delivered_this_month'], 2)
        self.assertIsNotNone(row['subscribed_at'])
        self.assertIsNotNone(row['meal_service_blocked_at'])
        self.assertIsNotNone(row['balance_shortfall'])

    def test_build_kitchen_exclusion_details_balance_sort_numeric(self):
        from orders.services.meal_demand import build_kitchen_exclusion_details

        low = self._make_customer('sort_bal_low')
        low.user.first_name = 'Nine'
        low.user.last_name = 'Taka'
        low.user.save(update_fields=['first_name', 'last_name'])
        low.meal_service_blocked_low_balance = True
        low.save(update_fields=['meal_service_blocked_low_balance'])
        credit_wallet(get_or_create_wallet(low), Decimal('9.00'))
        self._create_order_with_dinner(low, self.premium, skipped=False)

        high = self._make_customer('sort_bal_high')
        high.user.first_name = 'Hundred'
        high.user.last_name = 'Taka'
        high.user.save(update_fields=['first_name', 'last_name'])
        high.meal_service_blocked_low_balance = True
        high.save(update_fields=['meal_service_blocked_low_balance'])
        credit_wallet(get_or_create_wallet(high), Decimal('100.00'))
        self._create_order_with_dinner(high, self.premium, skipped=False)

        asc = build_kitchen_exclusion_details(
            self.service_date,
            'dinner',
            'low_balance',
            ordering='balance',
            direction='asc',
        )
        balances = [
            row['wallet_balance']
            for row in asc['customers']
            if row['name'] in {'Nine Taka', 'Hundred Taka'}
        ]
        self.assertEqual(balances, ['9.00', '100.00'])

        default = build_kitchen_exclusion_details(
            self.service_date,
            'dinner',
            'low_balance',
        )
        default_names = [row['name'] for row in default['customers']]
        self.assertLess(
            default_names.index('Hundred Taka'),
            default_names.index('Nine Taka'),
        )


@override_settings(MEDIA_ROOT='test_media', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class MealDemandAPITestCase(APITestCase):
    def setUp(self):
        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.admin_group, _ = Group.objects.get_or_create(name='ADMIN')

        self.admin_user = User.objects.create_user(
            username='demand_admin',
            email='demand_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(self.admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_token = Token.objects.create(user=self.admin_user)

        self.customer_user = User.objects.create_user(
            username='demand_customer',
            email='demand_customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user.groups.add(self.customer_group)
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1711999888',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.customer_token = Token.objects.create(user=self.customer_user)

        self.meal = MealCategory.objects.create(
            meal_name='Demand Meal',
            total_price=Decimal('3000.00'),
            meal_thumbnail=make_test_image('api-demand.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
        )
        self.service_date = date(2026, 8, 5)
        order = Order.objects.create(
            customer=self.customer_profile,
            meal=self.meal,
            meal_name_snapshot=self.meal.meal_name,
            meal_type_snapshot=self.meal.meal_type,
            meal_period_snapshot=self.meal.meal_period,
            total_price_snapshot=self.meal.total_price,
            per_meal_price_snapshot=Decimal('100.00'),
            order_status=Order.OrderStatus.ACTIVE,
            order_start_date=self.service_date,
            order_end_date=self.service_date,
            service_days_count=1,
            order_month='2026-08',
        )
        OrderDelivery.objects.create(
            order=order,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )
        OrderDelivery.objects.create(
            order=order,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
            status=OrderDelivery.DeliveryStatus.SKIPPED,
            skip_source=OrderDelivery.SkipSource.CUSTOMER,
        )
        MealOffSettings.load()

        self.stats_url = reverse('orders:meal-statistics')
        self.kitchen_url = reverse('orders:kitchen-today-meal-requirement')
        self.order_details_url = reverse('orders:kitchen-today-order-details')
        self.exclusion_url = reverse('orders:kitchen-today-exclusion-details')
        self.history_url = reverse('orders:meal-history')

        self.customer_user.first_name = 'Towaha'
        self.customer_user.last_name = ''
        self.customer_user.save(update_fields=['first_name', 'last_name'])
        lunch = OrderDelivery.objects.get(
            order__customer=self.customer_profile,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
        )
        lunch.delivery_full_address_snapshot = 'Chittagong, Chawkbazar'
        lunch.save(update_fields=['delivery_full_address_snapshot'])

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_statistics_admin_success_both_periods(self):
        self._auth(self.admin_token)
        response = self.client.get(self.stats_url, {'service_date': '2026-08-05'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['periods']), 2)
        by_period = {p['meal_period']: p for p in response.data['periods']}
        self.assertEqual(by_period['lunch']['expected_meal_count'], 1)
        self.assertEqual(by_period['lunch']['final_cooking_count'], 1)
        self.assertEqual(by_period['dinner']['meal_off_count'], 1)
        self.assertEqual(by_period['dinner']['final_cooking_count'], 0)

    def test_statistics_period_filter(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.stats_url,
            {'service_date': '2026-08-05', 'meal_period': 'dinner'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['periods']), 1)
        self.assertEqual(response.data['periods'][0]['meal_period'], 'dinner')

    def test_statistics_customer_denied(self):
        self._auth(self.customer_token)
        response = self.client.get(self.stats_url, {'service_date': '2026-08-05'})
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    @patch('orders.services.meal_demand.meal_off_business_now')
    def test_kitchen_default_morning_lunch(self, mock_now):
        mock_now.return_value = datetime(2026, 8, 5, 10, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        self._auth(self.admin_token)
        response = self.client.get(self.kitchen_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['service_date'], '2026-08-05')
        self.assertEqual(response.data['meal_period'], 'lunch')
        self.assertEqual(response.data['final_cooking_count'], 1)
        self.assertIn('ingredients', response.data)
        self.assertIn('packages', response.data)

    @patch('orders.services.meal_demand.meal_off_business_now')
    def test_kitchen_default_afternoon_dinner(self, mock_now):
        # Default dinner_off_time is 16:00 → at/after that clock, kitchen defaults to dinner
        mock_now.return_value = datetime(2026, 8, 5, 16, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        self._auth(self.admin_token)
        response = self.client.get(self.kitchen_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['meal_period'], 'dinner')
        self.assertEqual(response.data['final_cooking_count'], 0)

    def test_kitchen_explicit_override(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.kitchen_url,
            {'service_date': '2026-08-05', 'meal_period': 'lunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['meal_period'], 'lunch')
        self.assertIn('packages', response.data)
        self.assertEqual(len(response.data['packages']), 1)
        self.assertEqual(response.data['packages'][0]['final_cooking_count'], 1)

    def test_kitchen_package_filter(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.kitchen_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'lunch',
                'package_public_id': str(self.meal.public_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['packages']), 1)
        self.assertEqual(
            str(response.data['packages'][0]['package_public_id']),
            str(self.meal.public_id),
        )

    def test_kitchen_package_filter_not_found(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.kitchen_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'lunch',
                'package_public_id': '00000000-0000-0000-0000-000000000099',
            },
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_kitchen_invalid_meal_period(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.kitchen_url,
            {'service_date': '2026-08-05', 'meal_period': 'brunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_kitchen_invalid_service_date(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.kitchen_url,
            {'service_date': '08-05-2026', 'meal_period': 'lunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_exclusion_details_invalid_ordering_returns_400(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.exclusion_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'dinner',
                'exclusion_type': 'low_balance',
                'ordering': 'wallet_balance; DROP TABLE',
                'direction': 'asc',
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ordering', str(response.data.get('detail', '')).lower())

    def test_exclusion_details_valid_sort_params_ok(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.exclusion_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'dinner',
                'exclusion_type': 'customer_meal_off',
                'ordering': 'name',
                'direction': 'asc',
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('customers', response.data)

    def test_kitchen_customer_denied(self):
        self._auth(self.customer_token)
        response = self.client.get(self.kitchen_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    @patch('orders.services.meal_demand.meal_off_business_now')
    def test_order_details_default_morning_lunch(self, mock_now):
        mock_now.return_value = datetime(2026, 8, 5, 10, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        self._auth(self.admin_token)
        response = self.client.get(self.order_details_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['service_date'], '2026-08-05')
        self.assertEqual(response.data['meal_period'], 'lunch')
        self.assertEqual(response.data['count'], 1)
        row = response.data['customers'][0]
        self.assertEqual(row['name'], 'Towaha')
        self.assertEqual(row['phone'], '+8801711999888')
        self.assertEqual(row['package_name'], 'Demand Meal')
        self.assertEqual(row['address'], 'Chittagong, Chawkbazar')
        # No published lunch menu seeded in setUp → empty menu fields
        self.assertEqual(row['ingredient_names'], [])
        self.assertEqual(row['menu_items_label'], '')

    def _seed_published_lunch_menu(self, *ingredient_names: str):
        ingredients = []
        for name in ingredient_names:
            ingredients.append(
                Ingredient.objects.create(
                    name=name,
                    price_per_kg=Decimal('100.00'),
                    customers_per_kg=Decimal('5.00'),
                    is_active=True,
                )
            )
        cycle = MealCycle.objects.create(year=2026, month=8)
        plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.meal,
            status=MealCyclePlan.Status.FINALIZED,
        )
        schedule = MonthlyMenuSchedule.objects.create(
            plan=plan,
            status=MonthlyMenuSchedule.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        slot = MonthlyMenuSlot.objects.create(
            schedule=schedule,
            service_date=self.service_date,
            meal_period=MonthlyMenuSlot.MealPeriod.LUNCH,
        )
        for ingredient in ingredients:
            MonthlyMenuSlotItem.objects.create(slot=slot, ingredient=ingredient)
        return slot

    def test_order_details_includes_published_menu_ingredients(self):
        self._seed_published_lunch_menu('mach', 'dhal', 'vat')
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {'service_date': '2026-08-05', 'meal_period': 'lunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        row = response.data['customers'][0]
        self.assertEqual(row['package_name'], 'Demand Meal')
        self.assertEqual(row['ingredient_names'], ['dhal', 'mach', 'vat'])
        self.assertEqual(row['menu_items_label'], 'dhal + mach + vat')
        self.assertEqual(row['name'], 'Towaha')
        self.assertEqual(row['address'], 'Chittagong, Chawkbazar')

    def test_order_details_empty_menu_when_slot_unpublished(self):
        slot = self._seed_published_lunch_menu('mach', 'dhal')
        MonthlyMenuSlot.objects.filter(pk=slot.pk).delete()
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {'service_date': '2026-08-05', 'meal_period': 'lunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        row = response.data['customers'][0]
        self.assertEqual(row['ingredient_names'], [])
        self.assertEqual(row['menu_items_label'], '')
        self.assertEqual(row['package_name'], 'Demand Meal')

    def test_order_details_excludes_meal_off(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {'service_date': '2026-08-05', 'meal_period': 'dinner'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 0)
        self.assertEqual(response.data['customers'], [])

    def test_order_details_package_filter(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'lunch',
                'package_public_id': str(self.meal.public_id),
            },
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)

    def test_order_details_package_filter_not_found(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {
                'service_date': '2026-08-05',
                'meal_period': 'lunch',
                'package_public_id': '00000000-0000-0000-0000-000000000099',
            },
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_order_details_empty_day(self):
        self._auth(self.admin_token)
        response = self.client.get(
            self.order_details_url,
            {'service_date': '2026-08-06', 'meal_period': 'lunch'},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 0)
        self.assertEqual(response.data['customers'], [])

    def test_order_details_customer_denied(self):
        self._auth(self.customer_token)
        response = self.client.get(self.order_details_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_kitchen_and_order_details_exclude_low_balance_blocked_keep_keys(self):
        other_user = User.objects.create_user(
            username='demand_ok_peer',
            email='demand_ok_peer@example.com',
            password='StrongPassword123',
            is_active=True,
            first_name='Peer',
            last_name='Ok',
        )
        other_user.groups.add(self.customer_group)
        other = CustomerProfile.objects.create(
            user=other_user,
            phone='1711999777',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        other_order = Order.objects.create(
            customer=other,
            meal=self.meal,
            meal_name_snapshot=self.meal.meal_name,
            meal_type_snapshot=self.meal.meal_type,
            meal_period_snapshot=self.meal.meal_period,
            total_price_snapshot=self.meal.total_price,
            per_meal_price_snapshot=Decimal('100.00'),
            order_status=Order.OrderStatus.ACTIVE,
            order_start_date=self.service_date,
            order_end_date=self.service_date,
            service_days_count=1,
            order_month='2026-08',
        )
        OrderDelivery.objects.create(
            order=other_order,
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
            delivery_full_address_snapshot='Peer address',
        )

        self.customer_profile.meal_service_blocked_low_balance = True
        self.customer_profile.save(update_fields=['meal_service_blocked_low_balance'])

        self._auth(self.admin_token)
        kitchen = self.client.get(
            self.kitchen_url,
            {'service_date': '2026-08-05', 'meal_period': 'lunch'},
        )
        self.assertEqual(kitchen.status_code, status.HTTP_200_OK)
        for key in (
            'service_date',
            'meal_period',
            'confirmation_status',
            'expected_meal_count',
            'meal_off_count',
            'customer_meal_off_count',
            'low_balance_blocked_count',
            'excluded_other_period_count',
            'final_cooking_count',
            'total_customers',
            'packages',
            'ingredients_incomplete',
            'ingredients',
        ):
            self.assertIn(key, kitchen.data)
        self.assertGreaterEqual(kitchen.data['excluded_other_period_count'], 0)
        # Blocked customer remains in expected + low_balance; cooking stays Peer only.
        self.assertEqual(kitchen.data['expected_meal_count'], 2)
        self.assertEqual(kitchen.data['low_balance_blocked_count'], 1)
        self.assertEqual(kitchen.data['final_cooking_count'], 1)
        self.assertEqual(kitchen.data['total_customers'], 2)

        details = self.client.get(
            self.order_details_url,
            {'service_date': '2026-08-05', 'meal_period': 'lunch'},
        )
        self.assertEqual(details.status_code, status.HTTP_200_OK)
        for key in ('service_date', 'meal_period', 'count', 'customers'):
            self.assertIn(key, details.data)
        self.assertEqual(details.data['count'], 1)
        row = details.data['customers'][0]
        for key in (
            'name',
            'phone',
            'package_name',
            'address',
            'ingredient_names',
            'menu_items_label',
        ):
            self.assertIn(key, row)
        self.assertEqual(row['name'], 'Peer Ok')
        self.assertNotEqual(row['name'], 'Towaha')

    def test_history_after_confirm_and_frozen_qty(self):
        self._auth(self.admin_token)
        rice = Ingredient.objects.create(
            name='Hist Rice',
            price_per_kg=Decimal('70.00'),
            customers_per_kg=Decimal('2.00'),
            is_active=True,
        )
        cycle = MealCycle.objects.create(year=2026, month=8)
        plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.meal,
            status=MealCyclePlan.Status.FINALIZED,
        )
        schedule = MonthlyMenuSchedule.objects.create(
            plan=plan,
            status=MonthlyMenuSchedule.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        slot = MonthlyMenuSlot.objects.create(
            schedule=schedule,
            service_date=self.service_date,
            meal_period=MonthlyMenuSlot.MealPeriod.LUNCH,
        )
        MonthlyMenuSlotItem.objects.create(slot=slot, ingredient=rice)

        now = datetime(2026, 8, 5, 12, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        # Lunch deadline is same-day 00:00 → confirmed on Aug 5 at noon
        upsert_demand_snapshots_for_slot(
            self.service_date, 'lunch', now=now, settings_obj=MealOffSettings.load()
        )
        snap = MealDemandSnapshot.objects.get(package=self.meal, meal_period='lunch')
        frozen_qty = snap.ingredient_requirements[0]['quantity']

        rice.customers_per_kg = Decimal('10.00')
        rice.save(update_fields=['customers_per_kg'])

        response = self.client.get(self.history_url, {'service_date': '2026-08-05'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['ingredient_requirements'][0]['quantity'], frozen_qty)

        call_command(
            'confirm_meal_demand_snapshots',
            '--now',
            '2026-08-05T16:00:00',
            '--lookback-days',
            '3',
        )
        self.assertGreaterEqual(MealDemandSnapshot.objects.count(), 1)

    def test_history_customer_denied(self):
        self._auth(self.customer_token)
        response = self.client.get(self.history_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
