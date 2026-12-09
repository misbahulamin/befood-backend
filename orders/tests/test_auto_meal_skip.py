"""Tests for automatic low-balance meal-skip cron."""

from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from meals.models import MealCategory
from orders.api.serializers import OrderDeliverySerializer
from orders.api.subscription_serializers import SubscriptionDeliverySerializer
from orders.models import AutoMealSkipRun, MealOffSettings, OrderDelivery, OrderWalletSettings
from orders.services.auto_meal_delivery import (
    eligible_delivery_queryset,
    run_auto_delivery,
)
from orders.services.auto_meal_skip import (
    LOW_BALANCE_SKIP_NOTE,
    compute_skip_gate_datetime,
    eligible_skip_queryset,
    is_at_or_after_skip_gate,
    run_auto_meal_skip,
)
from orders.services.meal_off import customer_meal_off
from orders.services.order_service import create_meal_order
from orders.tests.test_meal_delivery_wallet_payment import ensure_priced_delivery_slot
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import DeliveryFeePayment, WalletTransaction
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    AUTO_MEAL_SKIP_ENABLED=True,
    AUTO_MEAL_DELIVERY_ENABLED=True,
    MEAL_DELIVERY_WALLET_CHARGE_ENABLED=True,
)
class AutoMealSkipTests(TestCase):
    def setUp(self):
        self._publish_patcher = patch(
            'orders.services.order_service.published_schedule_for_meal',
            return_value=object(),
        )
        self._publish_patcher.start()
        self.addCleanup(self._publish_patcher.stop)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')

        self.customer_user = User.objects.create_user(
            username='auto_skip_customer',
            email='auto_skip_customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1713333101',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        Token.objects.create(user=self.customer_user)

        self.customer_user_b = User.objects.create_user(
            username='auto_skip_customer_b',
            email='auto_skip_customer_b@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user_b.groups.add(customer_group)
        self.customer_profile_b = CustomerProfile.objects.create(
            user=self.customer_user_b,
            phone='1713333102',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )

        self.admin_user = User.objects.create_user(
            username='auto_skip_admin',
            email='auto_skip_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        Token.objects.create(user=self.admin_user)

        self.daily_lunch = MealCategory.objects.create(
            meal_name='Skip Lunch Pack',
            total_price=Decimal('65.00'),
            meal_thumbnail=make_test_image('skip_lunch.jpg'),
            meal_type=MealCategory.MealType.DAILY,
            meal_period=MealCategory.MealPeriod.LUNCH,
            is_active=True,
        )
        self.daily_both = MealCategory.objects.create(
            meal_name='Skip Both Pack',
            total_price=Decimal('130.00'),
            meal_thumbnail=make_test_image('skip_both.jpg'),
            meal_type=MealCategory.MealType.DAILY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
        )

        settings_obj = OrderWalletSettings.load()
        settings_obj.min_wallet_balance_to_order = Decimal('0.00')
        settings_obj.save()

        meal_off = MealOffSettings.load()
        meal_off.timezone = 'Asia/Dhaka'
        meal_off.lunch_off_time = time(2, 0)
        meal_off.dinner_off_time = time(16, 0)
        meal_off.save()

        self.wallet = get_or_create_wallet(self.customer_profile)
        credit_wallet(self.wallet, Decimal('500.00'))
        self.wallet_b = get_or_create_wallet(self.customer_profile_b)
        credit_wallet(self.wallet_b, Decimal('500.00'))
        self.service_date = date(2026, 8, 5)
        self.slot_price = Decimal('62.00')
        self.tz = ZoneInfo('Asia/Dhaka')

    def _order_lunch(self, profile):
        with patch(
            'orders.services.order_duration.timezone.localdate',
            return_value=self.service_date,
        ):
            order = create_meal_order(profile, self.daily_lunch)
        delivery = order.deliveries.get()
        ensure_priced_delivery_slot(
            order.meal,
            delivery.service_date,
            delivery.meal_period,
            price=self.slot_price,
        )
        return order, delivery

    def _order_both(self, profile):
        with patch(
            'orders.services.order_duration.timezone.localdate',
            return_value=self.service_date,
        ):
            order = create_meal_order(profile, self.daily_both)
        for delivery in order.deliveries.all():
            ensure_priced_delivery_slot(
                order.meal,
                delivery.service_date,
                delivery.meal_period,
                price=(
                    self.slot_price
                    if delivery.meal_period == 'lunch'
                    else Decimal('38.00')
                ),
            )
        lunch = order.deliveries.get(meal_period=OrderDelivery.MealPeriod.LUNCH)
        dinner = order.deliveries.get(meal_period=OrderDelivery.MealPeriod.DINNER)
        return order, lunch, dinner

    def _block(self, profile, *, blocked=True):
        profile.meal_service_blocked_low_balance = blocked
        profile.meal_service_blocked_at = timezone.now() if blocked else None
        profile.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )

    def test_gate_lunch_ten_minutes_after_cutoff(self):
        due, service_date, gate = is_at_or_after_skip_gate(
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            service_date=self.service_date,
            now_local=datetime(2026, 8, 5, 2, 10, tzinfo=self.tz),
        )
        self.assertTrue(due)
        self.assertEqual(service_date, self.service_date)
        self.assertEqual(gate, datetime(2026, 8, 5, 2, 10, tzinfo=self.tz))

        before, _, _ = is_at_or_after_skip_gate(
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            service_date=self.service_date,
            now_local=datetime(2026, 8, 5, 2, 9, tzinfo=self.tz),
        )
        self.assertFalse(before)

    def test_gate_dinner_and_admin_cutoff_change(self):
        gate = compute_skip_gate_datetime(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
        )
        self.assertEqual(gate, datetime(2026, 8, 5, 16, 10, tzinfo=self.tz))

        meal_off = MealOffSettings.load()
        meal_off.dinner_off_time = time(17, 0)
        meal_off.save()
        gate2 = compute_skip_gate_datetime(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
        )
        self.assertEqual(gate2, datetime(2026, 8, 5, 17, 10, tzinfo=self.tz))

    def test_blocked_scheduled_lunch_is_system_skipped(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)
        balance_before = self.wallet.balance
        txn_before = WalletTransaction.objects.filter(wallet=self.wallet).count()
        fee_before = DeliveryFeePayment.objects.count()

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        delivery.refresh_from_db()
        self.wallet.refresh_from_db()
        self.assertEqual(result.skipped, 1)
        self.assertEqual(result.failed, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(delivery.skip_source, OrderDelivery.SkipSource.SYSTEM)
        self.assertEqual(delivery.note, LOW_BALANCE_SKIP_NOTE)
        self.assertEqual(self.wallet.balance, balance_before)
        self.assertEqual(
            WalletTransaction.objects.filter(wallet=self.wallet).count(),
            txn_before,
        )
        self.assertEqual(DeliveryFeePayment.objects.count(), fee_before)

    def test_blocked_scheduled_dinner_is_system_skipped(self):
        _order, _lunch, dinner = self._order_both(self.customer_profile)
        self._block(self.customer_profile)

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.DINNER,
            force=True,
            acquire_lock=False,
        )

        dinner.refresh_from_db()
        self.assertEqual(result.skipped, 1)
        self.assertEqual(dinner.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(dinner.skip_source, OrderDelivery.SkipSource.SYSTEM)
        self.assertEqual(dinner.note, LOW_BALANCE_SKIP_NOTE)

    def test_before_gate_does_not_mutate(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=False,
            acquire_lock=False,
            now_local=datetime(2026, 8, 5, 2, 5, tzinfo=self.tz),
        )

        delivery.refresh_from_db()
        self.assertTrue(result.skipped_before_gate)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SCHEDULED)
        self.assertFalse(
            AutoMealSkipRun.objects.filter(
                service_date=self.service_date,
                meal_period=OrderDelivery.MealPeriod.LUNCH,
            ).exists()
        )

    def test_cleared_block_preserves_scheduled(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile, blocked=False)

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        delivery.refresh_from_db()
        self.assertEqual(result.candidate_count, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SCHEDULED)

    def test_customer_meal_off_not_retagged(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        now = datetime(2026, 8, 4, 12, 0, tzinfo=self.tz)
        with patch('orders.services.meal_off.meal_off_business_now', return_value=now):
            customer_meal_off(delivery, self.customer_user)
        delivery.refresh_from_db()
        self.assertEqual(delivery.skip_source, OrderDelivery.SkipSource.CUSTOMER)
        customer_note = delivery.note

        self._block(self.customer_profile)
        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        delivery.refresh_from_db()
        self.assertEqual(result.candidate_count, 0)
        self.assertEqual(delivery.skip_source, OrderDelivery.SkipSource.CUSTOMER)
        self.assertEqual(delivery.note, customer_note)
        self.assertNotEqual(delivery.note, LOW_BALANCE_SKIP_NOTE)

    def test_terminal_statuses_untouched(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        delivery.status = OrderDelivery.DeliveryStatus.DELIVERED
        delivery.marked_at = timezone.now()
        delivery.save(update_fields=['status', 'marked_at', 'updated_at'])
        self._block(self.customer_profile)

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )
        delivery.refresh_from_db()
        self.assertEqual(result.candidate_count, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.DELIVERED)

    def test_lunch_pass_does_not_skip_dinner(self):
        _order, lunch, dinner = self._order_both(self.customer_profile)
        self._block(self.customer_profile)

        result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        lunch.refresh_from_db()
        dinner.refresh_from_db()
        self.assertEqual(result.skipped, 1)
        self.assertEqual(lunch.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(dinner.status, OrderDelivery.DeliveryStatus.SCHEDULED)

    def test_idempotent_second_run(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)

        first = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )
        second = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        delivery.refresh_from_db()
        self.assertEqual(first.skipped, 1)
        self.assertTrue(second.already_completed)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(delivery.note, LOW_BALANCE_SKIP_NOTE)
        self.assertEqual(
            AutoMealSkipRun.objects.filter(
                service_date=self.service_date,
                meal_period=OrderDelivery.MealPeriod.LUNCH,
                status=AutoMealSkipRun.Status.COMPLETED,
            ).count(),
            1,
        )

    def test_disabled_setting_noops(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)

        with override_settings(AUTO_MEAL_SKIP_ENABLED=False):
            result = run_auto_meal_skip(
                service_date=self.service_date,
                meal_period=OrderDelivery.MealPeriod.LUNCH,
                force=True,
                acquire_lock=False,
            )

        delivery.refresh_from_db()
        self.assertTrue(result.disabled)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SCHEDULED)

    def test_auto_delivery_excludes_blocked_and_skips_system_skipped(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)
        balance_before = self.wallet.balance

        qs = eligible_delivery_queryset(
            self.service_date, OrderDelivery.MealPeriod.LUNCH
        )
        self.assertFalse(qs.filter(pk=delivery.pk).exists())
        self.assertTrue(
            eligible_skip_queryset(
                self.service_date, OrderDelivery.MealPeriod.LUNCH
            ).filter(pk=delivery.pk).exists()
        )

        skip_result = run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )
        self.assertEqual(skip_result.skipped, 1)

        deliver_result = run_auto_delivery(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            acquire_lock=False,
        )
        delivery.refresh_from_db()
        self.wallet.refresh_from_db()
        self.assertEqual(deliver_result.candidate_count, 0)
        self.assertEqual(deliver_result.delivered, 0)
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(self.wallet.balance, balance_before)

    def test_history_serializers_expose_skip_fields(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)
        run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )
        delivery.refresh_from_db()

        mobile_payload = OrderDeliverySerializer(delivery).data
        self.assertEqual(mobile_payload['status'], 'skipped')
        self.assertEqual(mobile_payload['skip_source'], 'system')
        self.assertEqual(mobile_payload['note'], LOW_BALANCE_SKIP_NOTE)

        admin_payload = SubscriptionDeliverySerializer(delivery).data
        self.assertEqual(admin_payload['status'], 'skipped')
        self.assertEqual(admin_payload['skip_source'], 'system')
        self.assertEqual(admin_payload['note'], LOW_BALANCE_SKIP_NOTE)

    def test_management_command_force_dry_run_and_idempotent(self):
        _order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)

        call_command(
            'auto_skip_low_balance_meals',
            meal_period='lunch',
            date='2026-08-05',
            dry_run=True,
            force=True,
            no_lock=True,
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SCHEDULED)

        call_command(
            'auto_skip_low_balance_meals',
            meal_period='lunch',
            date='2026-08-05',
            force=True,
            no_lock=True,
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(delivery.note, LOW_BALANCE_SKIP_NOTE)

        call_command(
            'auto_skip_low_balance_meals',
            meal_period='lunch',
            date='2026-08-05',
            force=True,
            no_lock=True,
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, OrderDelivery.DeliveryStatus.SKIPPED)
        self.assertEqual(
            AutoMealSkipRun.objects.filter(
                service_date=self.service_date,
                meal_period=OrderDelivery.MealPeriod.LUNCH,
            ).count(),
            1,
        )

    def test_api_order_detail_shows_low_balance_skip_note(self):
        order, delivery = self._order_lunch(self.customer_profile)
        self._block(self.customer_profile)
        run_auto_meal_skip(
            service_date=self.service_date,
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            force=True,
            acquire_lock=False,
        )

        client = APIClient()
        client.credentials(
            HTTP_AUTHORIZATION=f'Token {Token.objects.get(user=self.customer_user).key}'
        )
        response = client.get(f'/orders/{order.public_id}/')
        self.assertEqual(response.status_code, 200)
        deliveries = response.data.get('deliveries') or []
        row = next(d for d in deliveries if str(d['public_id']) == str(delivery.public_id))
        self.assertEqual(row['status'], 'skipped')
        self.assertEqual(row['note'], LOW_BALANCE_SKIP_NOTE)
        self.assertEqual(row['skip_source'], 'system')
