"""Integration checklist coverage for automated monthly delivery-fee billing."""

from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from delivery_zones.models import DeliveryLocation, DeliverySubLocation, DeliveryZone
from meals.models import (
    MealCategory,
    MealCycle,
    MealCyclePlan,
    MonthlyMenuSchedule,
    MonthlyMenuSlot,
)
from orders.models import CustomerSubscription, OrderDelivery
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import DeliveryFeePayment, WalletTransaction
from wallet.services.delivery_fee import DeliveryFeeAlreadyPaidError, charge_delivery_fee
from wallet.services.delivery_fee_settings import (
    ensure_delivery_fee_defaults,
    update_delivery_fee_settings,
)
from wallet.services.ledger import credit_wallet, debit_wallet, get_or_create_wallet
from wallet.services.monthly_delivery_fee_billing import (
    REASON_FREE_DELIVERY,
    REASON_INSUFFICIENT_RESIDUAL,
    REASON_MISSING_METHOD,
    REASON_NO_CURRENT_MONTH_MEAL,
    REASON_NOT_MONTHLY,
    attempt_monthly_delivery_fee_billing,
    compute_first_month_prorated_amount,
    customer_has_successful_meal_in_month,
    is_first_ever_subscription,
    process_monthly_delivery_fee_billing_batch,
    schedule_pending_billing_retries_after_recharge,
)


def _meal_image(name: str) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new('RGB', (10, 10), color='red').save(buffer, format='JPEG')
    return SimpleUploadedFile(
        f'{name}.jpg', buffer.getvalue(), content_type='image/jpeg'
    )


def _make_meal(name='Billing Package', period=MealCategory.MealPeriod.LUNCH):
    return MealCategory.objects.create(
        meal_name=name,
        total_price=Decimal('2737.00'),
        meal_thumbnail=_meal_image(name.lower().replace(' ', '-')),
        meal_type=MealCategory.MealType.MONTHLY,
        meal_period=period,
        is_active=True,
        is_subscribable=True,
    )


def _make_customer(username='bill_cust', phone='1712000001'):
    user = User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='StrongPassword123',
        first_name='Bill',
        last_name='Customer',
    )
    group, _ = Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(group)
    profile = CustomerProfile.objects.create(
        user=user,
        phone=phone,
        occupation=CustomerProfile.Occupation.STUDENT,
        is_bachelor=True,
        is_email_verified=True,
    )
    return user, profile


def _make_admin(username='bill_admin'):
    user = User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='StrongPassword123',
        first_name='Admin',
        is_active=True,
    )
    group, _ = Group.objects.get_or_create(name='ADMIN')
    user.groups.add(group)
    return user, AdminProfile.objects.create(user=user, is_verified=True)


def _attach_sub_location(customer: CustomerProfile, code: str = 'bill-zone'):
    zone = DeliveryZone.objects.create(name=f'Zone {code}', code=code, priority=1)
    location = DeliveryLocation.objects.create(
        name=f'Loc {code}', zone=zone, priority=1
    )
    sub = DeliverySubLocation.objects.create(
        name=f'Sub {code}', location=location, priority=1
    )
    customer.delivery_sub_location = sub
    customer.save(update_fields=['delivery_sub_location'])
    return sub


def _make_subscription(
    customer,
    meal,
    *,
    method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
    period='lunch',
    quantity=1,
    started_on=None,
    status=CustomerSubscription.Status.ACTIVE,
):
    return CustomerSubscription.objects.create(
        customer=customer,
        meal=meal,
        meal_name_snapshot=meal.meal_name,
        meal_period_snapshot=period,
        quantity=quantity,
        status=status,
        started_on=started_on or date(2026, 1, 1),
        delivery_fee_method=method,
        delivery_fee_amount_snapshot=(
            Decimal('200.00')
            if method == CustomerSubscription.DeliveryFeeMethod.MONTHLY
            else Decimal('20.00')
        ),
        delivery_fee_rule_code_snapshot=(
            'monthly_lunch'
            if method == CustomerSubscription.DeliveryFeeMethod.MONTHLY
            else 'per_meal'
        ),
    )


