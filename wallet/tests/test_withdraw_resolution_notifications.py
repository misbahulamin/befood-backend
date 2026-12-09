from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group, User
from django.test import TestCase

from admin_wallet.services.ledger import get_or_create_platform_wallet
from user_management.models import AdminProfile, CustomerProfile, DeviceToken
from wallet.models import WalletTransaction
from wallet.tests.withdraw_helpers import request_test_withdraw
from wallet.services.funding import (
    FundingRequestConflictError,
    approve_withdraw,
    reject_withdraw,
    request_withdraw,
)
from wallet.services.ledger import credit_wallet, get_or_create_wallet


def _make_customer(username='wd_notify_u1', phone='1713333333', verified=True):
    user = User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='StrongPassword123',
        first_name='Karim',
        last_name='Ali',
    )
    group, _ = Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(group)
    profile = CustomerProfile.objects.create(
        user=user,
        phone=phone,
        occupation=CustomerProfile.Occupation.STUDENT,
        is_bachelor=True,
        is_email_verified=verified,
    )
    return user, profile


def _make_admin(username='wd_notify_admin'):
    user = User.objects.create_user(
        username=username,
        email=f'{username}@example.com',
        password='StrongPassword123',
        is_active=True,
    )
    group, _ = Group.objects.get_or_create(name='ADMIN')
    user.groups.add(group)
    AdminProfile.objects.create(user=user, is_verified=True)
    return user


