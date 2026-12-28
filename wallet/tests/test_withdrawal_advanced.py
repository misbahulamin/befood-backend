"""Advanced withdrawal settings, charges, accounts, and API coverage."""

from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from admin_wallet.models import AdminWalletTransaction
from admin_wallet.services.ledger import get_or_create_platform_wallet
from orders.models import OrderWalletSettings
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import WalletTransaction
from wallet.services.funding import approve_withdraw, request_withdraw
from wallet.services.ledger import credit_wallet, get_or_create_wallet
from wallet.services.withdrawal_accounts import (
    WithdrawalAccountError,
    mask_account_number,
    validate_payout_account,
)
from wallet.services.withdrawal_charges import (
    WithdrawalChargeError,
    calculate_withdrawal_charge_for_method,
)
from wallet.services.withdrawal_settings import (
    WithdrawalSettingsError,
    ensure_withdrawal_method_defaults,
    update_withdrawal_method_settings,
    update_withdrawal_methods_bulk,
)
from wallet.services.withdrawable import compute_maximum_withdrawable
from wallet.tests.withdraw_helpers import (
    DEFAULT_BANK_PAYOUT,
    DEFAULT_BKASH_PAYOUT,
    request_test_withdraw,
    set_method_fixed_fee,
)


class WithdrawalSettingsTests(TestCase):
    def test_defaults_seeded_enabled_zero_fees(self):
        rows = ensure_withdrawal_method_defaults()
        self.assertEqual(len(rows), 3)
        by_method = {row.method: row for row in rows}
        for code in ('bkash', 'nagad', 'bank'):
            self.assertTrue(by_method[code].is_enabled)
            self.assertEqual(by_method[code].fixed_fee, Decimal('0.00'))
            self.assertEqual(by_method[code].percent_fee, Decimal('0.0000'))

    def test_rejects_negative_fees_and_formula(self):
        ensure_withdrawal_method_defaults()
        with self.assertRaises(WithdrawalSettingsError):
            update_withdrawal_method_settings('bkash', fixed_fee=Decimal('-1.00'))
        with self.assertRaises(WithdrawalSettingsError):
            update_withdrawal_methods_bulk(
                [{'method': 'bkash', 'formula': 'amount * 0.02'}]
            )


class WithdrawalChargeCalculatorTests(TestCase):
    def setUp(self):
        ensure_withdrawal_method_defaults()

    def test_percent_with_base_adjustment_example(self):
        update_withdrawal_method_settings(
            'bkash',
            fixed_fee=Decimal('0.00'),
            percent_fee=Decimal('2.00'),
            percent_base_adjustment=Decimal('5.00'),
        )
        result = calculate_withdrawal_charge_for_method(Decimal('400.00'), 'bkash')
        self.assertEqual(result.withdrawal_charge, Decimal('7.90'))
        self.assertEqual(result.net_payout_amount, Decimal('392.10'))

    def test_fixed_bank_charge_example(self):
        update_withdrawal_method_settings(
            'bank',
            fixed_fee=Decimal('10.00'),
            percent_fee=Decimal('0.00'),
        )
        result = calculate_withdrawal_charge_for_method(Decimal('400.00'), 'bank')
        self.assertEqual(result.withdrawal_charge, Decimal('10.00'))
        self.assertEqual(result.net_payout_amount, Decimal('390.00'))

    def test_charge_consumes_payout_rejected(self):
        update_withdrawal_method_settings('bkash', fixed_fee=Decimal('10.00'))
        with self.assertRaises(WithdrawalChargeError):
            calculate_withdrawal_charge_for_method(Decimal('10.00'), 'bkash')

    def test_min_max_bounds(self):
        update_withdrawal_method_settings(
            'nagad',
            min_amount=Decimal('100.00'),
            max_amount=Decimal('500.00'),
        )
        with self.assertRaises(WithdrawalChargeError):
            calculate_withdrawal_charge_for_method(Decimal('50.00'), 'nagad')
        with self.assertRaises(WithdrawalChargeError):
            calculate_withdrawal_charge_for_method(Decimal('501.00'), 'nagad')
        result = calculate_withdrawal_charge_for_method(Decimal('100.00'), 'nagad')
        self.assertEqual(result.net_payout_amount, Decimal('100.00'))


