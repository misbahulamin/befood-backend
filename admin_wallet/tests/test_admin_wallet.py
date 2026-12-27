from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from admin_wallet.models import AdminWalletAuditLog, AdminWalletTransaction
from admin_wallet.services.ledger import (
    InsufficientFundsError,
    credit_admin_wallet,
    debit_admin_wallet,
    get_or_create_platform_wallet,
)
from admin_wallet.services.operations import manual_deposit, post_expense, withdraw
from admin_wallet.services.queries import (
    dashboard_payload,
    reconcile_balance,
    total_customer_wallet_balance,
    wallet_summary,
)
from meals.models import MealCategory, MealCycle, MealCyclePlan, MonthlyMenuSchedule, MonthlyMenuSlot
from orders.models import OrderDelivery, OrderWalletSettings
from orders.services.order_delivery import DeliveryError, mark_delivery
from orders.services.order_service import create_meal_order
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import WalletTransaction
from wallet.services.funding import (
    approve_recharge,
    approve_withdraw,
    request_recharge,
)
from wallet.services.ledger import (
    PlatformFloatError,
    credit_wallet,
    debit_wallet,
    get_or_create_wallet,
)
from wallet.tests.withdraw_helpers import request_test_withdraw


def _approved_recharge(profile, amount, admin_user, *, trx_suffix, note='', idempotency_key=None):
    _, txn, _ = request_recharge(
        profile,
        amount,
        payment_method='bkash',
        transaction_id=f'AW-{trx_suffix}',
        note=note,
        idempotency_key=idempotency_key,
    )
    return approve_recharge(txn, reviewed_by=admin_user)


def make_test_image(name='meal.jpg', size=(100, 100), color='red'):
    buffer = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buffer, format='JPEG')
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.read(), content_type='image/jpeg')


