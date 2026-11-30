from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from meals.models import (
    Ingredient,
    MealCategory,
    MealCycle,
    MealCyclePlan,
    MealCyclePlanLine,
    MonthlyMenuSchedule,
    MonthlyMenuSlotItem,
)
from meals.services.cycle_calculations import finalize_plan, plan_expected_servings, reopen_plan
from meals.services.menu_schedule import (
    expected_slot_keys,
    package_meal_period_for_plan,
    publish_schedule,
    recommended_period_split,
    replace_schedule_assignments,
)
from meals.services.menu_sync import build_divergence_warnings, build_sync_suggestion
from orders.models import CustomerSubscription, Order, OrderWalletSettings
from orders.services.subscription_service import subscribe_customer
from user_management.models import AdminProfile, CustomerProfile
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


@override_settings(MEDIA_ROOT='test_media')
class MonthlyMenuScheduleAPITestCase(APITestCase):
    def setUp(self):
        self.admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')

        self.admin_user = User.objects.create_user(
            username='menu-admin',
            email='menu-admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_user.groups.add(self.admin_group)
        self.admin_token = Token.objects.create(user=self.admin_user)

        self.customer_user = User.objects.create_user(
            username='menu-customer',
            email='menu-customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1712345699',
            occupation='student',
            is_bachelor=True,
            is_email_verified=True,
        )
        self.customer_user.groups.add(self.customer_group)
        self.customer_token = Token.objects.create(user=self.customer_user)

        self.regular = MealCategory.objects.create(
            meal_name='Regular Package',
            total_price=Decimal('3000.00'),
            meal_type='monthly',
            meal_thumbnail=make_test_image('regular.jpg'),
        )
        self.student = MealCategory.objects.create(
            meal_name='Student Package',
            total_price=Decimal('2500.00'),
            meal_type='monthly',
            meal_thumbnail=make_test_image('student.jpg'),
        )
        self.chicken = Ingredient.objects.create(
            name='Chicken',
            price_per_kg=Decimal('130.00'),
            customers_per_kg=Decimal('10.00'),
        )
        self.beef = Ingredient.objects.create(
            name='Beef',
            price_per_kg=Decimal('650.00'),
            customers_per_kg=Decimal('12.00'),
        )
        self.rice = Ingredient.objects.create(
            name='Rice',
            price_per_kg=Decimal('70.00'),
            customers_per_kg=Decimal('7.00'),
        )

        self.schedules_url = reverse('meals:menu-schedules-list')
        self.reveal_url = reverse('meals:menu-reveal-settings')
        self.today_url = reverse('meals:today-menu')

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def _auth_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.customer_token.key}')

    def _finalize_plan(self, meal, year, month, chicken_count, beef_count, rice_count=None):
        from meals.tests.helpers import ensure_operational_cost_month

        ensure_operational_cost_month(year, month, items=[])
        cycle, _ = MealCycle.objects.get_or_create(year=year, month=month)
        plan = MealCyclePlan.objects.create(cycle=cycle, meal_category=meal)
        expected = plan_expected_servings(plan)
        if rice_count is None:
            rice_count = expected
        MealCyclePlanLine.objects.create(
            plan=plan, ingredient=self.chicken, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=chicken_count
        )
        MealCyclePlanLine.objects.create(
            plan=plan, ingredient=self.beef, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=beef_count
        )
        MealCyclePlanLine.objects.create(
            plan=plan, ingredient=self.rice, product_role=MealCyclePlanLine.ProductRole.STAPLE, servings_count=rice_count
        )
        assert chicken_count + beef_count == expected
        return finalize_plan(plan)

    def _full_main_assignments(self, plan, chicken_slots, beef_slots):
        """Build assignments covering every required slot with exactly one main (+ rice)."""
        keys = expected_slot_keys(
            plan.cycle.year,
            plan.cycle.month,
            package_meal_period_for_plan(plan),
        )
        assert len(chicken_slots) + len(beef_slots) == len(keys)
        chicken_set = set(chicken_slots)
        beef_set = set(beef_slots)
        assignments = []
        for key in keys:
            if key in chicken_set:
                main_id = self.chicken.id
            elif key in beef_set:
                main_id = self.beef.id
            else:
                raise AssertionError(f'Uncovered slot {key}')
            assignments.append(
                {
                    'service_date': key[0].isoformat(),
                    'meal_period': key[1],
                    'ingredient_ids': [main_id, self.rice.id],
                }
            )
        return assignments

    def _split_keys(self, plan, chicken_count):
        keys = expected_slot_keys(
            plan.cycle.year,
            plan.cycle.month,
            package_meal_period_for_plan(plan),
        )
        return keys[:chicken_count], keys[chicken_count:]

    # --- 6.1 create / quota / publish ---

    def test_create_requires_finalized_plan(self):
        cycle = MealCycle.objects.create(year=2026, month=4)
        draft = MealCyclePlan.objects.create(cycle=cycle, meal_category=self.regular)
        self._auth_admin()
        response = self.client.post(
            self.schedules_url,
            {'plan_id': draft.pk, 'notes': 'x'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_customer_cannot_list_schedules(self):
        self._auth_customer()
        response = self.client.get(self.schedules_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_anonymous_cannot_list_schedules(self):
        self.client.credentials()
        response = self.client.get(self.schedules_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_quota_overflow_and_duplicate_main_rejected(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        schedule_id = create.data['public_id']

        # 11 chicken slots > quota 10
        keys = expected_slot_keys(2026, 4)
        overflow = [
            {
                'service_date': k[0].isoformat(),
                'meal_period': k[1],
                'ingredient_ids': [self.chicken.id],
            }
            for k in keys[:11]
        ]
        resp = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': overflow},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        # Duplicate mains on one slot
        dup = [
            {
                'service_date': '2026-04-01',
                'meal_period': 'lunch',
                'ingredient_ids': [self.chicken.id, self.beef.id],
            }
        ]
        resp2 = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': dup},
            format='json',
        )
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_publish_requires_full_main_coverage(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        # Only one slot filled
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {
                'assignments': [
                    {
                        'service_date': '2026-04-01',
                        'meal_period': 'lunch',
                        'ingredient_ids': [self.chicken.id],
                    }
                ]
            },
            format='json',
        )
        pub = self.client.post(
            reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(pub.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('incomplete_slots', pub.data)

    def test_publish_full_month_succeeds(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        put = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.assertEqual(put.status_code, status.HTTP_200_OK)
        pub = self.client.post(
            reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual(pub.data['status'], 'published')

    @patch('orders.services.subscription_service.enqueue_ensure_for_meal')
    def test_publish_enqueues_scoped_ensure_without_inline_call(self, mock_enqueue):
        """Publish returns published without waiting on delivery ensure."""
        wallet_settings = OrderWalletSettings.load()
        wallet_settings.min_wallet_balance_to_order = Decimal('0.00')
        wallet_settings.save()

        self.regular.is_subscribable = True
        self.regular.meal_period = MealCategory.MealPeriod.BOTH
        self.regular.save(update_fields=['is_subscribable', 'meal_period', 'updated_at'])
        self.student.is_subscribable = True
        self.student.meal_period = MealCategory.MealPeriod.BOTH
        self.student.save(update_fields=['is_subscribable', 'meal_period', 'updated_at'])

        credit_wallet(get_or_create_wallet(self.customer_profile), Decimal('100.00'))
        other_user = User.objects.create_user(
            username='menu-customer-b',
            email='menu-customer-b@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        other_profile = CustomerProfile.objects.create(
            user=other_user,
            phone='1712345688',
            occupation='student',
            is_bachelor=True,
            is_email_verified=True,
        )
        other_user.groups.add(self.customer_group)
        credit_wallet(get_or_create_wallet(other_profile), Decimal('100.00'))

        with patch(
            'orders.services.subscription_service.published_schedule_for_meal',
            return_value=object(),
        ), patch(
            'orders.services.subscription_service.business_today',
            return_value=date(2026, 4, 1),
        ):
            subscribe_customer(self.customer_profile, self.regular, today=date(2026, 4, 1))
            subscribe_customer(other_profile, self.student, today=date(2026, 4, 1))

        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )

        with patch(
            'orders.services.subscription_service.ensure_all_active_subscription_deliveries'
        ) as mock_ensure_all, patch(
            'orders.services.subscription_service.ensure_active_subscription_deliveries_for_meal'
        ) as mock_ensure_meal:
            with self.captureOnCommitCallbacks(execute=True):
                pub = self.client.post(
                    reverse(
                        'meals:menu-schedules-publish',
                        kwargs={'public_id': schedule_id},
                    )
                )
            self.assertEqual(pub.status_code, status.HTTP_200_OK)
            self.assertEqual(pub.data['status'], 'published')
            mock_ensure_all.assert_not_called()
            mock_ensure_meal.assert_not_called()
            mock_enqueue.assert_called_once_with(self.regular.pk)

        self.assertEqual(
            CustomerSubscription.objects.filter(
                status=CustomerSubscription.Status.ACTIVE
            ).count(),
            2,
        )

    @patch('orders.services.subscription_service.enqueue_ensure_for_meal')
    def test_publish_validation_failure_does_not_enqueue(self, mock_enqueue):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {
                'assignments': [
                    {
                        'service_date': '2026-04-01',
                        'meal_period': 'lunch',
                        'ingredient_ids': [self.chicken.id],
                    }
                ]
            },
            format='json',
        )
        pub = self.client.post(
            reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(pub.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('incomplete_slots', pub.data)
        mock_enqueue.assert_not_called()

    def test_publish_smoke_scoped_ensure_creates_slots_for_matching_package_only(self):
        """Smoke: after publish, meal-scoped ensure fills A slots; package B untouched."""
        from orders.services.subscription_service import (
            ensure_active_subscription_deliveries_for_meal,
        )

        wallet_settings = OrderWalletSettings.load()
        wallet_settings.min_wallet_balance_to_order = Decimal('0.00')
        wallet_settings.save()

        self.regular.is_subscribable = True
        self.regular.meal_period = MealCategory.MealPeriod.BOTH
        self.regular.save(update_fields=['is_subscribable', 'meal_period', 'updated_at'])
        self.student.is_subscribable = True
        self.student.meal_period = MealCategory.MealPeriod.BOTH
        self.student.save(update_fields=['is_subscribable', 'meal_period', 'updated_at'])

        credit_wallet(get_or_create_wallet(self.customer_profile), Decimal('100.00'))
        other_user = User.objects.create_user(
            username='menu-customer-smoke-b',
            email='menu-customer-smoke-b@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        other_profile = CustomerProfile.objects.create(
            user=other_user,
            phone='1712345677',
            occupation='student',
            is_bachelor=True,
            is_email_verified=True,
        )
        other_user.groups.add(self.customer_group)
        credit_wallet(get_or_create_wallet(other_profile), Decimal('100.00'))

        with patch(
            'orders.services.subscription_service.published_schedule_for_meal',
            return_value=None,
        ), patch(
            'orders.services.subscription_service.business_today',
            return_value=date(2026, 4, 1),
        ):
            sub_a = subscribe_customer(
                self.customer_profile, self.regular, today=date(2026, 4, 1)
            )
            sub_b = subscribe_customer(
                other_profile, self.student, today=date(2026, 4, 1)
            )
        self.assertEqual(sub_a.deliveries.count(), 0)
        self.assertEqual(sub_b.deliveries.count(), 0)

        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )

        def run_ensure_inline(meal_id):
            ensure_active_subscription_deliveries_for_meal(
                meal_id, today=date(2026, 4, 1)
            )

        with patch(
            'orders.services.subscription_service.enqueue_ensure_for_meal',
            side_effect=run_ensure_inline,
        ):
            with self.captureOnCommitCallbacks(execute=True):
                pub = self.client.post(
                    reverse(
                        'meals:menu-schedules-publish',
                        kwargs={'public_id': schedule_id},
                    )
                )
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual(pub.data['status'], 'published')
        self.assertGreater(sub_a.deliveries.count(), 0)
        self.assertTrue(
            sub_a.deliveries.filter(service_date__year=2026, service_date__month=4).exists()
        )
        self.assertEqual(sub_b.deliveries.count(), 0)

    # --- 6.2 reopen guards ---

    def test_reopen_blocked_when_schedule_published(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.client.post(reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id}))
        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reopen_preserves_draft_schedule(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        before = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.assertEqual(reopen.data['status'], 'draft')
        self.assertTrue(MonthlyMenuSchedule.objects.filter(public_id=schedule_id).exists())
        after = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(after.status_code, status.HTTP_200_OK)
        self.assertEqual(after.data['assignments'], before.data['assignments'])

    def _count_ingredient_assignments(self, schedule_id, ingredient_id):
        schedule = MonthlyMenuSchedule.objects.get(public_id=schedule_id)
        return MonthlyMenuSlotItem.objects.filter(
            slot__schedule=schedule,
            ingredient_id=ingredient_id,
        ).count()

    def _quota_row(self, schedule_id, ingredient_id):
        summary = self.client.get(
            reverse('meals:menu-schedules-quota-summary', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        for row in summary.data['items']:
            if row['ingredient_id'] == ingredient_id:
                return row
        return None

    def test_reopen_then_servings_change_preserves_schedule(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        before = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        replace = self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 12, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 50, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )
        self.assertEqual(replace.status_code, status.HTTP_200_OK)
        self.assertTrue(MonthlyMenuSchedule.objects.filter(public_id=schedule_id).exists())
        after = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(after.data['assignments'], before.data['assignments'])

    def test_servings_decrease_trims_excess_assignments(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.assertEqual(self._count_ingredient_assignments(schedule_id, self.chicken.id), 10)

        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        replace = self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 9, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 51, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )
        self.assertEqual(replace.status_code, status.HTTP_200_OK)
        self.assertEqual(replace.data['schedule_reconciliation']['items_removed'], 1)
        self.assertEqual(self._count_ingredient_assignments(schedule_id, self.chicken.id), 9)
        chicken_quota = self._quota_row(schedule_id, self.chicken.id)
        self.assertFalse(chicken_quota['over_quota'])

    def test_ingredient_removed_from_plan_clears_schedule_usage(self):
        egg = Ingredient.objects.create(
            name='Regular Egg Fry',
            price_per_kg=Decimal('100.00'),
            customers_per_kg=Decimal('10.00'),
        )
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        MealCyclePlanLine.objects.create(
            plan=plan,
            ingredient=egg,
            product_role=MealCyclePlanLine.ProductRole.OTHER,
            servings_count=1,
        )
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        first_key = chicken_keys[0]
        for entry in assignments:
            if entry['service_date'] == first_key[0].isoformat() and entry['meal_period'] == first_key[1]:
                entry['ingredient_ids'].append(egg.id)
                break

        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.assertEqual(self._count_ingredient_assignments(schedule_id, egg.id), 1)

        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        replace = self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 10, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 50, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )
        self.assertEqual(replace.status_code, status.HTTP_200_OK)
        self.assertEqual(self._count_ingredient_assignments(schedule_id, egg.id), 0)
        egg_quota = self._quota_row(schedule_id, egg.id)
        self.assertIsNone(egg_quota)

    def test_servings_increase_does_not_add_schedule_assignments(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )

        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        replace = self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 12, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 50, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )
        self.assertEqual(replace.status_code, status.HTTP_200_OK)
        self.assertEqual(replace.data['schedule_reconciliation']['items_removed'], 0)
        self.assertEqual(self._count_ingredient_assignments(schedule_id, self.chicken.id), 10)
        chicken_quota = self._quota_row(schedule_id, self.chicken.id)
        self.assertEqual(chicken_quota['remaining'], 2)

    def test_assignment_save_succeeds_after_schedule_reconcile(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )

        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 9, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 51, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )

        detail = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        payload_assignments = [
            {
                'service_date': entry['service_date'],
                'meal_period': entry['meal_period'],
                'ingredient_ids': [ing['id'] for ing in entry['ingredients']],
            }
            for entry in detail.data['assignments']
        ]
        save = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': payload_assignments},
            format='json',
        )
        self.assertEqual(save.status_code, status.HTTP_200_OK)

    def test_reconcile_does_not_touch_sibling_package_schedule(self):
        regular_plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=30, beef_count=30)
        student_plan = self._finalize_plan(self.student, 2026, 4, chicken_count=30, beef_count=30)
        r_keys = expected_slot_keys(2026, 4)
        r_chicken, r_beef = r_keys[:30], r_keys[30:]
        s_chicken, s_beef = r_keys[:30], r_keys[30:]
        self._auth_admin()
        r_create = self.client.post(
            self.schedules_url, {'plan_id': regular_plan.pk}, format='json'
        )
        s_create = self.client.post(
            self.schedules_url, {'plan_id': student_plan.pk}, format='json'
        )
        r_id = r_create.data['public_id']
        s_id = s_create.data['public_id']
        r_assignments = self._full_main_assignments(regular_plan, r_chicken, r_beef)
        s_assignments = self._full_main_assignments(student_plan, s_chicken, s_beef)
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': r_id}),
            {'assignments': r_assignments},
            format='json',
        )
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': s_id}),
            {'assignments': s_assignments},
            format='json',
        )
        student_before = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': s_id})
        )

        reopen = self.client.post(
            reverse('meals:cycle-plans-reopen', kwargs={'public_id': regular_plan.public_id})
        )
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        self.client.put(
            reverse('meals:cycle-plans-replace-lines', kwargs={'public_id': regular_plan.public_id}),
            {
                'lines': [
                    {'ingredient': self.chicken.id, 'servings_count': 28, 'product_role': 'main'},
                    {'ingredient': self.beef.id, 'servings_count': 32, 'product_role': 'main'},
                    {'ingredient': self.rice.id, 'servings_count': 60, 'product_role': 'staple'},
                ]
            },
            format='json',
        )

        student_after = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': s_id})
        )
        self.assertEqual(student_after.data['assignments'], student_before.data['assignments'])

    def test_reopen_then_finalize_keeps_single_schedule(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        schedule_id = create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        before = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        reopen = self.client.post(reverse('meals:cycle-plans-reopen', kwargs={'public_id': plan.public_id}))
        self.assertEqual(reopen.status_code, status.HTTP_200_OK)
        finalize = self.client.post(
            reverse('meals:cycle-plans-finalize', kwargs={'public_id': plan.public_id})
        )
        self.assertEqual(finalize.status_code, status.HTTP_200_OK)
        self.assertEqual(MonthlyMenuSchedule.objects.filter(plan_id=plan.pk).count(), 1)
        after = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(after.data['assignments'], before.data['assignments'])

    # --- period-aware required slots ---

    def test_expected_slot_keys_respects_meal_period(self):
        both_keys = expected_slot_keys(2026, 4, 'both')
        lunch_keys = expected_slot_keys(2026, 4, 'lunch')
        dinner_keys = expected_slot_keys(2026, 4, 'dinner')
        legacy_keys = expected_slot_keys(2026, 4, None)
        self.assertEqual(len(both_keys), 60)
        self.assertEqual(len(lunch_keys), 30)
        self.assertEqual(len(dinner_keys), 30)
        self.assertEqual(both_keys, legacy_keys)
        self.assertTrue(all(period == 'lunch' for _, period in lunch_keys))
        self.assertTrue(all(period == 'dinner' for _, period in dinner_keys))
        self.assertEqual(
            {period for _, period in both_keys},
            {'lunch', 'dinner'},
        )

    def test_schedule_detail_exposes_package_meal_period(self):
        self.regular.meal_period = MealCategory.MealPeriod.LUNCH
        self.regular.save(update_fields=['meal_period', 'updated_at'])
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=20)
        self._auth_admin()
        create = self.client.post(self.schedules_url, {'plan_id': plan.pk}, format='json')
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create.data['meal_period'], 'lunch')
        detail = self.client.get(
            reverse('meals:menu-schedules-detail', kwargs={'public_id': create.data['public_id']})
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data['meal_period'], 'lunch')

    def test_assignment_rejects_dinner_on_lunch_only_package(self):
        self.regular.meal_period = MealCategory.MealPeriod.LUNCH
        self.regular.save(update_fields=['meal_period', 'updated_at'])
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=20)
        self._auth_admin()
        schedule_id = self.client.post(
            self.schedules_url, {'plan_id': plan.pk}, format='json'
        ).data['public_id']
        response = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {
                'assignments': [
                    {
                        'service_date': '2026-04-01',
                        'meal_period': 'dinner',
                        'ingredient_ids': [self.chicken.id],
                    }
                ]
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_publish_lunch_only_succeeds_with_dinner_empty(self):
        self.regular.meal_period = MealCategory.MealPeriod.LUNCH
        self.regular.save(update_fields=['meal_period', 'updated_at'])
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=20)
        chicken_keys, beef_keys = self._split_keys(plan, 10)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self.assertTrue(all(a['meal_period'] == 'lunch' for a in assignments))
        self.assertEqual(len(assignments), 30)
        self._auth_admin()
        schedule_id = self.client.post(
            self.schedules_url, {'plan_id': plan.pk}, format='json'
        ).data['public_id']
        put = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.assertEqual(put.status_code, status.HTTP_200_OK)
        pub = self.client.post(
            reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(pub.status_code, status.HTTP_200_OK)
        self.assertEqual(pub.data['status'], 'published')
        self.assertEqual(pub.data['meal_period'], 'lunch')

    def test_publish_both_still_rejects_missing_dinner(self):
        plan = self._finalize_plan(self.regular, 2026, 4, chicken_count=10, beef_count=50)
        lunch_only = [
            {
                'service_date': f'2026-04-{day:02d}',
                'meal_period': 'lunch',
                'ingredient_ids': [
                    self.chicken.id if day <= 10 else self.beef.id,
                    self.rice.id,
                ],
            }
            for day in range(1, 31)
        ]
        self._auth_admin()
        schedule_id = self.client.post(
            self.schedules_url, {'plan_id': plan.pk}, format='json'
        ).data['public_id']
        put = self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': lunch_only},
            format='json',
        )
        self.assertEqual(put.status_code, status.HTTP_200_OK)
        pub = self.client.post(
            reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id})
        )
        self.assertEqual(pub.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('incomplete_slots', pub.data)
        # Django ValidationError flattens nested dicts; dinner incompleteness still appears.
        flattened = str(pub.data['incomplete_slots'])
        self.assertIn('dinner', flattened)

    def test_sync_lunch_only_target_ignores_dinner_source_slots(self):
        self.student.meal_period = MealCategory.MealPeriod.LUNCH
        self.student.save(update_fields=['meal_period', 'updated_at'])
        regular_plan = self._finalize_plan(
            self.regular, 2026, 4, chicken_count=12, beef_count=48
        )
        student_plan = self._finalize_plan(
            self.student, 2026, 4, chicken_count=10, beef_count=20
        )
        chicken_keys, beef_keys = self._split_keys(regular_plan, 12)
        regular_assignments = self._full_main_assignments(
            regular_plan, chicken_keys, beef_keys
        )
        self._auth_admin()
        regular_id = self.client.post(
            self.schedules_url, {'plan_id': regular_plan.pk}, format='json'
        ).data['public_id']
        student_id = self.client.post(
            self.schedules_url, {'plan_id': student_plan.pk}, format='json'
        ).data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': regular_id}),
            {'assignments': regular_assignments},
            format='json',
        )
        suggestion = self.client.post(
            reverse('meals:menu-schedules-sync-suggestions', kwargs={'public_id': student_id}),
            {'source_schedule_id': regular_id},
            format='json',
        )
        self.assertEqual(suggestion.status_code, status.HTTP_200_OK)
        self.assertTrue(
            all(entry['meal_period'] == 'lunch' for entry in suggestion.data['assignments'])
        )
        self.assertTrue(
            all(slot['meal_period'] == 'lunch' for slot in suggestion.data['unfilled_main_slots'])
        )
        self.assertTrue(
            all(
                warning['meal_period'] != 'dinner'
                for warning in suggestion.data['divergence_warnings']
            )
        )

    def test_recommended_period_split_single_period_and_both(self):
        self.assertEqual(recommended_period_split(3, meal_period='both'), (2, 1))
        self.assertEqual(recommended_period_split(3, meal_period='lunch'), (3, 0))
        self.assertEqual(recommended_period_split(3, meal_period='dinner'), (0, 3))

    # --- 6.3 sync ---

    def test_sync_suggestion_respects_unequal_chicken_quota(self):
        # April: 60 meals. Regular chicken 12, Student chicken 10.
        regular_plan = self._finalize_plan(
            self.regular, 2026, 4, chicken_count=12, beef_count=48
        )
        student_plan = self._finalize_plan(
            self.student, 2026, 4, chicken_count=10, beef_count=50
        )
        chicken_keys, beef_keys = self._split_keys(regular_plan, 12)
        regular_assignments = self._full_main_assignments(
            regular_plan, chicken_keys, beef_keys
        )

        self._auth_admin()
        r_create = self.client.post(
            self.schedules_url, {'plan_id': regular_plan.pk}, format='json'
        )
        s_create = self.client.post(
            self.schedules_url, {'plan_id': student_plan.pk}, format='json'
        )
        regular_id = r_create.data['public_id']
        student_id = s_create.data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': regular_id}),
            {'assignments': regular_assignments},
            format='json',
        )

        suggestion = self.client.post(
            reverse('meals:menu-schedules-sync-suggestions', kwargs={'public_id': student_id}),
            {'source_schedule_id': regular_id},
            format='json',
        )
        self.assertEqual(suggestion.status_code, status.HTTP_200_OK)
        chicken_assigned = 0
        for entry in suggestion.data['assignments']:
            if self.chicken.id in entry['ingredient_ids']:
                chicken_assigned += 1
        self.assertEqual(chicken_assigned, 10)
        self.assertTrue(
            any(row['ingredient_id'] == self.chicken.id and row['remaining'] == 0
                for row in suggestion.data['remaining_quota'])
            or chicken_assigned == 10
        )

        apply = self.client.post(
            reverse('meals:menu-schedules-apply-sync', kwargs={'public_id': student_id}),
            {'source_schedule_id': regular_id},
            format='json',
        )
        self.assertEqual(apply.status_code, status.HTTP_200_OK)
        used_chicken = next(
            row for row in apply.data['quota_summary'] if row['ingredient_id'] == self.chicken.id
        )
        self.assertEqual(used_chicken['used'], 10)
        self.assertLessEqual(used_chicken['used'], used_chicken['planned'])

    def test_divergence_warning_when_mains_differ(self):
        regular_plan = self._finalize_plan(
            self.regular, 2026, 4, chicken_count=30, beef_count=30
        )
        student_plan = self._finalize_plan(
            self.student, 2026, 4, chicken_count=30, beef_count=30
        )
        keys = expected_slot_keys(2026, 4)
        # Regular: chicken first half, beef second; Student opposite
        r_chicken, r_beef = keys[:30], keys[30:]
        s_chicken, s_beef = keys[30:], keys[:30]
        self._auth_admin()
        r_id = self.client.post(
            self.schedules_url, {'plan_id': regular_plan.pk}, format='json'
        ).data['public_id']
        s_id = self.client.post(
            self.schedules_url, {'plan_id': student_plan.pk}, format='json'
        ).data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': r_id}),
            {'assignments': self._full_main_assignments(regular_plan, r_chicken, r_beef)},
            format='json',
        )
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': s_id}),
            {'assignments': self._full_main_assignments(student_plan, s_chicken, s_beef)},
            format='json',
        )
        suggestion = self.client.post(
            reverse('meals:menu-schedules-sync-suggestions', kwargs={'public_id': s_id}),
            {'source_schedule_id': r_id},
            format='json',
        )
        self.assertEqual(suggestion.status_code, status.HTTP_200_OK)
        self.assertTrue(len(suggestion.data['divergence_warnings']) > 0)

    # --- 6.4 reveal + today menu ---

    def test_reveal_settings_admin_only(self):
        self._auth_customer()
        response = self.client.get(self.reveal_url)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        self._auth_admin()
        get_resp = self.client.get(self.reveal_url)
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(get_resp.data['lunch_reveal_time'], '08:00:00')
        patch = self.client.patch(
            self.reveal_url,
            {'lunch_reveal_time': '07:30:00', 'dinner_reveal_time': '15:30:00'},
            format='json',
        )
        self.assertEqual(patch.status_code, status.HTTP_200_OK)
        self.assertEqual(patch.data['lunch_reveal_time'], '07:30:00')

    def test_today_menu_auth_and_order_scope_with_reveal(self):
        plan = self._finalize_plan(self.regular, 2026, 7, chicken_count=20, beef_count=42)
        chicken_keys, beef_keys = self._split_keys(plan, 20)
        assignments = self._full_main_assignments(plan, chicken_keys, beef_keys)
        self._auth_admin()
        schedule_id = self.client.post(
            self.schedules_url, {'plan_id': plan.pk}, format='json'
        ).data['public_id']
        self.client.put(
            reverse('meals:menu-schedules-assignments', kwargs={'public_id': schedule_id}),
            {'assignments': assignments},
            format='json',
        )
        self.client.post(reverse('meals:menu-schedules-publish', kwargs={'public_id': schedule_id}))

        Order.objects.create(
            customer=self.customer_profile,
            meal=self.regular,
            meal_name_snapshot=self.regular.meal_name,
            meal_type_snapshot=self.regular.meal_type,
            total_price_snapshot=self.regular.total_price,
            per_meal_price_snapshot=Decimal('50.00'),
            order_status=Order.OrderStatus.CONFIRMED,
            order_start_date=date(2026, 7, 1),
            order_end_date=date(2026, 7, 31),
            service_days_count=31,
            order_month='2026-07',
        )

        tz = ZoneInfo('Asia/Dhaka')

        # Unauthenticated
        self.client.credentials()
        self.assertEqual(
            self.client.get(self.today_url).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        self._auth_customer()

        from meals.services.today_menu import build_today_menu_for_customer

        before_lunch = datetime(2026, 7, 22, 7, 0, tzinfo=tz)
        payload = build_today_menu_for_customer(
            self.customer_profile, now=before_lunch
        )
        self.assertEqual(payload['visible_periods'], [])
        self.assertEqual(len(payload['packages']), 1)
        self.assertEqual(payload['packages'][0]['periods'], [])

        after_lunch = datetime(2026, 7, 22, 12, 0, tzinfo=tz)
        payload_lunch = build_today_menu_for_customer(
            self.customer_profile, now=after_lunch
        )
        self.assertEqual(payload_lunch['visible_periods'], ['lunch'])
        self.assertEqual(len(payload_lunch['packages'][0]['periods']), 1)
        self.assertEqual(payload_lunch['packages'][0]['periods'][0]['meal_period'], 'lunch')
        self.assertTrue(len(payload_lunch['packages'][0]['periods'][0]['ingredients']) >= 1)

        after_dinner = datetime(2026, 7, 22, 17, 0, tzinfo=tz)
        payload_dinner = build_today_menu_for_customer(
            self.customer_profile, now=after_dinner
        )
        self.assertEqual(payload_dinner['visible_periods'], ['lunch', 'dinner'])
        self.assertEqual(len(payload_dinner['packages'][0]['periods']), 2)

        # No order for student package — only regular appears
        meal_ids = [p['meal_public_id'] for p in payload_dinner['packages']]
        self.assertEqual(meal_ids, [str(self.regular.public_id)])


class MenuSyncServiceTestCase(APITestCase):
    def setUp(self):
        self.regular = MealCategory.objects.create(
            meal_name='Regular',
            total_price=Decimal('1000.00'),
            meal_type='monthly',
            meal_thumbnail=make_test_image('r.jpg'),
        )
        self.student = MealCategory.objects.create(
            meal_name='Student',
            total_price=Decimal('800.00'),
            meal_type='monthly',
            meal_thumbnail=make_test_image('s.jpg'),
        )
        self.chicken = Ingredient.objects.create(
            name='ChickenSync',
            cost_per_customer=Decimal('10.00'),
        )
        self.beef = Ingredient.objects.create(
            name='BeefSync',
            cost_per_customer=Decimal('12.00'),
        )

    def test_service_unequal_quota_mirror(self):
        cycle = MealCycle.objects.create(year=2026, month=4)
        r_plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.regular,
            status=MealCyclePlan.Status.FINALIZED,
        )
        s_plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.student,
            status=MealCyclePlan.Status.FINALIZED,
        )
        MealCyclePlanLine.objects.create(plan=r_plan, ingredient=self.chicken, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=12)
        MealCyclePlanLine.objects.create(plan=r_plan, ingredient=self.beef, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=48)
        MealCyclePlanLine.objects.create(plan=s_plan, ingredient=self.chicken, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=10)
        MealCyclePlanLine.objects.create(plan=s_plan, ingredient=self.beef, product_role=MealCyclePlanLine.ProductRole.MAIN, servings_count=50)

        r_sched = MonthlyMenuSchedule.objects.create(plan=r_plan)
        s_sched = MonthlyMenuSchedule.objects.create(plan=s_plan)
        keys = expected_slot_keys(2026, 4)
        assignments = []
        for i, key in enumerate(keys):
            main = self.chicken.id if i < 12 else self.beef.id
            assignments.append(
                {
                    'service_date': key[0],
                    'meal_period': key[1],
                    'ingredient_ids': [main],
                }
            )
        replace_schedule_assignments(r_sched, assignments)
        suggestion = build_sync_suggestion(r_sched, s_sched)
        chicken_count = sum(
            1 for a in suggestion['assignments'] if self.chicken.id in a['ingredient_ids']
        )
        self.assertEqual(chicken_count, 10)

    def test_lunch_only_suggestion_places_remaining_on_lunch(self):
        self.student.meal_period = MealCategory.MealPeriod.LUNCH
        self.student.save(update_fields=['meal_period', 'updated_at'])
        cycle = MealCycle.objects.create(year=2026, month=4)
        r_plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.regular,
            status=MealCyclePlan.Status.FINALIZED,
        )
        s_plan = MealCyclePlan.objects.create(
            cycle=cycle,
            meal_category=self.student,
            status=MealCyclePlan.Status.FINALIZED,
        )
        MealCyclePlanLine.objects.create(
            plan=r_plan,
            ingredient=self.chicken,
            product_role=MealCyclePlanLine.ProductRole.MAIN,
            servings_count=12,
        )
        MealCyclePlanLine.objects.create(
            plan=r_plan,
            ingredient=self.beef,
            product_role=MealCyclePlanLine.ProductRole.MAIN,
            servings_count=48,
        )
        MealCyclePlanLine.objects.create(
            plan=s_plan,
            ingredient=self.chicken,
            product_role=MealCyclePlanLine.ProductRole.MAIN,
            servings_count=10,
        )
        MealCyclePlanLine.objects.create(
            plan=s_plan,
            ingredient=self.beef,
            product_role=MealCyclePlanLine.ProductRole.MAIN,
            servings_count=20,
        )

        r_sched = MonthlyMenuSchedule.objects.create(plan=r_plan)
        s_sched = MonthlyMenuSchedule.objects.create(plan=s_plan)
        keys = expected_slot_keys(2026, 4, 'both')
        assignments = []
        for i, key in enumerate(keys):
            main = self.chicken.id if i < 12 else self.beef.id
            assignments.append(
                {
                    'service_date': key[0],
                    'meal_period': key[1],
                    'ingredient_ids': [main],
                }
            )
        replace_schedule_assignments(r_sched, assignments)
        suggestion = build_sync_suggestion(r_sched, s_sched)
        self.assertTrue(
            all(entry['meal_period'] == 'lunch' for entry in suggestion['assignments'])
        )
        self.assertEqual(len(suggestion['assignments']), 30)
        self.assertFalse(
            any(w['meal_period'] == 'dinner' for w in suggestion['divergence_warnings'])
        )
        # Empty dinner on lunch-only must not create a mutual dinner divergence.
        warnings = build_divergence_warnings([r_sched, s_sched])
        self.assertFalse(any(w['meal_period'] == 'dinner' for w in warnings))