def _charged_subscription_meal(
    subscription,
    wallet,
    *,
    service_date,
    amount=Decimal('100.00'),
    meal_period=OrderDelivery.MealPeriod.LUNCH,
):
    """Create a charged subscription meal delivery linked to a meal wallet debit."""
    txn = debit_wallet(
        wallet,
        amount,
        type=WalletTransaction.Type.PAYMENT,
        status=WalletTransaction.Status.COMPLETED,
        note=f'meal {service_date.isoformat()}',
        metadata={'purpose': 'meal_delivery'},
    )
    return OrderDelivery.objects.create(
        subscription=subscription,
        service_date=service_date,
        meal_period=meal_period,
        status=OrderDelivery.DeliveryStatus.DELIVERED,
        payment_status=OrderDelivery.PaymentStatus.CHARGED,
        charged_amount=amount,
        wallet_transaction=txn,
    )


def _ensure_priced_slot(meal, service_date, meal_period, price=Decimal('850.00')):
    """Published menu slot so next_eligible_meal_price can resolve residual."""
    cycle, _ = MealCycle.objects.get_or_create(
        year=service_date.year, month=service_date.month
    )
    plan, created = MealCyclePlan.objects.get_or_create(
        cycle=cycle,
        meal_category=meal,
        defaults={
            'status': MealCyclePlan.Status.FINALIZED,
            'finalized_at': timezone.now(),
            'snapshot_total_cost': Decimal('50.00'),
            'snapshot_per_meal_rate': Decimal('50.00'),
        },
    )
    if not created and plan.status != MealCyclePlan.Status.FINALIZED:
        plan.status = MealCyclePlan.Status.FINALIZED
        plan.finalized_at = timezone.now()
        plan.snapshot_total_cost = Decimal('50.00')
        plan.snapshot_per_meal_rate = Decimal('50.00')
        plan.save()
    schedule, _ = MonthlyMenuSchedule.objects.get_or_create(
        plan=plan,
        defaults={
            'status': MonthlyMenuSchedule.Status.PUBLISHED,
            'published_at': timezone.now(),
        },
    )
    if schedule.status != MonthlyMenuSchedule.Status.PUBLISHED:
        schedule.status = MonthlyMenuSchedule.Status.PUBLISHED
        schedule.published_at = timezone.now()
        schedule.save(update_fields=['status', 'published_at', 'updated_at'])
    slot, _ = MonthlyMenuSlot.objects.update_or_create(
        schedule=schedule,
        service_date=service_date,
        meal_period=meal_period,
        defaults={
            'final_meal_price_snapshot': price,
            'ingredient_cost_snapshot': Decimal('20.00'),
            'operational_cost_snapshot': Decimal('31.00'),
            'profit_snapshot': Decimal('2.00'),
        },
    )
    return slot


def _schedule_expensive_next_meal(sub, meal, price=Decimal('850.00')):
    service_date = timezone.localdate() + timedelta(days=1)
    _ensure_priced_slot(meal, service_date, OrderDelivery.MealPeriod.LUNCH, price)
    return OrderDelivery.objects.create(
        subscription=sub,
        service_date=service_date,
        meal_period=OrderDelivery.MealPeriod.LUNCH,
        status=OrderDelivery.DeliveryStatus.SCHEDULED,
    )