def ensure_priced_delivery_slot(
    meal,
    service_date,
    meal_period,
    price=Decimal('62.00'),
    *,
    profit=Decimal('2.00'),
):
    from django.utils import timezone

    cycle, _ = MealCycle.objects.get_or_create(year=service_date.year, month=service_date.month)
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
            'profit_snapshot': profit,
        },
    )
    return slot


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    ADMIN_WALLET_MEAL_PAYMENT_CREDIT_ENABLED=False,
    ADMIN_WALLET_CUSTOMER_FUNDING_CREDIT_ENABLED=True,
)
class AdminWalletServiceTests(APITestCase):
    def setUp(self):
        Group.objects.get_or_create(name='ADMIN')
        self.admin_user = User.objects.create_user(
            username='aw_admin',
            email='aw_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(Group.objects.get(name='ADMIN'))
        self.admin_profile = AdminProfile.objects.create(user=self.admin_user, is_verified=True)

    def test_credit_debit_and_reconcile(self):
        credit_admin_wallet(
            Decimal('100.00'),
            type=AdminWalletTransaction.Type.OTHER_INCOME,
            source='Test',
        )
        debit_admin_wallet(
            Decimal('40.00'),
            type=AdminWalletTransaction.Type.PLATFORM_EXPENSE,
            reason='ops',
            source='Test',
        )
        wallet = get_or_create_platform_wallet()
        self.assertEqual(wallet.balance, Decimal('60.00'))
        result = reconcile_balance(wallet)
        self.assertTrue(result['matches'])

    def test_overdraft_rejected(self):
        with self.assertRaises(InsufficientFundsError):
            debit_admin_wallet(
                Decimal('10.00'),
                type=AdminWalletTransaction.Type.WITHDRAWAL,
                reason='too much',
            )

    def test_idempotent_credit_replay(self):
        t1 = credit_admin_wallet(
            Decimal('25.00'),
            type=AdminWalletTransaction.Type.OTHER_INCOME,
            idempotency_key='idem-1',
        )
        t2 = credit_admin_wallet(
            Decimal('25.00'),
            type=AdminWalletTransaction.Type.OTHER_INCOME,
            idempotency_key='idem-1',
        )
        self.assertEqual(t1.pk, t2.pk)
        self.assertEqual(get_or_create_platform_wallet().balance, Decimal('25.00'))

    def test_manual_deposit_withdraw_expense_audit(self):
        deposit = manual_deposit(
            Decimal('1000.00'),
            reason='Seed capital',
            actor_admin=self.admin_profile,
        )
        self.assertEqual(deposit.type, AdminWalletTransaction.Type.MANUAL_DEPOSIT)
        self.assertTrue(
            AdminWalletAuditLog.objects.filter(
                transaction=deposit,
                action=AdminWalletAuditLog.Action.MANUAL_DEPOSIT,
            ).exists()
        )
        w = withdraw(
            Decimal('200.00'),
            reason='Operational Expense',
            actor_admin=self.admin_profile,
        )
        self.assertEqual(w.type, AdminWalletTransaction.Type.WITHDRAWAL)
        with self.assertRaises(InsufficientFundsError):
            withdraw(Decimal('99999.00'), reason='too much', actor_admin=self.admin_profile)
        exp = post_expense(
            Decimal('100.00'),
            type=AdminWalletTransaction.Type.RIDER_PAYMENT,
            reason='Rider settlement',
            actor_admin=self.admin_profile,
        )
        self.assertEqual(exp.type, AdminWalletTransaction.Type.RIDER_PAYMENT)
        wallet = get_or_create_platform_wallet()
        self.assertEqual(wallet.balance, Decimal('700.00'))

    def test_total_customer_wallet_balance_sums_seeded_wallets(self):
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        user_a = User.objects.create_user(
            username='aw_bal_a',
            email='aw_bal_a@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        user_a.groups.add(customer_group)
        profile_a = CustomerProfile.objects.create(
            user=user_a,
            phone='1713333101',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        user_b = User.objects.create_user(
            username='aw_bal_b',
            email='aw_bal_b@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        user_b.groups.add(customer_group)
        profile_b = CustomerProfile.objects.create(
            user=user_b,
            phone='1713333102',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        wallet_a = get_or_create_wallet(profile_a)
        wallet_b = get_or_create_wallet(profile_b)
        credit_wallet(wallet_a, Decimal('100.00'))
        credit_wallet(wallet_b, Decimal('50.00'))
        from wallet.models import Wallet as CustomerWallet

        wallet_b.status = CustomerWallet.Status.FROZEN
        wallet_b.save(update_fields=['status', 'updated_at'])

        self.assertEqual(total_customer_wallet_balance(), Decimal('150.00'))
        summary = wallet_summary()
        payload = dashboard_payload()
        self.assertEqual(summary['total_customer_wallet_balance'], Decimal('150.00'))
        self.assertEqual(payload['total_customer_wallet_balance'], Decimal('150.00'))
        self.assertEqual(
            payload['wallet']['total_customer_wallet_balance'],
            Decimal('150.00'),
        )


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    ADMIN_WALLET_MEAL_PAYMENT_CREDIT_ENABLED=False,
    ADMIN_WALLET_CUSTOMER_FUNDING_CREDIT_ENABLED=True,
    MEAL_DELIVERY_WALLET_CHARGE_ENABLED=True,
)
class AdminWalletIngestionTests(APITestCase):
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
            username='aw_customer',
            email='aw_customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1713333001',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )

        self.admin_user = User.objects.create_user(
            username='aw_pay_admin',
            email='aw_pay_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)

        self.daily_meal = MealCategory.objects.create(
            meal_name='Admin Wallet Test Package',
            total_price=Decimal('65.00'),
            meal_thumbnail=make_test_image('aw-pkg.jpg'),
            meal_type=MealCategory.MealType.DAILY,
            meal_period=MealCategory.MealPeriod.LUNCH,
            is_active=True,
        )
        settings_obj = OrderWalletSettings.load()
        settings_obj.min_wallet_balance_to_order = Decimal('0.00')
        settings_obj.meal_stop_threshold = Decimal('0.00')
        # This ledger fixture uses small recharge amounts; minimum policy has dedicated tests.
        settings_obj.minimum_recharge_amount = Decimal('10.00')
        settings_obj.save()

        self.wallet = get_or_create_wallet(self.customer_profile)
        credit_wallet(self.wallet, Decimal('500.00'))
        self.slot_charge_price = Decimal('62.00')

    def _prepare_chargeable(self, delivery, price=None, profit=Decimal('2.00')):
        return ensure_priced_delivery_slot(
            delivery.order.meal,
            delivery.service_date,
            delivery.meal_period,
            price=price or self.slot_charge_price,
            profit=profit,
        )

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_meal_charge_does_not_cash_credit_admin_wallet(self, _mock_date):
        order = create_meal_order(self.customer_profile, self.daily_meal)
        delivery = order.deliveries.get()
        self._prepare_chargeable(delivery)
        before = get_or_create_platform_wallet().balance

        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery, 'delivered', marked_by=self.admin_user)

        wallet = get_or_create_platform_wallet()
        self.assertEqual(wallet.balance, before)
        self.assertFalse(
            AdminWalletTransaction.objects.filter(
                type=AdminWalletTransaction.Type.CUSTOMER_PAYMENT,
                order_delivery=delivery,
            ).exists()
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.payment_status, OrderDelivery.PaymentStatus.CHARGED)

        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery, 'delivered', marked_by=self.admin_user)
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, before)

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_dashboard_meal_profit_totals_and_package_breakdown(self, _mock_date):
        from django.utils import timezone

        from admin_wallet.services.profit import meal_profit_by_package, meal_profit_recognized
        from admin_wallet.services.queries import _period_bounds_month

        other_user = User.objects.create_user(
            username='aw_customer_b',
            email='aw_customer_b@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        other_user.groups.add(Group.objects.get(name='CUSTOMER'))
        other_profile = CustomerProfile.objects.create(
            user=other_user,
            phone='1713333099',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        other_wallet = get_or_create_wallet(other_profile)
        credit_wallet(other_wallet, Decimal('500.00'))

        other_meal = MealCategory.objects.create(
            meal_name='Profit Package B',
            total_price=Decimal('70.00'),
            meal_thumbnail=make_test_image('aw-pkg-b.jpg'),
            meal_type=MealCategory.MealType.DAILY,
            meal_period=MealCategory.MealPeriod.LUNCH,
            is_active=True,
        )

        order_a = create_meal_order(self.customer_profile, self.daily_meal)
        delivery_a = order_a.deliveries.get()
        self._prepare_chargeable(delivery_a, profit=Decimal('3.10'))

        order_b = create_meal_order(other_profile, other_meal)
        delivery_b = order_b.deliveries.get()
        self._prepare_chargeable(delivery_b, price=Decimal('70.00'), profit=Decimal('5.00'))

        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery_a, 'delivered', marked_by=self.admin_user)
            mark_delivery(delivery_b, 'delivered', marked_by=self.admin_user)

        self.assertEqual(meal_profit_recognized(), Decimal('8.10'))

        # Prior-month charge should count in lifetime only.
        OrderDelivery.objects.filter(pk=delivery_a.pk).update(
            updated_at=timezone.now().replace(year=2025, month=1, day=15),
        )
        month_start, month_end = _period_bounds_month()
        month_profit = meal_profit_recognized(start=month_start, end=month_end)
        self.assertEqual(month_profit, Decimal('5.00'))
        self.assertEqual(meal_profit_recognized(), Decimal('8.10'))

        lifetime_rows = meal_profit_by_package()
        self.assertEqual(len(lifetime_rows), 2)
        self.assertEqual(lifetime_rows[0]['package_name'], 'Profit Package B')
        self.assertEqual(lifetime_rows[0]['profit'], Decimal('5.00'))
        self.assertEqual(lifetime_rows[1]['profit'], Decimal('3.10'))
        self.assertEqual(
            sum((row['profit'] for row in lifetime_rows), Decimal('0.00')),
            Decimal('8.10'),
        )

        month_rows = meal_profit_by_package(start=month_start, end=month_end)
        self.assertEqual(len(month_rows), 1)
        self.assertEqual(month_rows[0]['profit'], Decimal('5.00'))
        self.assertEqual(month_rows[0]['charged_deliveries'], 1)

        # Wallet dashboard no longer exposes profit fields (moved to Admin Profit APIs).
        payload = dashboard_payload()
        self.assertNotIn('total_profit', payload)
        self.assertNotIn('month_profit', payload)
        self.assertNotIn('profit_by_package', payload)
        self.assertIn('total_customer_payments', payload)
        self.assertIn('month_revenue', payload)

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_funding_does_not_inflate_profit_and_missing_snapshot_is_zero(self, _mock_date):
        from admin_wallet.models import MealProfitTransaction
        from admin_wallet.services.profit import meal_profit_recognized

        _approved_recharge(
            self.customer_profile,
            Decimal('100.00'),
            self.admin_user,
            trx_suffix='profit-fund',
        )
        payload_funding_only = dashboard_payload()
        # Funding raises month_revenue/cash but must not create meal profit.
        self.assertGreaterEqual(payload_funding_only['month_revenue'], Decimal('100.00'))
        self.assertNotIn('total_profit', payload_funding_only)
        profit_before = meal_profit_recognized()

        order = create_meal_order(self.customer_profile, self.daily_meal)
        delivery = order.deliveries.get()
        # Charge with snapshot — profit is frozen on the ledger at charge time.
        slot = self._prepare_chargeable(delivery, profit=Decimal('4.00'))
        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery, 'delivered', marked_by=self.admin_user)

        row = MealProfitTransaction.objects.get(order_delivery=delivery)
        self.assertEqual(row.profit_amount, Decimal('4.00'))

        # Clearing snapshot after recognition must not change the ledger row.
        slot.profit_snapshot = None
        slot.save(update_fields=['profit_snapshot', 'updated_at'])
        row.refresh_from_db()
        self.assertEqual(row.profit_amount, Decimal('4.00'))

        payload = dashboard_payload()
        self.assertNotIn('total_profit', payload)
        self.assertNotIn('profit_by_package', payload)
        delivery.refresh_from_db()
        self.assertEqual(delivery.payment_status, OrderDelivery.PaymentStatus.CHARGED)
        self.assertIsNotNone(delivery.charged_amount)
        # Live calculator re-reads slot; cleared snapshot → 0 for this delivery.
        self.assertEqual(meal_profit_recognized(), profit_before)
        # Ledger remains frozen at recognition-time profit.
        self.assertEqual(
            MealProfitTransaction.objects.get(order_delivery=delivery).profit_amount,
            Decimal('4.00'),
        )

        # Live calculator falls back to 0 when slot is deleted; ledger stays frozen.
        MonthlyMenuSlot.objects.filter(pk=slot.pk).delete()
        payload_ok = dashboard_payload()
        self.assertNotIn('total_profit', payload_ok)
        self.assertEqual(
            MealProfitTransaction.objects.get(pk=row.pk).profit_amount,
            Decimal('4.00'),
        )

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_recharge_then_meal_does_not_double_count_cash(self, _mock_date):
        AdminWalletTransaction.objects.all().delete()
        platform = get_or_create_platform_wallet()
        platform.balance = Decimal('0.00')
        platform.total_received = Decimal('0.00')
        platform.total_customer_funding = Decimal('0.00')
        platform.save()

        _approved_recharge(
            self.customer_profile,
            Decimal('200.00'),
            self.admin_user,
            trx_suffix='meal-fund',
            note='fund',
        )
        after_funding = get_or_create_platform_wallet().balance
        self.assertEqual(after_funding, Decimal('200.00'))

        order = create_meal_order(self.customer_profile, self.daily_meal)
        delivery = order.deliveries.get()
        self._prepare_chargeable(delivery)
        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery, 'delivered', marked_by=self.admin_user)

        platform.refresh_from_db()
        self.assertEqual(platform.balance, Decimal('200.00'))
        self.assertFalse(
            AdminWalletTransaction.objects.filter(
                type=AdminWalletTransaction.Type.CUSTOMER_PAYMENT,
            ).exists()
        )

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_liability_drops_after_meal_spend_net_funding_unchanged(self, _mock_date):
        _approved_recharge(
            self.customer_profile,
            Decimal('1000.00'),
            self.admin_user,
            trx_suffix='liability-fund',
        )
        before = dashboard_payload()
        net_before = before['net_customer_funding']
        liability_before = before['total_customer_wallet_balance']
        self.assertEqual(liability_before, get_or_create_wallet(self.customer_profile).balance)
        self.assertGreaterEqual(liability_before, Decimal('1000.00'))

        order = create_meal_order(self.customer_profile, self.daily_meal)
        delivery = order.deliveries.get()
        self._prepare_chargeable(delivery, price=Decimal('400.00'), profit=Decimal('10.00'))
        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            mark_delivery(delivery, 'delivered', marked_by=self.admin_user)

        remaining = get_or_create_wallet(self.customer_profile).balance
        after = dashboard_payload()
        summary = wallet_summary()
        self.assertEqual(after['net_customer_funding'], net_before)
        self.assertLess(after['total_customer_wallet_balance'], liability_before)
        self.assertEqual(after['total_customer_wallet_balance'], remaining)
        self.assertEqual(
            summary['total_customer_wallet_balance'],
            after['total_customer_wallet_balance'],
        )
        self.assertEqual(
            after['wallet']['total_customer_wallet_balance'],
            after['total_customer_wallet_balance'],
        )

    @patch('orders.services.order_duration.timezone.localdate', return_value=date(2026, 8, 5))
    def test_failed_charge_does_not_credit_admin_wallet(self, _mock_date):
        order = create_meal_order(self.customer_profile, self.daily_meal)
        delivery = order.deliveries.get()
        self._prepare_chargeable(delivery)
        self.wallet.refresh_from_db()
        if self.wallet.balance > 0:
            debit_wallet(
                self.wallet,
                self.wallet.balance,
                type=WalletTransaction.Type.ADJUSTMENT,
            )
        before = get_or_create_platform_wallet().balance
        with patch('orders.services.order_delivery.timezone.localdate', return_value=date(2026, 8, 5)):
            with self.assertRaises(DeliveryError):
                mark_delivery(delivery, 'delivered', marked_by=self.admin_user)
        self.assertEqual(get_or_create_platform_wallet().balance, before)
        self.assertFalse(
            AdminWalletTransaction.objects.filter(order_delivery=delivery).exists()
        )

    def test_customer_recharge_credits_admin_wallet(self):
        before = get_or_create_platform_wallet().balance
        AdminWalletTransaction.objects.filter(
            type=AdminWalletTransaction.Type.CUSTOMER_FUNDING,
        ).delete()
        txn = _approved_recharge(
            self.customer_profile,
            Decimal('50.00'),
            self.admin_user,
            trx_suffix='topup-50',
            note='topup',
        )
        platform = get_or_create_platform_wallet()
        self.assertEqual(platform.balance, before + Decimal('50.00'))
        credit = AdminWalletTransaction.objects.get(
            type=AdminWalletTransaction.Type.CUSTOMER_FUNDING,
            customer_wallet_transaction=txn,
        )
        self.assertEqual(credit.amount, Decimal('50.00'))
        self.assertEqual(credit.direction, AdminWalletTransaction.Direction.CREDIT)

    def test_customer_recharge_idempotent_admin_credit(self):
        txn = _approved_recharge(
            self.customer_profile,
            Decimal('40.00'),
            self.admin_user,
            trx_suffix='idem-40',
            note='once',
            idempotency_key='aw-recharge-idem-1',
        )
        before = get_or_create_platform_wallet().balance
        _, replay, created = request_recharge(
            self.customer_profile,
            Decimal('40.00'),
            payment_method='bkash',
            transaction_id='AW-idem-40',
            note='once',
            idempotency_key='aw-recharge-idem-1',
        )
        self.assertFalse(created)
        self.assertEqual(replay.public_id, txn.public_id)
        self.assertEqual(get_or_create_platform_wallet().balance, before)
        self.assertEqual(
            AdminWalletTransaction.objects.filter(
                type=AdminWalletTransaction.Type.CUSTOMER_FUNDING,
                customer_wallet_transaction=txn,
            ).count(),
            1,
        )

    def test_customer_withdraw_debits_admin_wallet(self):
        _approved_recharge(
            self.customer_profile,
            Decimal('80.00'),
            self.admin_user,
            trx_suffix='wd-80',
        )
        platform = get_or_create_platform_wallet()
        before = platform.balance
        funding_before = platform.total_customer_funding or Decimal('0.00')
        withdrawals_before = platform.total_customer_withdrawals or Decimal('0.00')
        _, pending, _ = request_test_withdraw(self.customer_profile, Decimal('30.00'))
        txn = approve_withdraw(pending, reviewed_by=self.admin_user)
        platform.refresh_from_db()
        self.assertEqual(platform.balance, before - Decimal('30.00'))
        self.assertEqual(platform.total_customer_funding, funding_before)
        self.assertEqual(
            platform.total_customer_withdrawals,
            withdrawals_before + Decimal('30.00'),
        )
        self.assertEqual(
            platform.total_customer_funding - platform.total_customer_withdrawals,
            funding_before - withdrawals_before - Decimal('30.00'),
        )
        debit = AdminWalletTransaction.objects.get(
            type=AdminWalletTransaction.Type.CUSTOMER_WITHDRAW,
            customer_wallet_transaction=txn,
        )
        self.assertEqual(debit.amount, Decimal('30.00'))
        summary = wallet_summary(platform)
        self.assertEqual(
            summary['net_customer_funding'],
            max(Decimal('0.00'), funding_before - withdrawals_before - Decimal('30.00')),
        )

    def test_dashboard_expense_excludes_customer_withdraw(self):
        _approved_recharge(
            self.customer_profile,
            Decimal('500.00'),
            self.admin_user,
            trx_suffix='dash-wd',
        )
        platform = get_or_create_platform_wallet()
        expenses_before = platform.total_expenses or Decimal('0.00')

        post_expense(
            amount=Decimal('50.00'),
            type=AdminWalletTransaction.Type.OPERATIONAL_EXPENSE,
            reason='Ops cost',
            actor_admin=AdminProfile.objects.get(user=self.admin_user),
        )
        _, pending, _ = request_test_withdraw(self.customer_profile, Decimal('200.00'))
        approve_withdraw(pending, reviewed_by=self.admin_user)

        payload = dashboard_payload()
        self.assertEqual(payload['today_expense'], Decimal('50.00'))
        self.assertEqual(payload['today_customer_withdrawals'], Decimal('200.00'))
        self.assertEqual(payload['month_expense'], Decimal('50.00'))
        self.assertEqual(payload['month_customer_withdrawals'], Decimal('200.00'))

        platform.refresh_from_db()
        self.assertEqual(
            platform.total_expenses,
            expenses_before + Decimal('50.00'),
        )

    def test_insufficient_admin_float_blocks_customer_withdraw_approve(self):
        # Bypass custody: customer has balance, Admin Wallet empty.
        credit_wallet(self.wallet, Decimal('25.00'))
        platform = get_or_create_platform_wallet()
        platform.balance = Decimal('0.00')
        platform.save(update_fields=['balance', 'updated_at'])
        _, pending, _ = request_test_withdraw(self.customer_profile, Decimal('10.00'))
        customer_before = get_or_create_wallet(self.customer_profile).balance
        withdraw_count = AdminWalletTransaction.objects.filter(
            type=AdminWalletTransaction.Type.CUSTOMER_WITHDRAW,
        ).count()
        with self.assertRaises(PlatformFloatError):
            approve_withdraw(pending, reviewed_by=self.admin_user)
        self.assertEqual(
            get_or_create_wallet(self.customer_profile).balance,
            customer_before,
        )
        pending.refresh_from_db()
        self.assertEqual(pending.status, WalletTransaction.Status.PENDING)
        self.assertEqual(
            AdminWalletTransaction.objects.filter(
                type=AdminWalletTransaction.Type.CUSTOMER_WITHDRAW,
            ).count(),
            withdraw_count,
        )