class WithdrawResolutionNotificationTests(TestCase):
    def setUp(self):
        self.user, self.profile = _make_customer()
        self.admin = _make_admin()
        self.wallet = get_or_create_wallet(self.profile)
        platform = get_or_create_platform_wallet()
        platform.balance = Decimal('10000.00')
        platform.save(update_fields=['balance', 'updated_at'])
        credit_wallet(self.wallet, Decimal('500.00'))
        self.wallet.refresh_from_db()

    def _pending_withdraw(self, amount='100.00'):
        _, txn, created = request_test_withdraw(self.profile, Decimal(amount))
        self.assertTrue(created)
        return txn

    def test_approve_sends_debit_notify_with_amount_and_balance(self):
        DeviceToken.objects.create(
            user=self.user,
            token='withdraw-device-1',
            platform=DeviceToken.Platform.ANDROID,
            is_active=True,
        )
        txn = self._pending_withdraw()
        self.wallet.refresh_from_db()
        balance_after_request = self.wallet.balance

        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens'
        ) as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                approve_withdraw(txn, reviewed_by=self.admin)

        self.wallet.refresh_from_db()
        txn.refresh_from_db()
        self.assertEqual(txn.status, WalletTransaction.Status.COMPLETED)
        self.assertEqual(self.wallet.balance, balance_after_request)

        self.assertEqual(send_push.call_count, 1)
        _tokens, title, body, data = send_push.call_args[0]
        self.assertEqual(title, 'Withdrawal Successful')
        self.assertIn('Your withdrawal of BDT 100.00 was successful.', body)
        self.assertIn(f'Available Balance: BDT {balance_after_request:.2f}.', body)
        self.assertIn('Net payout: BDT 100.00', body)
        self.assertIn('উইথড্রল সফল', body)
        self.assertEqual(data['type'], 'wallet_withdraw_approved')
        self.assertEqual(data['screen'], 'wallet')
        self.assertEqual(data['amount'], '100.00')
        self.assertEqual(data['net_payout_amount'], '100.00')
        self.assertEqual(data['balance'], f'{balance_after_request:.2f}')
        self.assertEqual(data['entity_id'], str(txn.public_id))

    def test_reject_sends_rejection_notify_with_reason(self):
        DeviceToken.objects.create(
            user=self.user,
            token='withdraw-device-2',
            platform=DeviceToken.Platform.ANDROID,
            is_active=True,
        )
        txn = self._pending_withdraw(amount='80.00')

        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens'
        ) as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                reject_withdraw(
                    txn,
                    reviewed_by=self.admin,
                    reason='docs incomplete',
                )

        self.wallet.refresh_from_db()
        txn.refresh_from_db()
        self.assertEqual(txn.status, WalletTransaction.Status.FAILED)
        self.assertEqual(self.wallet.balance, Decimal('500.00'))

        self.assertEqual(send_push.call_count, 1)
        _tokens, title, body, data = send_push.call_args[0]
        self.assertEqual(title, 'Withdrawal Failed')
        self.assertIn('BDT 80.00', body)
        self.assertIn('could not be completed', body)
        self.assertIn('Available Balance: BDT 500.00', body)
        self.assertIn('docs incomplete', body)
        self.assertIn('সম্পন্ন করা যায়নি', body)
        self.assertNotIn('Debited Successfully', body)
        self.assertNotIn('has been debited', body)
        self.assertEqual(data['type'], 'wallet_withdraw_rejected')
        self.assertEqual(data['screen'], 'wallet')
        self.assertEqual(data['amount'], '80.00')
        self.assertEqual(data['balance'], '500.00')
        self.assertEqual(data['rejection_reason'], 'docs incomplete')

    def test_pending_does_not_send_resolve_notify(self):
        DeviceToken.objects.create(
            user=self.user,
            token='withdraw-device-pending',
            platform=DeviceToken.Platform.ANDROID,
            is_active=True,
        )
        txn = self._pending_withdraw(amount='50.00')

        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens'
        ) as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                pass

        send_push.assert_not_called()
        txn.refresh_from_db()
        self.assertEqual(txn.status, WalletTransaction.Status.PENDING)

    def test_fcm_failure_keeps_ledger_intact_on_approve_and_reject(self):
        DeviceToken.objects.create(
            user=self.user,
            token='withdraw-device-fail',
            platform=DeviceToken.Platform.ANDROID,
            is_active=True,
        )
        approve_txn = self._pending_withdraw(amount='60.00')
        reject_txn = self._pending_withdraw(amount='40.00')

        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens',
            side_effect=RuntimeError('fcm boom'),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                approve_withdraw(approve_txn, reviewed_by=self.admin)
            with self.captureOnCommitCallbacks(execute=True):
                reject_withdraw(
                    reject_txn,
                    reviewed_by=self.admin,
                    reason='mismatch',
                )

        approve_txn.refresh_from_db()
        reject_txn.refresh_from_db()
        self.wallet.refresh_from_db()
        self.assertEqual(approve_txn.status, WalletTransaction.Status.COMPLETED)
        self.assertEqual(reject_txn.status, WalletTransaction.Status.FAILED)
        # 500 - 60 (approve reservation kept) + 40 released on reject = 440
        self.assertEqual(self.wallet.balance, Decimal('440.00'))

    def test_duplicate_resolve_does_not_resend(self):
        DeviceToken.objects.create(
            user=self.user,
            token='withdraw-device-dup',
            platform=DeviceToken.Platform.ANDROID,
            is_active=True,
        )
        txn = self._pending_withdraw(amount='70.00')

        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens'
        ) as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                approve_withdraw(txn, reviewed_by=self.admin)
            self.assertEqual(send_push.call_count, 1)

            with self.assertRaises(FundingRequestConflictError):
                with self.captureOnCommitCallbacks(execute=True):
                    approve_withdraw(txn, reviewed_by=self.admin)

            self.assertEqual(send_push.call_count, 1)

        reject_txn = self._pending_withdraw(amount='30.00')
        with mock.patch(
            'wallet.services.funding_customer_notifications.send_to_tokens'
        ) as send_push:
            with self.captureOnCommitCallbacks(execute=True):
                reject_withdraw(reject_txn, reviewed_by=self.admin, reason='hold')
            self.assertEqual(send_push.call_count, 1)

            with self.assertRaises(FundingRequestConflictError):
                with self.captureOnCommitCallbacks(execute=True):
                    reject_withdraw(
                        reject_txn,
                        reviewed_by=self.admin,
                        reason='hold again',
                    )

            self.assertEqual(send_push.call_count, 1)
