"""Tests for long low-balance meal-block auto-cancel."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from meals.models import MealCategory
from orders.models import (
    CustomerSubscription,
    LongMealBlockCancelRun,
    MealOffSettings,
    OrderWalletSettings,
    SubscriptionCancellation,
)
from orders.services.long_meal_block_cancel import (
    LONG_BLOCK_CANCEL_REASON,
    REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD,
    REVIEW_REASON_MISSING_PACKAGE,
    REVIEW_REASON_MISSING_PAYMENT,
    REVIEW_REASON_NULL_AMOUNT,
    REVIEW_REASON_SKIPPED_PAYMENT,
    REVIEW_REASON_UNRECOGNIZED_STATUS,
    run_long_meal_block_cancel_pass,
)
from orders.services.subscription_service import subscribe_customer
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import DeliveryFeePayment
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


def _aware(d: date, hour: int = 12) -> datetime:
    return datetime(d.year, d.month, d.day, hour, 0, 0, tzinfo=ZoneInfo('Asia/Dhaka'))


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='noreply@befood.test',
)
class LongMealBlockCancelServiceTests(TestCase):
    def setUp(self):
        self._publish_patcher = patch(
            'orders.services.subscription_service.published_schedule_for_meal',
            return_value=object(),
        )
        self._publish_patcher.start()
        self.addCleanup(self._publish_patcher.stop)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')

        self.admin_user = User.objects.create_user(
            username='lmb_admin',
            email='lmb_admin@example.com',
            password='StrongPassword123',
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        self.plan = MealCategory.objects.create(
            meal_name='Student Package',
            total_price=Decimal('2737.00'),
            meal_thumbnail=make_test_image('lmb_plan.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
            is_free_delivery=False,
        )

        meal_off = MealOffSettings.load()
        meal_off.timezone = 'Asia/Dhaka'
        meal_off.dinner_off_time = time(16, 0)
        meal_off.save()

        wallet_settings = OrderWalletSettings.load()
        wallet_settings.max_meal_block_days = 45
        wallet_settings.save()

        self.target_date = date(2026, 12, 9)
        self.gate_now = datetime(2026, 12, 9, 15, 0, tzinfo=ZoneInfo('Asia/Dhaka'))

    def _make_customer(self, suffix: str, *, phone: str) -> CustomerProfile:
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username=f'lmb_{suffix}',
            email=f'lmb_{suffix}@example.com',
            password='StrongPassword123',
            first_name=suffix.title(),
            is_active=True,
        )
        user.groups.add(customer_group)
        return CustomerProfile.objects.create(
            user=user,
            phone=phone,
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )

    def _subscribe(
        self,
        customer: CustomerProfile,
        *,
        method: str | None = CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
        meal: MealCategory | None = None,
        fund: Decimal = Decimal('700.00'),
    ) -> CustomerSubscription:
        plan = meal or self.plan
        wallet = get_or_create_wallet(customer)
        if wallet.balance < fund:
            credit_wallet(wallet, fund - wallet.balance)
        sub = subscribe_customer(customer, plan, today=self.target_date - timedelta(days=50))
        sub.delivery_fee_method = method
        sub.save(update_fields=['delivery_fee_method', 'updated_at'])
        return sub

    def _block(self, customer: CustomerProfile, *, days: int) -> None:
        blocked_from = self.target_date - timedelta(days=days - 1)
        customer.meal_service_blocked_low_balance = True
        customer.meal_service_blocked_at = _aware(blocked_from, 10)
        customer.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )

    def _payment(
        self,
        customer: CustomerProfile,
        *,
        status: str,
        amount: Decimal | None = Decimal('300.00'),
        year: int = 2026,
        month: int = 11,
    ) -> DeliveryFeePayment:
        return DeliveryFeePayment.objects.create(
            customer=customer,
            amount=amount,
            payment_year=year,
            payment_month=month,
            status=status,
            source=DeliveryFeePayment.Source.AUTOMATIC,
        )

    def test_settings_default_max_meal_block_days(self):
        OrderWalletSettings.objects.all().delete()
        settings_obj = OrderWalletSettings.load()
        self.assertEqual(settings_obj.max_meal_block_days, 45)
        self.assertEqual(settings_obj.min_wallet_balance_to_order, Decimal('500.00'))
        self.assertEqual(settings_obj.low_balance_reminder_threshold, Decimal('300.00'))
        self.assertEqual(settings_obj.meal_stop_threshold, Decimal('200.00'))

    def test_per_meal_46_day_cancels_once_wallet_unchanged(self):
        customer = self._make_customer('permeal', phone='1712000001')
        sub = self._subscribe(customer, method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
        wallet = get_or_create_wallet(customer)
        # Drop below meal-stop while keeping a known balance for the assertion.
        wallet.balance = Decimal('150.00')
        wallet.save(update_fields=['balance', 'updated_at'])
        balance_before = get_or_create_wallet(customer).balance
        self._block(customer, days=46)
        payment_count_before = DeliveryFeePayment.objects.count()

        first = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        second = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)

        sub.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(first.cancelled_count, 1)
        self.assertTrue(second.already_completed)
        self.assertEqual(sub.status, CustomerSubscription.Status.CANCELLED)
        self.assertEqual(sub.cancel_source, CustomerSubscription.CancelSource.SYSTEM)
        audit = SubscriptionCancellation.objects.get(subscription=sub)
        self.assertEqual(audit.reason_code, SubscriptionCancellation.ReasonCode.OTHER)
        self.assertEqual(audit.reason_text, LONG_BLOCK_CANCEL_REASON)
        self.assertFalse(customer.meal_service_blocked_low_balance)
        self.assertEqual(get_or_create_wallet(customer).balance, balance_before)
        self.assertEqual(DeliveryFeePayment.objects.count(), payment_count_before)

    def test_exact_45_days_and_not_blocked_stay_active(self):
        c1 = self._make_customer('exact', phone='1712000002')
        c2 = self._make_customer('noblock', phone='1712000003')
        s1 = self._subscribe(c1)
        s2 = self._subscribe(c2)
        self._block(c1, days=45)
        # c2 not blocked

        result = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        s1.refresh_from_db()
        s2.refresh_from_db()
        self.assertEqual(result.cancelled_count, 0)
        self.assertEqual(s1.status, CustomerSubscription.Status.ACTIVE)
        self.assertEqual(s2.status, CustomerSubscription.Status.ACTIVE)

    def test_fee_matrix_outcomes(self):
        free_plan = MealCategory.objects.create(
            meal_name='Free Delivery Plan',
            total_price=Decimal('2000.00'),
            meal_thumbnail=make_test_image('lmb_free.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
            is_free_delivery=True,
        )

        free_c = self._make_customer('free', phone='1712000010')
        per_c = self._make_customer('per', phone='1712000011')
        paid_c = self._make_customer('paid', phone='1712000012')
        unpaid_c = self._make_customer('unpaid', phone='1712000013')
        blank_c = self._make_customer('blank', phone='1712000014')
        missing_pay_c = self._make_customer('nopay', phone='1712000015')

        free_s = self._subscribe(
            free_c,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            meal=free_plan,
        )
        per_s = self._subscribe(per_c, method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
        paid_s = self._subscribe(paid_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        unpaid_s = self._subscribe(
            unpaid_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY
        )
        blank_s = self._subscribe(blank_c, method=None)
        missing_s = self._subscribe(
            missing_pay_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY
        )

        for c in (free_c, per_c, paid_c, unpaid_c, blank_c, missing_pay_c):
            self._block(c, days=46)

        self._payment(paid_c, status=DeliveryFeePayment.Status.PAID)
        self._payment(
            unpaid_c,
            status=DeliveryFeePayment.Status.PENDING,
            amount=Decimal('250.00'),
        )

        result = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)

        for sub in (free_s, per_s, paid_s):
            sub.refresh_from_db()
            self.assertEqual(sub.status, CustomerSubscription.Status.CANCELLED, sub.pk)

        for sub in (unpaid_s, blank_s, missing_s):
            sub.refresh_from_db()
            self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE, sub.pk)

        self.assertEqual(result.due_count, 1)
        self.assertEqual(result.due_rows[0].customer_id, unpaid_c.pk)
        self.assertGreaterEqual(result.manual_review_count, 2)
        review_by_id = {row.customer_id: row for row in result.manual_review_rows}
        self.assertEqual(
            review_by_id[blank_c.pk].review_reason,
            REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD,
        )
        self.assertEqual(
            review_by_id[missing_pay_c.pk].review_reason,
            REVIEW_REASON_MISSING_PAYMENT,
        )
        self.assertEqual(len(mail.outbox), 1)
        digest = mail.outbox[0]
        self.assertIn('due=1', digest.subject)
        self.assertIn(f'review={result.manual_review_count}', digest.subject)

    def test_manual_review_rows_one_per_reason_path(self):
        blank_c = self._make_customer('revblank', phone='1712000030')
        missing_c = self._make_customer('revmiss', phone='1712000031')
        skipped_c = self._make_customer('revskip', phone='1712000032')
        null_c = self._make_customer('revnull', phone='1712000033')
        weird_c = self._make_customer('revweird', phone='1712000034')
        package_c = self._make_customer('revpkg', phone='1712000035')

        broken_plan = MealCategory.objects.create(
            meal_name='Broken Free-Delivery Flag Plan',
            total_price=Decimal('2000.00'),
            meal_thumbnail=make_test_image('lmb_broken.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
            is_free_delivery=False,
        )

        self._subscribe(blank_c, method=None)
        self._subscribe(missing_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(skipped_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(null_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(weird_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(
            package_c,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            meal=broken_plan,
        )

        for c in (blank_c, missing_c, skipped_c, null_c, weird_c, package_c):
            self._block(c, days=50)

        self._payment(skipped_c, status=DeliveryFeePayment.Status.SKIPPED)
        self._payment(null_c, status=DeliveryFeePayment.Status.PENDING, amount=None)
        weird_pay = self._payment(
            weird_c, status=DeliveryFeePayment.Status.PENDING, amount=Decimal('90.00')
        )
        # Force an unrecognized status value for the matrix branch.
        DeliveryFeePayment.objects.filter(pk=weird_pay.pk).update(status='legacy_unknown')

        # meal_id is NOT NULL; hide is_free_delivery only on broken_plan.
        real_hasattr = hasattr

        def _hasattr_missing_free_delivery(obj, name):
            if name == 'is_free_delivery' and getattr(obj, 'pk', None) == broken_plan.pk:
                return False
            return real_hasattr(obj, name)

        with patch('builtins.hasattr', side_effect=_hasattr_missing_free_delivery):
            result = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)

        for c in (blank_c, missing_c, skipped_c, null_c, weird_c, package_c):
            sub = CustomerSubscription.objects.get(customer=c)
            self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE)

        self.assertEqual(result.cancelled_count, 0)
        self.assertEqual(result.due_count, 0)
        self.assertEqual(result.manual_review_count, 6)
        by_reason = {row.review_reason: row for row in result.manual_review_rows}
        self.assertEqual(
            by_reason[REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD].customer_id, blank_c.pk
        )
        self.assertEqual(
            by_reason[REVIEW_REASON_MISSING_PAYMENT].customer_id, missing_c.pk
        )
        self.assertEqual(
            by_reason[REVIEW_REASON_SKIPPED_PAYMENT].customer_id, skipped_c.pk
        )
        null_row = by_reason[REVIEW_REASON_NULL_AMOUNT]
        self.assertEqual(null_row.customer_id, null_c.pk)
        self.assertIsNone(null_row.last_payment_amount)
        self.assertEqual(null_row.block_days, 50)
        self.assertEqual(
            by_reason[REVIEW_REASON_UNRECOGNIZED_STATUS].customer_id, weird_c.pk
        )
        self.assertEqual(
            by_reason[REVIEW_REASON_MISSING_PACKAGE].customer_id, package_c.pk
        )
        self.assertIsNone(by_reason[REVIEW_REASON_MISSING_PACKAGE].is_free_delivery)
        self.assertEqual(len(mail.outbox), 1)
        html_body = mail.outbox[0].alternatives[0][0]
        self.assertIn('Manual review', html_body)
        self.assertIn(REVIEW_REASON_NULL_AMOUNT, html_body)
        self.assertIn('Block days', html_body)
        self.assertIn('50', html_body)
        self.assertIn('Review reason', html_body)

    def test_due_email_one_message_excludes_per_meal_and_free(self):
        free_plan = MealCategory.objects.create(
            meal_name='Free Plan 2',
            total_price=Decimal('2000.00'),
            meal_thumbnail=make_test_image('lmb_free2.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
            is_free_delivery=True,
        )
        u1 = self._make_customer('due1', phone='1712000020')
        u2 = self._make_customer('due2', phone='1712000021')
        per = self._make_customer('dueper', phone='1712000022')
        free = self._make_customer('duefree', phone='1712000023')

        self._subscribe(u1, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(u2, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(per, method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
        self._subscribe(
            free,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            meal=free_plan,
        )
        for c in (u1, u2, per, free):
            self._block(c, days=46)
        self._payment(u1, status=DeliveryFeePayment.Status.PENDING, amount=Decimal('100.00'))
        self._payment(u2, status=DeliveryFeePayment.Status.FAILED, amount=Decimal('200.00'))

        first = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(first.due_count, 2)
        self.assertIn('due=2', mail.outbox[0].subject)
        self.assertIn('review=0', mail.outbox[0].subject)
        body = mail.outbox[0].alternatives[0][0]
        self.assertIn('Due1', body)
        self.assertIn('Due2', body)
        self.assertIn('300.00', mail.outbox[0].body)  # total in plain text
        self.assertNotIn('Dueper', body)
        self.assertNotIn('Duefree', body)

        # Resume with email_state=sent does not send again
        run = LongMealBlockCancelRun.objects.get(target_date=self.target_date)
        run.status = LongMealBlockCancelRun.Status.FAILED
        run.email_state = LongMealBlockCancelRun.EmailState.SENT
        run.save(update_fields=['status', 'email_state', 'updated_at'])
        mail.outbox.clear()
        resumed = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        self.assertFalse(resumed.email_sent)
        self.assertEqual(len(mail.outbox), 0)

        # Empty due+review on a fresh date with only cancellable customers → no mail
        mail.outbox.clear()
        # Clear remaining blocked unpaid customers so they are not due on the next day.
        for c in (u1, u2):
            c.meal_service_blocked_low_balance = False
            c.meal_service_blocked_at = None
            c.save(
                update_fields=[
                    'meal_service_blocked_low_balance',
                    'meal_service_blocked_at',
                    'updated_at',
                ]
            )
        next_now = self.gate_now + timedelta(days=1)
        only_per = self._make_customer('onlyper', phone='1712000024')
        self._subscribe(only_per, method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
        # Block relative to next_now's business date (target_date + 1).
        only_per.meal_service_blocked_low_balance = True
        only_per.meal_service_blocked_at = _aware(self.target_date - timedelta(days=44), 10)
        only_per.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )
        empty = run_long_meal_block_cancel_pass(now_local=next_now, force=True)
        self.assertEqual(empty.due_count, 0)
        self.assertEqual(empty.manual_review_count, 0)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(empty.email_state, LongMealBlockCancelRun.EmailState.NOT_REQUIRED)

    def test_digest_due_and_review_sections_exclude_cancelled(self):
        free_plan = MealCategory.objects.create(
            meal_name='Free Plan Digest',
            total_price=Decimal('2000.00'),
            meal_thumbnail=make_test_image('lmb_free_digest.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
            is_free_delivery=True,
        )
        due_c = self._make_customer('mixdue', phone='1712000040')
        review_c = self._make_customer('mixrev', phone='1712000041')
        per_c = self._make_customer('mixper', phone='1712000042')
        free_c = self._make_customer('mixfree', phone='1712000043')

        self._subscribe(due_c, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        self._subscribe(review_c, method=None)
        self._subscribe(per_c, method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
        self._subscribe(
            free_c,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            meal=free_plan,
        )
        for c in (due_c, review_c, per_c, free_c):
            self._block(c, days=46)
        self._payment(due_c, status=DeliveryFeePayment.Status.PENDING, amount=Decimal('175.00'))

        result = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)

        self.assertEqual(result.due_count, 1)
        self.assertEqual(result.manual_review_count, 1)
        self.assertEqual(result.cancelled_count, 2)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn('due=1', msg.subject)
        self.assertIn('review=1', msg.subject)
        html_body = msg.alternatives[0][0]
        plain = msg.body
        self.assertIn('Mixdue', html_body)
        self.assertIn('Mixrev', html_body)
        self.assertIn(REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD, html_body)
        self.assertIn('175.00', plain)
        # Due total must not include review rows; cancelled names stay out.
        self.assertNotIn('Mixper', html_body)
        self.assertNotIn('Mixfree', html_body)
        self.assertNotIn('Mixrev', plain.split('Manual review')[0])

    def test_review_only_digest_sent_once_then_idempotent(self):
        r1 = self._make_customer('revonly1', phone='1712000050')
        r2 = self._make_customer('revonly2', phone='1712000051')
        self._subscribe(r1, method=None)
        self._subscribe(r2, method=CustomerSubscription.DeliveryFeeMethod.MONTHLY)
        for c in (r1, r2):
            self._block(c, days=47)

        first = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        self.assertEqual(first.due_count, 0)
        self.assertEqual(first.manual_review_count, 2)
        self.assertTrue(first.email_sent)
        self.assertEqual(first.email_state, LongMealBlockCancelRun.EmailState.SENT)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('due=0', mail.outbox[0].subject)
        self.assertIn('review=2', mail.outbox[0].subject)
        html_body = mail.outbox[0].alternatives[0][0]
        self.assertIn('Revonly1', html_body)
        self.assertIn('Revonly2', html_body)
        self.assertIn(REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD, html_body)
        self.assertIn(REVIEW_REASON_MISSING_PAYMENT, html_body)

        first_log = first.as_log_dict()
        self.assertEqual(first_log['due_count'], 0)
        self.assertEqual(first_log['manual_review_count'], 2)
        self.assertTrue(first_log['email_sent'])
        self.assertEqual(first_log['email_state'], LongMealBlockCancelRun.EmailState.SENT)

        mail.outbox.clear()
        second = run_long_meal_block_cancel_pass(now_local=self.gate_now, force=True)
        self.assertTrue(second.already_completed)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(second.email_state, LongMealBlockCancelRun.EmailState.SENT)

        payload = second.as_log_dict()
        self.assertEqual(payload['due_count'], 0)
        self.assertEqual(payload['manual_review_count'], 2)
        self.assertFalse(payload['email_sent'])
        self.assertEqual(payload['email_state'], LongMealBlockCancelRun.EmailState.SENT)

    def test_management_command_review_only_log_line(self):
        customer = self._make_customer('cmdrev', phone='1712000060')
        self._subscribe(customer, method=None)
        self._block(customer, days=46)

        from io import StringIO

        out = StringIO()
        with patch(
            'orders.services.long_meal_block_cancel.meal_off_business_now',
            return_value=self.gate_now,
        ):
            call_command('cancel_long_meal_block_subscriptions', '--force', stdout=out)
        line = out.getvalue()
        self.assertIn('due=0', line)
        self.assertIn('manual_review=1', line)
        self.assertIn('email_sent=True', line)
        self.assertIn(f'email_state={LongMealBlockCancelRun.EmailState.SENT}', line)
        self.assertEqual(len(mail.outbox), 1)


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class LongMealBlockCancelScheduleTests(TestCase):
    def setUp(self):
        self._publish_patcher = patch(
            'orders.services.subscription_service.published_schedule_for_meal',
            return_value=object(),
        )
        self._publish_patcher.start()
        self.addCleanup(self._publish_patcher.stop)

        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.customer_user = User.objects.create_user(
            username='lmb_sched',
            email='lmb_sched@example.com',
            password='StrongPassword123',
            first_name='Sched',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1712000099',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.plan = MealCategory.objects.create(
            meal_name='Sched Plan',
            total_price=Decimal('2737.00'),
            meal_thumbnail=make_test_image('lmb_sched.jpg'),
            meal_type=MealCategory.MealType.MONTHLY,
            meal_period=MealCategory.MealPeriod.BOTH,
            is_active=True,
            is_subscribable=True,
        )
        meal_off = MealOffSettings.load()
        meal_off.timezone = 'Asia/Dhaka'
        meal_off.dinner_off_time = time(16, 0)
        meal_off.save()
        OrderWalletSettings.load()
        self.target = date(2026, 12, 9)

    def _setup_eligible(self):
        wallet = get_or_create_wallet(self.customer)
        credit_wallet(wallet, Decimal('700.00'))
        sub = subscribe_customer(self.customer, self.plan, today=self.target - timedelta(days=60))
        sub.delivery_fee_method = CustomerSubscription.DeliveryFeeMethod.PER_MEAL
        sub.save(update_fields=['delivery_fee_method', 'updated_at'])
        blocked_from = self.target - timedelta(days=45)
        self.customer.meal_service_blocked_low_balance = True
        self.customer.meal_service_blocked_at = _aware(blocked_from)
        self.customer.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )
        return sub

    def test_schedule_gate_and_no_backfill(self):
        sub = self._setup_eligible()
        before = datetime(2026, 12, 9, 14, 59, tzinfo=ZoneInfo('Asia/Dhaka'))
        at_gate = datetime(2026, 12, 9, 15, 0, tzinfo=ZoneInfo('Asia/Dhaka'))

        r0 = run_long_meal_block_cancel_pass(now_local=before)
        self.assertTrue(r0.skipped_before_gate)
        sub.refresh_from_db()
        self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE)
        self.assertEqual(len(mail.outbox), 0)

        r1 = run_long_meal_block_cancel_pass(now_local=at_gate)
        sub.refresh_from_db()
        self.assertEqual(r1.cancelled_count, 1)
        self.assertEqual(sub.status, CustomerSubscription.Status.CANCELLED)

        # Second same-day invocation: no further cancel/email
        mail.outbox.clear()
        r2 = run_long_meal_block_cancel_pass(now_local=at_gate)
        self.assertTrue(r2.already_completed)
        self.assertEqual(len(mail.outbox), 0)

        # Dinner off change to 18:30 → gate 17:30
        LongMealBlockCancelRun.objects.all().delete()
        CustomerSubscription.objects.filter(pk=sub.pk).update(
            status=CustomerSubscription.Status.ACTIVE,
            cancelled_at=None,
            cancel_effective_on=None,
            cancel_source=None,
        )
        SubscriptionCancellation.objects.filter(subscription_id=sub.pk).delete()
        self.customer.meal_service_blocked_low_balance = True
        self.customer.meal_service_blocked_at = _aware(self.target - timedelta(days=45))
        self.customer.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )
        meal_off = MealOffSettings.load()
        meal_off.dinner_off_time = time(18, 30)
        meal_off.save()

        mid = datetime(2026, 12, 9, 15, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        later = datetime(2026, 12, 9, 17, 30, tzinfo=ZoneInfo('Asia/Dhaka'))
        r3 = run_long_meal_block_cancel_pass(now_local=mid)
        self.assertTrue(r3.skipped_before_gate)
        sub.refresh_from_db()
        self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE)

        r4 = run_long_meal_block_cancel_pass(now_local=later)
        sub.refresh_from_db()
        self.assertEqual(r4.cancelled_count, 1)
        self.assertEqual(sub.status, CustomerSubscription.Status.CANCELLED)

        # Missed yesterday not backfilled while before today's gate
        LongMealBlockCancelRun.objects.all().delete()
        CustomerSubscription.objects.filter(pk=sub.pk).update(
            status=CustomerSubscription.Status.ACTIVE,
            cancelled_at=None,
            cancel_effective_on=None,
            cancel_source=None,
        )
        SubscriptionCancellation.objects.filter(subscription_id=sub.pk).delete()
        self.customer.meal_service_blocked_low_balance = True
        self.customer.meal_service_blocked_at = _aware(self.target - timedelta(days=50))
        self.customer.save(
            update_fields=[
                'meal_service_blocked_low_balance',
                'meal_service_blocked_at',
                'updated_at',
            ]
        )
        meal_off.dinner_off_time = time(16, 0)
        meal_off.save()
        # Next day before gate — should not cancel for yesterday or today
        next_before = datetime(2026, 12, 10, 14, 0, tzinfo=ZoneInfo('Asia/Dhaka'))
        r5 = run_long_meal_block_cancel_pass(now_local=next_before)
        self.assertTrue(r5.skipped_before_gate)
        sub.refresh_from_db()
        self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE)
        self.assertFalse(
            LongMealBlockCancelRun.objects.filter(target_date=date(2026, 12, 9)).exists()
        )

    def test_management_command_respects_gate(self):
        self._setup_eligible()
        before = datetime(2026, 12, 9, 14, 59, tzinfo=ZoneInfo('Asia/Dhaka'))
        with patch(
            'orders.services.long_meal_block_cancel.meal_off_business_now',
            return_value=before,
        ):
            call_command('cancel_long_meal_block_subscriptions')
        self.customer.refresh_from_db()
        sub = CustomerSubscription.objects.get(customer=self.customer)
        self.assertEqual(sub.status, CustomerSubscription.Status.ACTIVE)


@override_settings(MEDIA_ROOT='test_media')
class OrderWalletMaxMealBlockDaysApiTests(APITestCase):
    def setUp(self):
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin = User.objects.create_user(
            username='lmb_settings_admin',
            email='lmb_settings_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin, is_verified=True)
        self.token = Token.objects.create(user=self.admin)
        self.url = '/api/v1/web/orders/order-wallet-settings/'
        OrderWalletSettings.load()

    def _auth(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def test_get_default_and_patch_days(self):
        OrderWalletSettings.objects.all().delete()
        self._auth()
        get_resp = self.client.get(self.url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.data['max_meal_block_days'], 45)

        patched = self.client.patch(self.url, {'max_meal_block_days': 30}, format='json')
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.data['max_meal_block_days'], 30)
        self.assertEqual(OrderWalletSettings.load().max_meal_block_days, 30)

    def test_reject_zero_leaves_value_unchanged(self):
        self._auth()
        before = OrderWalletSettings.load().max_meal_block_days
        resp = self.client.patch(self.url, {'max_meal_block_days': 0}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(OrderWalletSettings.load().max_meal_block_days, before)

    def test_days_only_patch_keeps_money_order(self):
        self._auth()
        settings_obj = OrderWalletSettings.load()
        settings_obj.min_wallet_balance_to_order = Decimal('500.00')
        settings_obj.low_balance_reminder_threshold = Decimal('300.00')
        settings_obj.meal_stop_threshold = Decimal('200.00')
        settings_obj.save()
        resp = self.client.patch(self.url, {'max_meal_block_days': 60}, format='json')
        self.assertEqual(resp.status_code, 200)
        after = OrderWalletSettings.load()
        self.assertEqual(after.max_meal_block_days, 60)
        self.assertEqual(after.min_wallet_balance_to_order, Decimal('500.00'))
        self.assertEqual(after.low_balance_reminder_threshold, Decimal('300.00'))
        self.assertEqual(after.meal_stop_threshold, Decimal('200.00'))
