"""Tests for admin meal-orders daily summary (sidebar badge counts)."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from meals.models import MealCategory
from orders.models import (
    GuestMealOrder,
    MealOffSettings,
    OrderWalletSettings,
    TestMealOrder,
)
from orders.services.guest_meal import create_guest_meal_order
from orders.services.meal_off import update_meal_off_settings
from orders.services.meal_orders_daily_summary import (
    build_meal_orders_daily_summary,
    count_guest_meals_for_period,
    count_test_meals_for_period,
    resolve_ops_meal_period_for_summary,
)
from orders.services.subscription_service import subscribe_customer
from orders.services.test_meal import (
    create_test_meal_order,
    transition_test_meal_order_status,
)
from orders.tests.test_meal_delivery_wallet_payment import ensure_priced_delivery_slot
from user_management.models import AdminProfile, CustomerDeliveryPlace, CustomerProfile
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


class ResolveOpsMealPeriodForSummaryTests(APITestCase):
    def setUp(self):
        update_meal_off_settings(
            timezone_name='Asia/Dhaka',
            lunch_off_time=time(2, 0, 0),
            dinner_off_time=time(16, 0, 0),
        )
        self.settings_obj = MealOffSettings.load()
        self.tz = ZoneInfo('Asia/Dhaka')

    def _dt(self, hour, minute=0, second=0, day=18, month=9, year=2026):
        return datetime(year, month, day, hour, minute, second, tzinfo=self.tz)

    def test_pre_lunch_maps_to_lunch_with_lunch_off_end(self):
        service_date, period, ends_at = resolve_ops_meal_period_for_summary(
            self._dt(1, 30),
            settings_obj=self.settings_obj,
        )
        self.assertEqual(service_date.isoformat(), '2026-09-18')
        self.assertEqual(period, 'lunch')
        self.assertEqual(ends_at, self._dt(2, 0))

    def test_lunch_window_ends_at_dinner_off(self):
        service_date, period, ends_at = resolve_ops_meal_period_for_summary(
            self._dt(10, 0),
            settings_obj=self.settings_obj,
        )
        self.assertEqual(period, 'lunch')
        self.assertEqual(service_date.isoformat(), '2026-09-18')
        self.assertEqual(ends_at, self._dt(16, 0))

    def test_dinner_window_ends_at_next_day_lunch_off(self):
        service_date, period, ends_at = resolve_ops_meal_period_for_summary(
            self._dt(17, 0),
            settings_obj=self.settings_obj,
        )
        self.assertEqual(period, 'dinner')
        self.assertEqual(service_date.isoformat(), '2026-09-18')
        self.assertEqual(ends_at, self._dt(2, 0, day=19))


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SERVICE_AREA_ORDER_GATE_ENABLED=False,
)
class MealOrdersDailySummaryApiTests(APITestCase):
    def setUp(self):
        self.today = date(2026, 11, 16)
        self.tz = ZoneInfo('Asia/Dhaka')
        self.now = datetime(2026, 11, 16, 10, 0, 0, tzinfo=self.tz)

        update_meal_off_settings(
            timezone_name='Asia/Dhaka',
            lunch_off_time=time(2, 0, 0),
            dinner_off_time=time(16, 0, 0),
        )

        self._today_patcher = patch(
            'orders.services.subscription_service.business_today',
            return_value=self.today,
        )
        self._today_patcher.start()
        self.addCleanup(self._today_patcher.stop)
        self._tm_today_patcher = patch(
            'orders.services.test_meal.business_today',
            return_value=self.today,
        )
        self._tm_today_patcher.start()
        self.addCleanup(self._tm_today_patcher.stop)
        self._guest_today_patcher = patch(
            'orders.services.guest_meal.business_today',
            return_value=self.today,
        )
        self._guest_today_patcher.start()
        self.addCleanup(self._guest_today_patcher.stop)
        self._tm_cutoff = patch(
            'orders.services.test_meal.is_order_window_closed',
            return_value=False,
        )
        self._tm_cutoff.start()
        self.addCleanup(self._tm_cutoff.stop)
        self._guest_cutoff = patch(
            'orders.services.guest_meal.is_order_window_closed',
            return_value=False,
        )
        self._guest_cutoff.start()
        self.addCleanup(self._guest_cutoff.stop)
        self._sub_cutoff = patch(
            'orders.services.subscription_service.is_past_meal_cutoff',
            return_value=False,
        )
        self._sub_cutoff.start()
        self.addCleanup(self._sub_cutoff.stop)
        self._publish = patch(
            'orders.services.subscription_service.published_schedule_for_meal',
            return_value=object(),
        )
        self._publish.start()
        self.addCleanup(self._publish.stop)
        self._tm_serviceable = patch(
            'orders.services.test_meal.assert_serviceable',
            return_value=None,
        )
        self._tm_serviceable.start()
        self.addCleanup(self._tm_serviceable.stop)
        self._now_patcher = patch(
            'django.utils.timezone.now',
            return_value=self.now,
        )
        self._now_patcher.start()
        self.addCleanup(self._now_patcher.stop)
        self._period_now = patch(
            'orders.services.meal_orders_daily_summary.meal_off_business_now',
            return_value=self.now,
        )
        self._period_now.start()
        self.addCleanup(self._period_now.stop)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')

        self.customer_user = User.objects.create_user(
            username='summary_customer',
            email='summary_customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1712777001',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.token = Token.objects.create(user=self.customer_user)

        self.admin_user = User.objects.create_user(
            username='summary_admin',
            email='summary_admin@example.com',
            password='StrongPassword123',
            is_active=True,
            is_staff=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_token = Token.objects.create(user=self.admin_user)

        self.plan = MealCategory.objects.create(
            meal_name='Summary Plan',
            description='Plan',
            meal_thumbnail=make_test_image(),
            meal_period=MealCategory.MealPeriod.BOTH,
            total_price=Decimal('1800.00'),
            is_active=True,
            is_subscribable=True,
        )
        ensure_priced_delivery_slot(
            self.plan, self.today, 'lunch', price=Decimal('59.84')
        )
        ensure_priced_delivery_slot(
            self.plan, self.today, 'dinner', price=Decimal('70.00')
        )

        settings_obj = OrderWalletSettings.load()
        settings_obj.min_wallet_balance_to_order = Decimal('100.00')
        settings_obj.low_balance_reminder_threshold = Decimal('50.00')
        settings_obj.meal_stop_threshold = Decimal('20.00')
        settings_obj.test_meal_box_price = Decimal('10.00')
        settings_obj.test_meal_lifetime_quota = 5
        settings_obj.guest_meal_box_price = Decimal('10.00')
        settings_obj.guest_meal_monthly_limit = 10
        settings_obj.save()

        self.place = CustomerDeliveryPlace.objects.create(
            customer_profile=self.customer,
            label='Home',
            full_address='House 1',
            area='Agrabad',
            city='Chittagong',
            latitude=Decimal('22.330000'),
            longitude=Decimal('91.830000'),
        )

    def test_zero_counts_and_auth(self):
        denied = self.client.get('/api/v1/web/orders/meal-orders-daily-summary/')
        self.assertIn(
            denied.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        customer_denied = self.client.get(
            '/api/v1/web/orders/meal-orders-daily-summary/'
        )
        self.assertIn(
            customer_denied.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        resp = self.client.get('/api/v1/web/orders/meal-orders-daily-summary/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['date'], self.today.isoformat())
        self.assertEqual(resp.data['current_meal_period'], 'lunch')
        self.assertEqual(resp.data['test_meal_count'], 0)
        self.assertEqual(resp.data['guest_meal_count'], 0)
        self.assertTrue(resp.data['cancelled_orders_excluded'])
        self.assertIn('meal_period_ends_at', resp.data)

    def test_nonzero_counts_exclude_cancelled(self):
        create_test_meal_order(
            self.customer,
            service_date=self.today,
            meal_period='lunch',
            package_public_id=self.plan.public_id,
            address_public_id=self.place.public_id,
            idempotency_key='summary-tm-1',
        )
        create_test_meal_order(
            self.customer,
            service_date=self.today,
            meal_period='lunch',
            package_public_id=self.plan.public_id,
            address_public_id=self.place.public_id,
            idempotency_key='summary-tm-2',
        )
        cancelled_tm, _ = create_test_meal_order(
            self.customer,
            service_date=self.today,
            meal_period='lunch',
            package_public_id=self.plan.public_id,
            address_public_id=self.place.public_id,
            idempotency_key='summary-tm-cancelled',
        )
        transition_test_meal_order_status(
            cancelled_tm,
            to_status=TestMealOrder.OrderStatus.CANCELLED,
            reason='exclude me',
        )
        failed_tm, _ = create_test_meal_order(
            self.customer,
            service_date=self.today,
            meal_period='lunch',
            package_public_id=self.plan.public_id,
            address_public_id=self.place.public_id,
            idempotency_key='summary-tm-failed',
        )
        transition_test_meal_order_status(
            failed_tm,
            to_status=TestMealOrder.OrderStatus.FAILED,
            reason='exclude failed',
        )

        # Guest meals need an active subscriber with wallet funds.
        subscriber_user = User.objects.create_user(
            username='summary_subscriber',
            email='summary_subscriber@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        subscriber_user.groups.add(Group.objects.get(name='CUSTOMER'))
        subscriber = CustomerProfile.objects.create(
            user=subscriber_user,
            phone='1712777002',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        wallet = get_or_create_wallet(subscriber)
        credit_wallet(wallet, Decimal('1000.00'), note='fund')
        subscribe_customer(subscriber, self.plan, today=self.today)
        create_guest_meal_order(
            subscriber,
            service_date=self.today,
            meal_period='lunch',
            quantity=3,
            idempotency_key='summary-gm-1',
        )
        cancelled_gm, _ = create_guest_meal_order(
            subscriber,
            service_date=self.today,
            meal_period='lunch',
            quantity=2,
            idempotency_key='summary-gm-cancelled',
        )
        cancelled_gm.status = GuestMealOrder.Status.CANCELLED
        cancelled_gm.save(update_fields=['status', 'updated_at'])

        self.assertEqual(count_test_meals_for_period(self.today, 'lunch'), 2)
        self.assertEqual(count_guest_meals_for_period(self.today, 'lunch'), 1)

        payload = build_meal_orders_daily_summary(self.now)
        self.assertEqual(payload['test_meal_count'], 2)
        self.assertEqual(payload['guest_meal_count'], 1)
        self.assertEqual(payload['current_meal_period'], 'lunch')

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        resp = self.client.get('/api/v1/web/orders/meal-orders-daily-summary/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['test_meal_count'], 2)
        self.assertEqual(resp.data['guest_meal_count'], 1)
        # Guest count is order rows, not box quantity (3+2).
        self.assertNotEqual(resp.data['guest_meal_count'], 5)