class WithdrawalAccountValidationTests(TestCase):
    def setUp(self):
        ensure_withdrawal_method_defaults()

    def test_bkash_confirm_mismatch(self):
        with self.assertRaises(WithdrawalAccountError):
            validate_payout_account(
                'bkash',
                {
                    'account_number': '01712345678',
                    'confirm_account_number': '01712345679',
                },
            )

    def test_bkash_match_accepted(self):
        stored = validate_payout_account('bkash', DEFAULT_BKASH_PAYOUT)
        self.assertEqual(stored['account_number'], '01712345678')
        self.assertNotIn('confirm_account_number', stored)

    def test_bank_missing_holder_rejected(self):
        payload = dict(DEFAULT_BANK_PAYOUT)
        del payload['account_holder_name']
        with self.assertRaises(WithdrawalAccountError):
            validate_payout_account('bank', payload)

    def test_routing_optional_unless_configured(self):
        stored = validate_payout_account('bank', DEFAULT_BANK_PAYOUT)
        self.assertNotIn('routing_number', stored)
        update_withdrawal_method_settings('bank', routing_number_required=True)
        with self.assertRaises(WithdrawalAccountError):
            validate_payout_account('bank', DEFAULT_BANK_PAYOUT)
        payload = dict(DEFAULT_BANK_PAYOUT)
        payload['routing_number'] = '123456789'
        stored = validate_payout_account('bank', payload)
        self.assertEqual(stored['routing_number'], '123456789')

    def test_mask_account_number(self):
        self.assertEqual(mask_account_number('01712345678'), '*******5678')


class WithdrawableMathTests(TestCase):
    def test_active_700_100_yields_600(self):
        self.assertEqual(
            compute_maximum_withdrawable(
                Decimal('700.00'),
                Decimal('100.00'),
                has_active_subscription=True,
            ),
            Decimal('600.00'),
        )

    def test_unsubscribed_full_when_no_liability(self):
        self.assertEqual(
            compute_maximum_withdrawable(
                Decimal('250.00'),
                Decimal('100.00'),
                has_active_subscription=False,
                finalized_meal_liability=Decimal('0.00'),
            ),
            Decimal('250.00'),
        )

    def test_unsubscribed_subtracts_liability(self):
        self.assertEqual(
            compute_maximum_withdrawable(
                Decimal('250.00'),
                Decimal('100.00'),
                has_active_subscription=False,
                finalized_meal_liability=Decimal('30.00'),
            ),
            Decimal('220.00'),
        )