@override_settings(
    MEDIA_ROOT='test_media',
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class MonthlyBillingAutomationTests(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()
        update_delivery_fee_settings(
            automation_enabled=True,
            billing_start_day=1,
            billing_end_day=28,
            min_wallet_balance_for_fee=Decimal('100.00'),
        )
        self.user, self.customer = _make_customer()
        _attach_sub_location(self.customer)
        self.meal = _make_meal()
        self.admin_user, self.admin = _make_admin()
        self.wallet = get_or_create_wallet(self.customer)
        credit_wallet(
            self.wallet,
            Decimal('1000.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='seed',
        )
        self.wallet.refresh_from_db()

    def test_automated_window_charge_pays_once(self):
        sub = _make_subscription(self.customer, self.meal)
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 5)
        )
        with self.captureOnCommitCallbacks(execute=True):
            payment, paid = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.PAID)
        self.assertEqual(payment.amount, Decimal('200.00'))

        payment2, paid2 = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid2)
        self.assertEqual(payment2.pk, payment.pk)
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            1,
        )

    def test_batch_double_run_idempotent(self):
        sub = _make_subscription(self.customer, self.meal)
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 5)
        )
        stats1 = process_monthly_delivery_fee_billing_batch(
            payment_month=12,
            payment_year=2026,
            force_outside_window=True,
        )
        stats2 = process_monthly_delivery_fee_billing_batch(
            payment_month=12,
            payment_year=2026,
            force_outside_window=True,
        )
        self.assertEqual(stats1['paid'], 1)
        self.assertEqual(stats2['paid'], 0)
        self.assertEqual(stats2['already_paid'], 1)
        self.assertEqual(
            DeliveryFeePayment.objects.filter(
                customer=self.customer,
                payment_year=2026,
                payment_month=12,
                status=DeliveryFeePayment.Status.PAID,
            ).count(),
            1,
        )

    def test_residual_block_keeps_pending(self):
        sub = _make_subscription(self.customer, self.meal)
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 5)
        )
        # Lunch monthly fee = 200; next meal 850 → residual after fee fails.
        _schedule_expensive_next_meal(sub, self.meal, Decimal('850.00'))
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.PENDING)
        self.assertEqual(payment.failure_reason, REASON_INSUFFICIENT_RESIDUAL)

    def test_recharge_retry_pays_once(self):
        sub = _make_subscription(self.customer, self.meal)
        charged = _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 5)
        )
        _schedule_expensive_next_meal(sub, self.meal, Decimal('850.00'))
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.failure_reason, REASON_INSUFFICIENT_RESIDUAL)

        # Clear residual pressure (keep charged meal) and schedule retry.
        OrderDelivery.objects.filter(subscription=sub).exclude(
            pk=charged.pk
        ).delete()
        credit_wallet(
            self.wallet,
            Decimal('200.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='recharge',
        )
        updated = schedule_pending_billing_retries_after_recharge(self.customer)
        self.assertEqual(updated, 1)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.next_retry_at)
        # Make retry due now.
        DeliveryFeePayment.objects.filter(pk=payment.pk).update(
            next_retry_at=timezone.now() - timedelta(seconds=1)
        )

        with self.captureOnCommitCallbacks(execute=True):
            payment2, paid2 = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid2)
        self.assertEqual(payment2.status, DeliveryFeePayment.Status.PAID)

        payment3, paid3 = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid3)
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            1,
        )

    def test_legacy_blank_method_requires_review(self):
        CustomerSubscription.objects.create(
            customer=self.customer,
            meal=self.meal,
            meal_name_snapshot=self.meal.meal_name,
            meal_period_snapshot='lunch',
            quantity=1,
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 1, 1),
            delivery_fee_method=None,
        )
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.REQUIRES_REVIEW)
        self.assertEqual(payment.failure_reason, REASON_MISSING_METHOD)

    def test_blank_method_free_delivery_is_skipped_not_review(self):
        self.meal.is_free_delivery = True
        self.meal.save(update_fields=['is_free_delivery', 'updated_at'])
        CustomerSubscription.objects.create(
            customer=self.customer,
            meal=self.meal,
            meal_name_snapshot=self.meal.meal_name,
            meal_period_snapshot='lunch',
            quantity=1,
            status=CustomerSubscription.Status.ACTIVE,
            started_on=date(2026, 1, 1),
            delivery_fee_method=None,
            delivery_fee_amount_snapshot=Decimal('0.00'),
            delivery_fee_rule_code_snapshot='free_delivery',
        )
        before_fee_txns = WalletTransaction.objects.filter(
            wallet=self.wallet,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
        ).count()
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.SKIPPED)
        self.assertEqual(payment.failure_reason, REASON_FREE_DELIVERY)
        self.assertEqual(payment.amount, Decimal('0.00'))
        self.assertEqual(payment.fee_rule_code, 'free_delivery')
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            before_fee_txns,
        )

    def test_per_meal_subscription_skipped_by_monthly_automation(self):
        _make_subscription(
            self.customer,
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
        )
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.SKIPPED)
        self.assertEqual(payment.failure_reason, REASON_NOT_MONTHLY)

    def test_per_meal_charge_returns_none_for_free_delivery(self):
        from wallet.services.per_meal_delivery_fee import (
            charge_per_meal_delivery_fee_for_delivery,
        )

        self.meal.is_free_delivery = True
        self.meal.save(update_fields=['is_free_delivery', 'updated_at'])
        sub = _make_subscription(
            self.customer,
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
        )
        delivery = OrderDelivery.objects.create(
            subscription=sub,
            service_date=date(2026, 12, 10),
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )
        before_fee_txns = WalletTransaction.objects.filter(
            wallet=self.wallet,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
        ).count()
        result = charge_per_meal_delivery_fee_for_delivery(delivery)
        self.assertIsNone(result)
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            before_fee_txns,
        )

    def test_manual_override_idempotent_duplicate_month(self):
        _make_subscription(self.customer, self.meal)
        with self.captureOnCommitCallbacks(execute=True):
            first, created = charge_delivery_fee(
                self.customer,
                Decimal('200.00'),
                payment_month=12,
                payment_year=2026,
                reason='December Delivery Fee',
                actor_admin=self.admin,
                idempotency_key='manual-dec-1',
            )
        self.assertTrue(created)
        self.assertEqual(first.status, DeliveryFeePayment.Status.PAID)

        with self.assertRaises(DeliveryFeeAlreadyPaidError):
            charge_delivery_fee(
                self.customer,
                Decimal('200.00'),
                payment_month=12,
                payment_year=2026,
                reason='December Delivery Fee again',
                actor_admin=self.admin,
                idempotency_key='manual-dec-2',
            )


