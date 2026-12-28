"""First-time effective minimum recharge: resolver, request, approve, API."""

from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from orders.models import OrderWalletSettings
from orders.services.order_wallet_settings import update_order_wallet_settings
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import Wallet, WalletTransaction
from wallet.services.funding import (
    BelowRegularRechargePendingError,
    FirstTimeFloorConflictError,
    RechargeBelowMinimumError,
    approve_recharge,
    reject_recharge,
    request_recharge,
    resolve_recharge_minimum,
)
from wallet.services.ledger import get_or_create_wallet


def _make_customer(username='ftmin', phone='1700000091'):
    user = User.objects.create_user(
        username=username, email=f'{username}@example.com', password='StrongPassword123'
    )
    group, _ = Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(group)
    return CustomerProfile.objects.create(
        user=user,
        phone=phone,
        occupation=CustomerProfile.Occupation.STUDENT,
        is_bachelor=True,
        is_email_verified=True,
    )


def _make_admin(username='ftadmin'):
    user = User.objects.create_user(
        username=username, email=f'{username}@example.com', password='StrongPassword123'
    )
    group, _ = Group.objects.get_or_create(name='ADMIN')
    user.groups.add(group)
    AdminProfile.objects.create(user=user, is_verified=True)
    return user


def _set_thresholds(*, subscription: str, regular: str) -> None:
    update_order_wallet_settings(
        min_wallet_balance_to_order=Decimal(subscription),
        minimum_recharge_amount=Decimal(regular),
    )


def _recharge(customer, amount, ref):
    return request_recharge(
        customer,
        Decimal(amount),
        payment_method='bkash',
        transaction_id=ref,
        idempotency_key=f'key-{ref}',
    )


def _complete_recharge(customer, amount, ref, admin):
    _, txn, _ = _recharge(customer, amount, ref)
    return approve_recharge(txn, reviewed_by=admin)


def _credit_non_recharge(wallet: Wallet, *, txn_type: str, amount: str, ref: str):
    WalletTransaction.objects.create(
        wallet=wallet,
        type=txn_type,
        direction=WalletTransaction.Direction.CREDIT,
        amount=Decimal(amount),
        balance_after=Decimal(amount),
        status=WalletTransaction.Status.COMPLETED,
        method=WalletTransaction.Method.MANUAL,
        external_ref=ref,
        note='test non-recharge credit',
    )


class ResolveRechargeMinimumTests(TestCase):
    def setUp(self):
        self.customer = _make_customer()
        self.admin = _make_admin()
        OrderWalletSettings.load()
        _set_thresholds(subscription='500.00', regular='1000.00')
        self.wallet = get_or_create_wallet(self.customer)

    def test_first_time_uses_subscription_minimum(self):
        resolution = resolve_recharge_minimum(self.wallet)
        self.assertTrue(resolution.is_first_time)
        self.assertEqual(resolution.effective_minimum, Decimal('500.00'))
        self.assertEqual(resolution.regular_minimum, Decimal('1000.00'))

    def test_returning_uses_regular_minimum(self):
        _complete_recharge(self.customer, '500.00', 'ft-done-1', self.admin)
        resolution = resolve_recharge_minimum(self.wallet)
        self.assertFalse(resolution.is_first_time)
        self.assertEqual(resolution.effective_minimum, Decimal('1000.00'))

    def test_pending_failed_do_not_end_first_time(self):
        _, pending, _ = _recharge(self.customer, '500.00', 'ft-pend-1')
        self.assertEqual(pending.status, WalletTransaction.Status.PENDING)
        reject_recharge(pending, reviewed_by=self.admin, reason='bad trx')
        resolution = resolve_recharge_minimum(self.wallet)
        self.assertTrue(resolution.is_first_time)
        self.assertEqual(resolution.effective_minimum, Decimal('500.00'))

    def test_referral_refund_adjustment_do_not_end_first_time(self):
        _credit_non_recharge(
            self.wallet,
            txn_type=WalletTransaction.Type.ADJUSTMENT,
            amount='200.00',
            ref='adj-1',
        )
        _credit_non_recharge(
            self.wallet,
            txn_type=WalletTransaction.Type.REFUND,
            amount='50.00',
            ref='ref-1',
        )
        resolution = resolve_recharge_minimum(self.wallet)
        self.assertTrue(resolution.is_first_time)

    def test_dynamic_subscription_threshold(self):
        _set_thresholds(subscription='600.00', regular='1000.00')
        resolution = resolve_recharge_minimum(self.wallet)
        self.assertEqual(resolution.effective_minimum, Decimal('600.00'))