@override_settings(WALLET_MANUAL_FUNDING_ENABLED=True)
class AdvancedWithdrawServiceTests(TestCase):
    def setUp(self):
        ensure_withdrawal_method_defaults()
        self.user = User.objects.create_user(
            username='wadv',
            email='wadv@example.com',
            password='pass',
        )
        self.profile = CustomerProfile.objects.create(
            user=self.user,
            phone='1710000099',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.wallet = get_or_create_wallet(self.profile)
        self.admin = User.objects.create_user(
            username='wadmin',
            email='wadmin@example.com',
            password='pass',
            is_staff=True,
        )
        AdminProfile.objects.create(user=self.admin, is_verified=True)
        platform = get_or_create_platform_wallet()
        platform.balance = Decimal('10000.00')
        platform.save(update_fields=['balance', 'updated_at'])
        settings_obj = OrderWalletSettings.load()
        settings_obj.meal_stop_threshold = Decimal('0.00')
        settings_obj.save(update_fields=['meal_stop_threshold', 'updated_at'])
        credit_wallet(self.wallet, Decimal('500.00'))

    def test_snapshot_immutable_after_fee_change(self):
        set_method_fixed_fee('bkash', Decimal('10.00'))
        _, txn, _ = request_test_withdraw(self.profile, Decimal('100.00'))
        self.assertEqual(txn.withdrawal_charge, Decimal('10.00'))
        self.assertEqual(txn.net_payout_amount, Decimal('90.00'))
        set_method_fixed_fee('bkash', Decimal('20.00'))
        txn.refresh_from_db()
        self.assertEqual(txn.withdrawal_charge, Decimal('10.00'))
        self.assertEqual(
            txn.charge_config_snapshot['fixed_fee'],
            '10.00',
        )

    def test_approve_debits_net_custody(self):
        set_method_fixed_fee('bank', Decimal('10.00'))
        _, txn, _ = request_withdraw(
            self.profile,
            Decimal('100.00'),
            method='bank',
            payout_account=DEFAULT_BANK_PAYOUT,
        )
        platform = get_or_create_platform_wallet()
        platform.balance = Decimal('1000.00')
        platform.save(update_fields=['balance', 'updated_at'])
        before = platform.balance
        approve_withdraw(
            txn,
            reviewed_by=self.admin,
            external_ref='EXT-1',
            admin_note='paid via bank',
        )
        platform.refresh_from_db()
        txn.refresh_from_db()
        self.assertEqual(txn.status, WalletTransaction.Status.COMPLETED)
        self.assertEqual(txn.external_ref, 'EXT-1')
        self.assertEqual(txn.admin_note, 'paid via bank')
        self.assertEqual(platform.balance, before - Decimal('90.00'))
        custody = AdminWalletTransaction.objects.filter(
            customer_wallet_transaction=txn,
            type=AdminWalletTransaction.Type.CUSTOMER_WITHDRAW,
        ).get()
        self.assertEqual(custody.amount, Decimal('90.00'))


@override_settings(WALLET_MANUAL_FUNDING_ENABLED=True)
class AdvancedWithdrawAPITests(APITestCase):
    def setUp(self):
        ensure_withdrawal_method_defaults()
        self.user = User.objects.create_user(
            username='wapi',
            email='wapi@example.com',
            password='pass',
        )
        customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.user.groups.add(customer_group)
        self.profile = CustomerProfile.objects.create(
            user=self.user,
            phone='1710000088',
            occupation=CustomerProfile.Occupation.STUDENT,
            is_bachelor=True,
            is_email_verified=True,
        )
        self.wallet = get_or_create_wallet(self.profile)
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        credit_wallet(self.wallet, Decimal('700.00'))
        settings_obj = OrderWalletSettings.load()
        settings_obj.meal_stop_threshold = Decimal('100.00')
        settings_obj.minimum_recharge_amount = Decimal('0.00')
        settings_obj.min_wallet_balance_to_order = Decimal('0.00')
        settings_obj.save(
            update_fields=[
                'meal_stop_threshold',
                'minimum_recharge_amount',
                'min_wallet_balance_to_order',
                'updated_at',
            ]
        )

        self.admin_user = User.objects.create_user(
            username='wapiadmin',
            email='wapiadmin@example.com',
            password='pass',
            is_staff=True,
        )
        admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.admin_user.groups.add(admin_group)
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        admin_token = Token.objects.create(user=self.admin_user)
        self.admin_client = self.client_class()
        self.admin_client.credentials(HTTP_AUTHORIZATION=f'Token {admin_token.key}')

    def test_methods_list_omits_disabled(self):
        update_withdrawal_method_settings('nagad', is_enabled=False)
        url = reverse('wallet:wallet-withdrawal-methods')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        methods = {row['method'] for row in response.data}
        self.assertIn('bkash', methods)
        self.assertIn('bank', methods)
        self.assertNotIn('nagad', methods)

    def test_preview_and_amount_only_rejected(self):
        set_method_fixed_fee('bank', Decimal('10.00'))
        preview_url = reverse('wallet:wallet-withdraw-preview')
        response = self.client.post(
            preview_url,
            {'amount': '400.00', 'method': 'bank'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['withdrawal_charge'], '10.00')
        self.assertEqual(response.data['net_payout_amount'], '390.00')

        withdraw_url = reverse('wallet:wallet-withdraw')
        bad = self.client.post(withdraw_url, {'amount': '100.00'}, format='json')
        self.assertIn(bad.status_code, (400, 422))

    def test_admin_settings_get_patch(self):
        url = reverse('web_wallet_funding:withdrawal-settings')
        denied = self.client.get(url)
        self.assertEqual(denied.status_code, 403)
        ok = self.admin_client.get(url)
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(len(ok.data), 3)
        patched = self.admin_client.patch(
            url,
            {
                'methods': [
                    {
                        'method': 'bkash',
                        'fixed_fee': '5.00',
                        'percent_fee': '1.5000',
                    }
                ]
            },
            format='json',
        )
        self.assertEqual(patched.status_code, 200)
        bkash = next(row for row in patched.data if row['method'] == 'bkash')
        self.assertEqual(bkash['fixed_fee'], '5.00')
        self.assertEqual(bkash['percent_fee'], '1.5000')

        formula = self.admin_client.patch(
            url,
            {'methods': [{'method': 'bkash', 'formula': 'x*2'}]},
            format='json',
        )
        self.assertIn(formula.status_code, (400, 422))