@override_settings(
    MEDIA_ROOT='test_media',
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class BothTierSubscriberCountBillingTests(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()
        update_delivery_fee_settings(
            automation_enabled=True,
            billing_start_day=1,
            billing_end_day=28,
            min_wallet_balance_for_fee=Decimal('100.00'),
        )
        self.meal = _make_meal(name='Both Billing', period=MealCategory.MealPeriod.BOTH)
        self.user, self.customer = _make_customer(username='both_cust', phone='1712000099')
        self.sub_location = _attach_sub_location(self.customer, code='both-zone')
        self.wallet = get_or_create_wallet(self.customer)
        credit_wallet(
            self.wallet,
            Decimal('1500.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='seed',
        )

    def _peer(self, username: str, phone: str):
        _, peer = _make_customer(username=username, phone=phone)
        peer.delivery_sub_location = self.sub_location
        peer.save(update_fields=['delivery_sub_location'])
        _make_subscription(
            peer,
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            period='both',
            quantity=1,
        )
        return peer

    def test_both_tier_uses_subscriber_count_not_quantity(self):
        # Quantity stays 1; peer subscribers drive the tier.
        sub = _make_subscription(
            self.customer,
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
            period='both',
            quantity=1,
        )
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 11, 8)
        )
        # Alone → 1 subscriber → 400 tier
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=11,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertTrue(paid)
        self.assertEqual(payment.amount, Decimal('400.00'))
        self.assertEqual(payment.fee_rule_code, 'both_sub_1_2')

        # Add peers so count becomes 5 → 300 tier on a different month
        self._peer('both_peer_2', '1712000098')
        self._peer('both_peer_3', '1712000097')
        self._peer('both_peer_4', '1712000096')
        self._peer('both_peer_5', '1712000095')

        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 8)
        )
        payment2, paid2 = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertTrue(paid2)
        self.assertEqual(payment2.amount, Decimal('300.00'))
        self.assertEqual(payment2.fee_rule_code, 'both_sub_5_plus')
        self.assertEqual(
            (payment2.pricing_snapshot or {}).get('subscriber_count'),
            5,
        )