@override_settings(
    MEDIA_ROOT='test_media',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class AdminWalletAPITests(APITestCase):
    def setUp(self):
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')

        self.admin_user = User.objects.create_user(
            username='aw_api_admin',
            email='aw_api_admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.admin_user.groups.add(admin_group)
        self.admin_profile = AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_token = Token.objects.create(user=self.admin_user)

        self.customer_user = User.objects.create_user(
            username='aw_api_customer',
            email='aw_api_customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        self.customer_user.groups.add(customer_group)
        CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1713333002',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.customer_token = Token.objects.create(user=self.customer_user)

    def test_permissions(self):
        url = reverse('web_admin_wallet:summary')
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.customer_token.key}')
        res = self.client.get(url)
        self.assertIn(res.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED))

        dash_denied = self.client.get(reverse('web_admin_wallet:dashboard'))
        self.assertIn(
            dash_denied.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED),
        )

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('balance', res.data)
        self.assertIn('total_customer_funding', res.data)
        self.assertIn('total_customer_withdrawals', res.data)
        self.assertIn('net_customer_funding', res.data)
        self.assertIn('total_customer_wallet_balance', res.data)
        self.assertEqual(Decimal(res.data['total_customer_wallet_balance']), Decimal('0.00'))

        dash = self.client.get(reverse('web_admin_wallet:dashboard'))
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertNotIn('total_profit', dash.data)
        self.assertNotIn('month_profit', dash.data)
        self.assertNotIn('profit_by_package', dash.data)
        self.assertIn('net_customer_funding', dash.data)
        self.assertIn('month_revenue', dash.data)
        self.assertIn('total_customer_wallet_balance', dash.data)
        self.assertEqual(Decimal(dash.data['total_customer_wallet_balance']), Decimal('0.00'))
        self.assertEqual(
            Decimal(dash.data['wallet']['total_customer_wallet_balance']),
            Decimal('0.00'),
        )

    def test_dashboard_total_customer_wallet_balance_sum(self):
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username='aw_api_liability',
            email='aw_api_liability@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        user.groups.add(customer_group)
        profile = CustomerProfile.objects.create(
            user=user,
            phone='1713333009',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        wallet = get_or_create_wallet(profile)
        credit_wallet(wallet, Decimal('275.50'))

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        summary = self.client.get(reverse('web_admin_wallet:summary'))
        dash = self.client.get(reverse('web_admin_wallet:dashboard'))
        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Decimal(summary.data['total_customer_wallet_balance']),
            Decimal('275.50'),
        )
        self.assertEqual(
            Decimal(dash.data['total_customer_wallet_balance']),
            Decimal('275.50'),
        )
        self.assertEqual(
            Decimal(dash.data['wallet']['total_customer_wallet_balance']),
            Decimal(summary.data['total_customer_wallet_balance']),
        )

    def test_dashboard_deposit_filter_search(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        dep = self.client.post(
            reverse('web_admin_wallet:deposits'),
            {'amount': '1500.00', 'reason': 'Capital inject'},
            format='json',
        )
        self.assertEqual(dep.status_code, status.HTTP_201_CREATED)

        dash = self.client.get(reverse('web_admin_wallet:dashboard'))
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(dash.data['wallet']['balance']), Decimal('1500.00'))
        self.assertIn('today_income', dash.data)
        self.assertIn('today_customer_withdrawals', dash.data)
        self.assertIn('month_customer_withdrawals', dash.data)
        self.assertIn('total_customer_funding', dash.data)
        self.assertIn('total_customer_withdrawals', dash.data)
        self.assertIn('net_customer_funding', dash.data)
        self.assertNotIn('total_profit', dash.data)
        self.assertNotIn('month_profit', dash.data)
        self.assertNotIn('profit_by_package', dash.data)

        listed = self.client.get(
            reverse('web_admin_wallet:transactions'),
            {'type': 'manual_deposit', 'direction': 'credit'},
        )
        self.assertEqual(listed.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(listed.data['results']), 1)

        bad = self.client.get(
            reverse('web_admin_wallet:transactions'),
            {'unknown_filter': 'x'},
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        q = self.client.get(
            reverse('web_admin_wallet:transactions'),
            {'q': str(dep.data['public_id'])},
        )
        self.assertEqual(q.status_code, status.HTTP_200_OK)
        self.assertEqual(len(q.data['results']), 1)