class RequestRechargeEffectiveMinimumTests(TestCase):
    def setUp(self):
        self.customer = _make_customer(username='ftreq', phone='1700000092')
        self.admin = _make_admin(username='ftreqadmin')
        OrderWalletSettings.load()
        _set_thresholds(subscription='500.00', regular='1000.00')

    def test_first_time_accepts_subscription_minimum(self):
        _, txn, created = _recharge(self.customer, '500.00', 'ft-req-1')
        self.assertTrue(created)
        self.assertEqual(txn.status, WalletTransaction.Status.PENDING)

    def test_first_time_rejects_below_subscription_minimum(self):
        with self.assertRaises(RechargeBelowMinimumError) as ctx:
            _recharge(self.customer, '499.99', 'ft-req-2')
        self.assertEqual(ctx.exception.code, 'RECHARGE_BELOW_MINIMUM')
        self.assertEqual(ctx.exception.minimum, Decimal('500.00'))

    def test_returning_rejects_below_regular(self):
        _complete_recharge(self.customer, '500.00', 'ft-req-3', self.admin)
        with self.assertRaises(RechargeBelowMinimumError) as ctx:
            _recharge(self.customer, '999.99', 'ft-req-4')
        self.assertEqual(ctx.exception.minimum, Decimal('1000.00'))

    def test_returning_accepts_regular_minimum(self):
        _complete_recharge(self.customer, '500.00', 'ft-req-5', self.admin)
        _, txn, _ = _recharge(self.customer, '1000.00', 'ft-req-6')
        self.assertEqual(txn.status, WalletTransaction.Status.PENDING)

    def test_second_below_regular_pending_blocked(self):
        _recharge(self.customer, '500.00', 'ft-req-7')
        with self.assertRaises(BelowRegularRechargePendingError) as ctx:
            _recharge(self.customer, '500.00', 'ft-req-8')
        self.assertEqual(ctx.exception.code, 'BELOW_REGULAR_RECHARGE_PENDING')

    def test_regular_or_above_allowed_while_below_regular_pending(self):
        _recharge(self.customer, '500.00', 'ft-req-9')
        _, txn, created = _recharge(self.customer, '1000.00', 'ft-req-10')
        self.assertTrue(created)
        self.assertEqual(txn.amount, Decimal('1000.00'))

    def test_after_completion_below_regular_rejected(self):
        _complete_recharge(self.customer, '500.00', 'ft-req-11', self.admin)
        with self.assertRaises(RechargeBelowMinimumError):
            _recharge(self.customer, '500.00', 'ft-req-12')


class ApproveFirstTimeFloorGuardTests(TestCase):
    def setUp(self):
        self.customer = _make_customer(username='ftappr', phone='1700000093')
        self.admin = _make_admin(username='ftappradmin')
        OrderWalletSettings.load()
        _set_thresholds(subscription='500.00', regular='1000.00')

    def test_first_approve_credits_normally(self):
        _, txn, _ = _recharge(self.customer, '500.00', 'ft-appr-1')
        result = approve_recharge(txn, reviewed_by=self.admin)
        self.assertEqual(result.status, WalletTransaction.Status.COMPLETED)
        wallet = get_or_create_wallet(self.customer)
        self.assertEqual(wallet.balance, Decimal('500.00'))

    def test_second_below_regular_approve_blocked(self):
        # Pre-existing race: two below-regular pendings (simulate legacy overlap).
        wallet = get_or_create_wallet(self.customer)
        first = WalletTransaction.objects.create(
            wallet=wallet,
            type=WalletTransaction.Type.RECHARGE,
            direction=WalletTransaction.Direction.CREDIT,
            amount=Decimal('500.00'),
            balance_after=None,
            status=WalletTransaction.Status.PENDING,
            method=WalletTransaction.Method.BKASH,
            external_ref='ft-race-1',
        )
        second = WalletTransaction.objects.create(
            wallet=wallet,
            type=WalletTransaction.Type.RECHARGE,
            direction=WalletTransaction.Direction.CREDIT,
            amount=Decimal('500.00'),
            balance_after=None,
            status=WalletTransaction.Status.PENDING,
            method=WalletTransaction.Method.BKASH,
            external_ref='ft-race-2',
        )
        approve_recharge(first, reviewed_by=self.admin)
        with self.assertRaises(FirstTimeFloorConflictError) as ctx:
            approve_recharge(second, reviewed_by=self.admin)
        self.assertEqual(ctx.exception.code, 'FIRST_TIME_FLOOR_CONFLICT')
        second.refresh_from_db()
        self.assertEqual(second.status, WalletTransaction.Status.PENDING)


class WalletSummaryFirstTimeFieldsTests(TestCase):
    def setUp(self):
        self.customer = _make_customer(username='ftapi', phone='1700000094')
        self.admin = _make_admin(username='ftapiadmin')
        OrderWalletSettings.load()
        _set_thresholds(subscription='500.00', regular='1000.00')
        self.client = APIClient()
        self.client.force_authenticate(user=self.customer.user)

    def test_first_time_wallet_summary(self):
        resp = self.client.get(reverse('wallet:wallet-detail'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['is_first_time_recharge'])
        self.assertEqual(resp.data['effective_minimum_recharge_amount'], '500.00')
        self.assertEqual(resp.data['minimum_recharge_amount'], '1000.00')

    def test_returning_wallet_summary(self):
        _complete_recharge(self.customer, '500.00', 'ft-api-1', self.admin)
        resp = self.client.get(reverse('wallet:wallet-detail'))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data['is_first_time_recharge'])
        self.assertEqual(resp.data['effective_minimum_recharge_amount'], '1000.00')
        self.assertEqual(resp.data['minimum_recharge_amount'], '1000.00')

    def test_recharge_api_reports_effective_minimum(self):
        resp = self.client.post(
            reverse('wallet:wallet-recharge'),
            {
                'amount': '100.00',
                'payment_method': 'bkash',
                'transaction_id': 'ft-api-low',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['code'], 'RECHARGE_BELOW_MINIMUM')
        self.assertEqual(resp.data['minimum_recharge_amount'], '500.00')