class CronInstallerPresenceTests(TestCase):
    def test_cron_wrapper_and_installer_reference_billing_job(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        wrapper = root / 'scripts' / 'cron' / 'run_monthly_delivery_fee_billing.sh'
        installer = root / 'scripts' / 'cron' / 'install_managed_cron.sh'
        self.assertTrue(wrapper.exists())
        self.assertIn('process_monthly_delivery_fee_billing', wrapper.read_text(encoding='utf-8'))
        self.assertIn('run_monthly_delivery_fee_billing.sh', installer.read_text(encoding='utf-8'))


@override_settings(
    MEDIA_ROOT='test_media',
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class CurrentMonthMealEligibilityTests(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()
        update_delivery_fee_settings(
            automation_enabled=True,
            billing_start_day=1,
            billing_end_day=28,
            min_wallet_balance_for_fee=Decimal('100.00'),
        )
        self.user, self.customer = _make_customer(
            username='meal_gate_cust', phone='1712000101'
        )
        _attach_sub_location(self.customer, code='meal-gate')
        self.meal = _make_meal(name='Meal Gate Package')
        self.wallet = get_or_create_wallet(self.customer)
        credit_wallet(
            self.wallet,
            Decimal('1000.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='seed',
        )
        self.wallet.refresh_from_db()
        self.sub = _make_subscription(self.customer, self.meal)

    def test_helper_december_false_when_only_november_charged_meal(self):
        _charged_subscription_meal(
            self.sub, self.wallet, service_date=date(2026, 11, 12)
        )
        self.assertFalse(
            customer_has_successful_meal_in_month(self.customer, 2026, 12)
        )
        self.assertTrue(
            customer_has_successful_meal_in_month(self.customer, 2026, 11)
        )

    def test_prior_month_meal_only_keeps_pending_no_debit(self):
        _charged_subscription_meal(
            self.sub, self.wallet, service_date=date(2026, 11, 12)
        )
        before_fee = WalletTransaction.objects.filter(
            wallet=self.wallet,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
        ).count()
        with self.captureOnCommitCallbacks(execute=True):
            payment, paid = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.PENDING)
        self.assertEqual(payment.failure_reason, REASON_NO_CURRENT_MONTH_MEAL)
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            before_fee,
        )

    def test_current_month_meal_allows_billing(self):
        _charged_subscription_meal(
            self.sub, self.wallet, service_date=date(2026, 12, 8)
        )
        with self.captureOnCommitCallbacks(execute=True):
            payment, paid = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.PAID)
        self.assertEqual(payment.amount, Decimal('200.00'))

    def test_december_recharge_without_meal_does_not_qualify(self):
        _charged_subscription_meal(
            self.sub, self.wallet, service_date=date(2026, 11, 12)
        )
        credit_wallet(
            self.wallet,
            Decimal('300.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='december recharge',
        )
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.failure_reason, REASON_NO_CURRENT_MONTH_MEAL)

    def test_failed_meal_payment_ignored(self):
        OrderDelivery.objects.create(
            subscription=self.sub,
            service_date=date(2026, 12, 8),
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.DELIVERED,
            payment_status=OrderDelivery.PaymentStatus.FAILED,
        )
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.failure_reason, REASON_NO_CURRENT_MONTH_MEAL)

    def test_later_meal_unlocks_same_month_billing(self):
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.failure_reason, REASON_NO_CURRENT_MONTH_MEAL)

        _charged_subscription_meal(
            self.sub, self.wallet, service_date=date(2026, 12, 15)
        )
        with self.captureOnCommitCallbacks(execute=True):
            payment2, paid2 = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid2)
        self.assertEqual(payment2.pk, payment.pk)
        self.assertEqual(payment2.status, DeliveryFeePayment.Status.PAID)


class FirstMonthProrationHelperTests(TestCase):
    def test_billable_day_tables(self):
        cases = [
            (date(2026, 12, 1), 31, Decimal('310.00'), Decimal('310.00')),
            (date(2026, 12, 12), 20, Decimal('310.00'), Decimal('200.00')),
            (date(2026, 12, 31), 1, Decimal('310.00'), Decimal('10.00')),
        ]
        for started_on, billable, full, expected in cases:
            with self.subTest(started_on=started_on):
                result = compute_first_month_prorated_amount(
                    full,
                    year=2026,
                    month=12,
                    started_on=started_on,
                )
                self.assertTrue(result['proration_applied'])
                self.assertEqual(result['remaining_billable_days'], billable)
                self.assertEqual(result['days_in_month'], 31)
                self.assertEqual(result['amount'], expected)
                self.assertEqual(result['daily_delivery_fee'], Decimal('10.00'))

    def test_february_leap_and_non_leap(self):
        leap = compute_first_month_prorated_amount(
            Decimal('290.00'),
            year=2024,
            month=2,
            started_on=date(2024, 2, 15),
        )
        self.assertEqual(leap['days_in_month'], 29)
        self.assertEqual(leap['remaining_billable_days'], 15)
        self.assertEqual(leap['amount'], Decimal('150.00'))

        non_leap = compute_first_month_prorated_amount(
            Decimal('280.00'),
            year=2026,
            month=2,
            started_on=date(2026, 2, 15),
        )
        self.assertEqual(non_leap['days_in_month'], 28)
        self.assertEqual(non_leap['remaining_billable_days'], 14)
        self.assertEqual(non_leap['amount'], Decimal('140.00'))

    def test_thirty_day_month(self):
        result = compute_first_month_prorated_amount(
            Decimal('300.00'),
            year=2026,
            month=11,
            started_on=date(2026, 11, 21),
        )
        self.assertEqual(result['days_in_month'], 30)
        self.assertEqual(result['remaining_billable_days'], 10)
        self.assertEqual(result['amount'], Decimal('100.00'))

    def test_started_before_billing_month_no_proration(self):
        result = compute_first_month_prorated_amount(
            Decimal('200.00'),
            year=2026,
            month=12,
            started_on=date(2026, 1, 1),
        )
        self.assertFalse(result['proration_applied'])
        self.assertEqual(result['amount'], Decimal('200.00'))


@override_settings(
    MEDIA_ROOT='test_media',
    STORAGES={
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    },
)
class FirstMonthProrationBillingTests(TestCase):
    def setUp(self):
        ensure_delivery_fee_defaults()
        update_delivery_fee_settings(
            automation_enabled=True,
            billing_start_day=1,
            billing_end_day=28,
            min_wallet_balance_for_fee=Decimal('100.00'),
        )
        self.user, self.customer = _make_customer(
            username='prorate_cust', phone='1712000201'
        )
        _attach_sub_location(self.customer, code='prorate-zone')
        self.meal = _make_meal(name='Prorate Package')
        self.wallet = get_or_create_wallet(self.customer)
        credit_wallet(
            self.wallet,
            Decimal('2000.00'),
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
            note='seed',
        )
        self.wallet.refresh_from_db()

    def test_mid_month_first_subscriber_prorates_310_to_200(self):
        update_delivery_fee_settings(monthly_lunch_amount=Decimal('310.00'))
        sub = _make_subscription(
            self.customer,
            self.meal,
            started_on=date(2026, 12, 12),
        )
        self.assertTrue(is_first_ever_subscription(sub))
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 12)
        )
        with self.captureOnCommitCallbacks(execute=True):
            payment, paid = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid)
        self.assertEqual(payment.amount, Decimal('200.00'))
        snap = payment.pricing_snapshot or {}
        self.assertTrue(snap.get('proration_applied'))
        self.assertEqual(snap.get('full_monthly_amount'), '310.00')
        self.assertEqual(snap.get('remaining_billable_days'), 20)
        self.assertEqual(snap.get('days_in_month'), 31)
        self.assertEqual(snap.get('daily_delivery_fee'), '10.00')
        self.assertEqual(snap.get('subscription_started_on'), '2026-12-12')
        self.assertEqual(
            (payment.wallet_transaction.metadata or {})
            .get('pricing_snapshot', {})
            .get('proration_applied'),
            True,
        )

    def test_returning_subscriber_no_proration(self):
        _make_subscription(
            self.customer,
            self.meal,
            started_on=date(2026, 6, 1),
            status=CustomerSubscription.Status.CANCELLED,
        )
        sub = _make_subscription(
            self.customer,
            self.meal,
            started_on=date(2026, 12, 12),
        )
        self.assertFalse(is_first_ever_subscription(sub))
        _charged_subscription_meal(
            sub, self.wallet, service_date=date(2026, 12, 12)
        )
        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertTrue(paid)
        self.assertEqual(payment.amount, Decimal('200.00'))
        self.assertFalse((payment.pricing_snapshot or {}).get('proration_applied'))

    def test_same_month_package_change_no_second_proration(self):
        first = _make_subscription(
            self.customer,
            self.meal,
            started_on=date(2026, 12, 5),
        )
        _charged_subscription_meal(
            first, self.wallet, service_date=date(2026, 12, 5)
        )
        with self.captureOnCommitCallbacks(execute=True):
            payment, paid = attempt_monthly_delivery_fee_billing(
                self.customer,
                payment_month=12,
                payment_year=2026,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=True,
            )
        self.assertTrue(paid)
        self.assertTrue((payment.pricing_snapshot or {}).get('proration_applied'))
        first_amount = payment.amount

        first.status = CustomerSubscription.Status.CANCELLED
        first.save(update_fields=['status', 'updated_at'])
        replacement = _make_subscription(
            self.customer,
            self.meal,
            started_on=date(2026, 12, 20),
        )
        self.assertFalse(is_first_ever_subscription(replacement))
        # Already paid — second attempt must not re-prorate / re-charge.
        payment2, paid2 = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid2)
        self.assertEqual(payment2.status, DeliveryFeePayment.Status.PAID)
        self.assertEqual(payment2.amount, first_amount)
        self.assertEqual(
            WalletTransaction.objects.filter(
                wallet=self.wallet,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            ).count(),
            1,
        )

    def test_first_time_per_meal_skips_monthly_proration_path(self):
        from wallet.services.per_meal_delivery_fee import (
            charge_per_meal_delivery_fee_for_delivery,
        )

        sub = _make_subscription(
            self.customer,
            self.meal,
            method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
            started_on=date(2026, 12, 12),
        )
        delivery = OrderDelivery.objects.create(
            subscription=sub,
            service_date=date(2026, 12, 12),
            meal_period=OrderDelivery.MealPeriod.LUNCH,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )
        fee_txn = charge_per_meal_delivery_fee_for_delivery(delivery)
        self.assertIsNotNone(fee_txn)
        self.assertEqual(fee_txn.amount, Decimal('20.00'))
        meta = fee_txn.metadata or {}
        self.assertNotIn('proration_applied', meta)
        self.assertNotIn('remaining_billable_days', meta)

        payment, paid = attempt_monthly_delivery_fee_billing(
            self.customer,
            payment_month=12,
            payment_year=2026,
            source=DeliveryFeePayment.Source.AUTOMATIC,
            force_outside_window=True,
        )
        self.assertFalse(paid)
        self.assertEqual(payment.status, DeliveryFeePayment.Status.SKIPPED)
        self.assertEqual(payment.failure_reason, REASON_NOT_MONTHLY)
