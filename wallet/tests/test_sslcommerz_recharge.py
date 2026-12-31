"""SSLCOMMERZ hosted checkout. The gateway is replaced at the HTTP boundary."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from unittest import mock, skipUnless

import requests
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from admin_wallet.models import AdminWalletTransaction
from wallet.models import GatewayRechargeSession, Wallet, WalletTransaction
from wallet.services import sslcommerz_client, sslcommerz_recharge
from wallet.services.funding import request_recharge
from wallet.services.ledger import get_or_create_wallet
from wallet.tests.test_manual_funding import _make_customer, _set_minimum_recharge_amount

Status = GatewayRechargeSession.Status
STORE_PASS = 'unit-test-pass'
GATEWAY_URL = 'https://sandbox.sslcommerz.com/EasyCheckOut/test123'

gateway_settings = override_settings(
    SSLCOMMERZ_ENABLED=True,
    SSLCOMMERZ_STORE_ID='unit-test-store',
    SSLCOMMERZ_STORE_PASS=STORE_PASS,
    SSLCOMMERZ_CALLBACK_BASE_URL='http://10.0.2.2:8000/',
    SSLCOMMERZ_IPN_BASE_URL='https://tunnel.example',
)


class FakeGateway:
    """Answers the three gateway endpoints and records each request."""

    def __init__(self):
        self.calls = []
        self.session = {
            'status': 'SUCCESS',
            'sessionkey': 'SESSION',
            'GatewayPageURL': GATEWAY_URL,
        }
        self.payments = {}
        self.attempts = []
        self.down = False

    def pay(self, session, **changes):
        val_id = f'val-{session.tran_id}'
        self.payments[val_id] = {
            'status': 'VALID',
            'tran_id': session.tran_id,
            'val_id': val_id,
            'amount': f'{session.amount:.2f}',
            'store_amount': '1.00',
            'currency': 'BDT',
            'currency_type': 'BDT',
            'currency_amount': f'{session.amount:.2f}',
            'bank_tran_id': 'BANK1',
            'card_type': 'VISA-Dutch Bangla',
            'card_no': '411111XXXXXX1111',
            'risk_level': '0',
            **changes,
        }
        return val_id

    def __call__(self, method, url, timeout=None, data=None, params=None):
        fields = data or params
        self.calls.append((method, url, fields))
        if self.down:
            raise requests.ConnectionError(f'failed: {url}?store_passwd={STORE_PASS}')
        if url.endswith(sslcommerz_client.SESSION_PATH):
            body = self.session
        elif url.endswith(sslcommerz_client.VALIDATION_PATH):
            body = self.payments.get(fields['val_id'], {'status': 'INVALID_TRANSACTION'})
        else:
            body = {'APIConnect': 'DONE', 'element': self.attempts}
        response = mock.Mock()
        response.json.return_value = body
        return response


def signed(session, status, val_id=''):
    data = {
        'tran_id': session.tran_id,
        'status': status,
        'val_id': val_id,
        'amount': f'{session.amount:.2f}',
    }
    text = '&'.join(
        f'{key}={value}'
        for key, value in sorted(
            {**data, 'store_passwd': hashlib.md5(STORE_PASS.encode()).hexdigest()}.items()
        )
    )
    return {
        **data,
        'verify_key': ','.join(data),
        'verify_sign': hashlib.md5(text.encode()).hexdigest(),
    }


class GatewayMixin:
    def setUp(self):
        super().setUp()
        self.gateway = FakeGateway()
        patcher = mock.patch.object(sslcommerz_client.requests, 'request', self.gateway)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user, self.profile = _make_customer(username='ssl_customer', phone='1788888888')
        self.wallet = get_or_create_wallet(self.profile)
        _set_minimum_recharge_amount(Decimal('100.00'))

    def start(self, amount='500.00', **kwargs):
        return sslcommerz_recharge.start_recharge(self.profile, amount, **kwargs)

    def balance(self):
        self.wallet.refresh_from_db()
        return self.wallet.balance

    def assert_credited_once(self, session, amount='500.00'):
        session.refresh_from_db()
        self.assertEqual(session.status, Status.COMPLETED)
        self.assertEqual(self.balance(), Decimal(amount))
        self.assertEqual(self.wallet.recharge_balance, Decimal(amount))
        txn = WalletTransaction.objects.get(wallet=self.wallet)
        self.assertEqual(session.wallet_transaction, txn)
        self.assertEqual(txn.status, 'completed')
        self.assertEqual(txn.balance_after, Decimal(amount))
        self.assertEqual(AdminWalletTransaction.objects.count(), 1)


@gateway_settings
class SslcommerzRechargeTests(GatewayMixin, APITestCase):
    def setUp(self):
        super().setUp()
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        self.create_url = reverse('wallet:wallet-sslcommerz-session-create')
        self.ipn_url = reverse('wallet:wallet-sslcommerz-ipn')

    def create(self, amount='500.00', key=None):
        headers = {'Idempotency-Key': key} if key else {}
        return self.client.post(self.create_url, {'amount': amount}, headers=headers)

    def ipn(self, data):
        self.client.credentials()
        return self.client.post(self.ipn_url, data)

    def callback(self, outcome, data):
        self.client.credentials()
        url = reverse('wallet:wallet-sslcommerz-callback', kwargs={'outcome': outcome})
        return self.client.post(url, data)

    def detail(self, session):
        return self.client.get(
            reverse('wallet:wallet-sslcommerz-session-detail', args=[session.public_id])
        )

    # Starting a payment

    def test_create_returns_gateway_url_without_credit(self):
        response = self.create()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['gateway_url'], GATEWAY_URL)
        self.assertEqual(response.data['status'], 'pending')
        self.assertTrue(response.data['is_sandbox'])
        self.assertEqual(self.balance(), Decimal('0.00'))
        self.assertFalse(WalletTransaction.objects.exists())
        self.assertNotIn(STORE_PASS, str(response.data))

        method, url, fields = self.gateway.calls[0]
        self.assertEqual((method, url), (
            'POST', 'https://sandbox.sslcommerz.com/gwprocess/v4/api.php'
        ))
        self.assertEqual(fields['total_amount'], '500.00')
        self.assertLessEqual(len(fields['tran_id']), 30)
        self.assertEqual(
            fields['success_url'],
            'http://10.0.2.2:8000/wallet/recharge/sslcommerz/callback/success/',
        )
        self.assertEqual(
            fields['ipn_url'], 'https://tunnel.example/wallet/recharge/sslcommerz/ipn/'
        )

    def test_same_idempotency_key_opens_one_session(self):
        first, second = self.create(key='k1'), self.create(key='k1')
        self.assertEqual(first.data['public_id'], second.data['public_id'])
        self.assertEqual(len(self.gateway.calls), 1)
        self.assertEqual(self.create(amount='600.00', key='k1').status_code, 409)

    def test_amount_rules(self):
        below = self.create('99.99')
        self.assertEqual(below.status_code, 400)
        self.assertEqual(below.data['code'], 'RECHARGE_BELOW_MINIMUM')
        for amount in ('0', '-5', '100000.01', '100.001', 'abc'):
            self.assertEqual(self.create(amount).status_code, 400, amount)
        _set_minimum_recharge_amount(Decimal('0.00'))
        self.assertEqual(self.create('9.99').data['minimum_recharge_amount'], '10.00')
        self.assertEqual(self.gateway.calls, [])

    def test_frozen_wallet_cannot_start(self):
        Wallet.objects.update(status='frozen')
        self.assertEqual(self.create().status_code, 400)
        self.assertEqual(self.gateway.calls, [])

    def test_requires_login(self):
        self.client.credentials()
        self.assertIn(self.create().status_code, (401, 403))

    def test_disabled_or_without_credentials(self):
        config = reverse('wallet:wallet-sslcommerz-config')
        self.assertTrue(self.client.get(config).data['enabled'])
        for off in ({'SSLCOMMERZ_ENABLED': False}, {'SSLCOMMERZ_STORE_PASS': ''}):
            with override_settings(**off):
                self.assertFalse(self.client.get(config).data['enabled'])
                response = self.create()
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.data['code'], 'ONLINE_RECHARGE_DISABLED')
        self.assertFalse(GatewayRechargeSession.objects.exists())

    def test_gateway_down_fails_session_and_hides_password(self):
        self.gateway.down = True
        with self.assertLogs('wallet.services.sslcommerz_client', 'WARNING') as logs:
            response = self.create()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(STORE_PASS, str(logs.output) + str(response.data))
        self.assertEqual(GatewayRechargeSession.objects.get().status, Status.FAILED)

    def test_refuses_gateway_page_on_another_site(self):
        for url in ('http://sandbox.sslcommerz.com/x', 'https://evilsslcommerz.com/x', ''):
            self.gateway.session['GatewayPageURL'] = url
            self.assertEqual(self.create().status_code, 502, url)

    # Confirming a payment

    def test_ipn_success_credits_and_completes_side_effects(self):
        session = self.start()
        val_id = self.gateway.pay(session)
        with mock.patch(
            'wallet.services.funding_customer_notifications.notify_customer_recharge_approved'
        ) as notify, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.ipn(signed(session, 'VALID', val_id)).status_code, 200)
        self.assert_credited_once(session)
        txn = session.wallet_transaction
        notify.assert_called_once_with(txn.pk)
        self.assertEqual((txn.method, txn.external_ref), ('sslcommerz', session.tran_id))
        self.assertTrue(txn.invoice_number)
        self.assertIsNone(txn.reviewed_by)
        self.assertNotIn('411111', str(txn.metadata) + str(session.gateway_data))

    def test_duplicate_ipn_callback_and_status_credit_once(self):
        session = self.start()
        val_id = self.gateway.pay(session)
        self.detail(session)
        for _ in range(3):
            self.assertEqual(self.ipn(signed(session, 'VALID', val_id)).status_code, 200)
        self.gateway.payments[val_id]['status'] = 'VALIDATED'
        page = self.callback('success', {'tran_id': session.tran_id, 'val_id': val_id})
        self.assertContains(page, 'data-state="completed"')
        sslcommerz_recharge.refresh_session(session)
        self.assert_credited_once(session)

    def test_ipn_with_bad_signature_is_refused(self):
        session = self.start()
        val_id = self.gateway.pay(session)
        good = signed(session, 'VALID', val_id)
        unsigned_status = {**good, 'verify_key': 'tran_id'}
        for data in (
            {**good, 'verify_sign': '0' * 32},
            {**good, 'verify_sign': 'ঋ'},
            {**good, 'amount': '1.00'},
            {key: value for key, value in good.items() if key != 'verify_sign'},
            unsigned_status,
            {},
        ):
            self.assertEqual(self.ipn(data).status_code, 400)
        self.assertEqual(self.balance(), Decimal('0.00'))

    def test_signed_ipn_is_not_enough_without_validation(self):
        session = self.start()
        with self.assertLogs('wallet.services.sslcommerz_recharge', 'WARNING'):
            self.ipn(signed(session, 'VALID', 'unknown-val-id'))
        session.refresh_from_db()
        self.assertEqual(session.status, Status.PENDING)
        self.assertEqual(self.balance(), Decimal('0.00'))

    def test_payment_of_another_session_is_refused(self):
        cheap, expensive = self.start('100.00'), self.start('5000.00')
        val_id = self.gateway.pay(cheap)
        with self.assertLogs('wallet.services.sslcommerz_recharge', 'WARNING'):
            self.callback('success', {'tran_id': expensive.tran_id, 'val_id': val_id})
        expensive.refresh_from_db()
        self.assertEqual(expensive.status, Status.PENDING)
        self.assertEqual(self.balance(), Decimal('0.00'))

    def test_wrong_amount_currency_or_risk_is_held_for_review(self):
        cases = (
            ({'amount': '10.00'}, 'amount_mismatch'),
            ({'currency_amount': '10.00'}, 'amount_mismatch'),
            ({'amount': 'x'}, 'amount_mismatch'),
            ({'currency_type': 'USD'}, 'currency_mismatch'),
            ({'risk_level': '1'}, 'high_risk'),
        )
        for changes, reason in cases:
            session = self.start()
            val_id = self.gateway.pay(session, **changes)
            with self.assertLogs('wallet.services.sslcommerz_recharge', 'ERROR'):
                self.ipn(signed(session, 'VALID', val_id))
            session.refresh_from_db()
            self.assertEqual((session.status, session.failure_reason), (Status.REVIEW, reason))
        self.assertEqual(self.balance(), Decimal('0.00'))
        self.assertFalse(WalletTransaction.objects.exists())

    def test_ipn_asks_for_retry_when_validation_is_down(self):
        session = self.start()
        val_id = self.gateway.pay(session)
        self.gateway.down = True
        self.assertEqual(self.ipn(signed(session, 'VALID', val_id)).status_code, 503)
        self.gateway.down = False
        self.assertEqual(self.ipn(signed(session, 'VALID', val_id)).status_code, 200)
        self.assert_credited_once(session)

    def test_paid_money_is_credited_to_a_wallet_frozen_meanwhile(self):
        session = self.start()
        Wallet.objects.update(status='frozen')
        self.ipn(signed(session, 'VALID', self.gateway.pay(session)))
        self.assert_credited_once(session)

    def test_first_time_floor_does_not_block_collected_money(self):
        first, second = self.start('100.00'), self.start('100.00')
        self.ipn(signed(first, 'VALID', self.gateway.pay(first)))
        settings_obj = sslcommerz_recharge.resolve_recharge_minimum(self.wallet)
        self.assertFalse(settings_obj.is_first_time)
        from orders.models import OrderWalletSettings

        OrderWalletSettings.objects.update(minimum_recharge_amount=Decimal('500.00'))
        self.ipn(signed(second, 'VALID', self.gateway.pay(second)))
        self.assertEqual(self.balance(), Decimal('200.00'))

    # Payments that did not happen

    def test_failure_and_cancellation(self):
        for outcome, ipn_status, expected in (
            ('fail', 'FAILED', Status.FAILED),
            ('cancel', 'CANCELLED', Status.CANCELLED),
        ):
            by_page, by_ipn = self.start(), self.start()
            page = self.callback(outcome, {'tran_id': by_page.tran_id})
            self.assertContains(page, f'data-state="{expected}"')
            self.ipn(signed(by_ipn, ipn_status))
            for session in (by_page, by_ipn):
                session.refresh_from_db()
                self.assertEqual(session.status, expected)
        self.assertEqual(self.balance(), Decimal('0.00'))

    def test_late_confirmation_wins_over_cancel_but_not_the_reverse(self):
        session = self.start()
        self.callback('cancel', {'tran_id': session.tran_id})
        self.ipn(signed(session, 'VALID', self.gateway.pay(session)))
        self.assert_credited_once(session)
        self.callback('fail', {'tran_id': session.tran_id})
        self.ipn(signed(session, 'FAILED'))
        self.assert_credited_once(session)

    def test_success_page_never_trusts_the_browser(self):
        session = self.start()
        with self.assertLogs('wallet.services.sslcommerz_recharge', 'WARNING'):
            page = self.callback(
                'success', {'tran_id': session.tran_id, 'status': 'VALID', 'val_id': 'made-up'}
            )
        self.assertContains(page, 'data-state="processing"')
        self.assertContains(self.callback('success', {}), 'data-state="processing"')
        url = reverse('wallet:wallet-sslcommerz-callback', kwargs={'outcome': 'success'})
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.balance(), Decimal('0.00'))

    # Status check

    def test_status_check_credits_when_ipn_never_arrived(self):
        session = self.start()
        val_id = self.gateway.pay(session)
        self.gateway.attempts = [
            {'status': 'FAILED', 'val_id': ''},
            {'status': 'VALID', 'val_id': val_id},
        ]
        response = self.detail(session)
        self.assertEqual(response.data['status'], 'completed')
        self.assertIsNone(response.data['gateway_url'])
        self.assert_credited_once(session)
        self.assertEqual(
            str(response.data['wallet_transaction_public_id']),
            str(WalletTransaction.objects.get().public_id),
        )

    def test_status_check_is_throttled_and_survives_outage(self):
        session = self.start()
        self.gateway.down = True
        self.assertEqual(self.detail(session).data['status'], 'pending')
        calls = len(self.gateway.calls)
        self.detail(session)
        self.assertEqual(len(self.gateway.calls), calls)

    def test_status_check_marks_failed_cancelled_and_expired(self):
        for states, expected in (
            (['FAILED'], 'failed'), (['CANCELLED'], 'cancelled'), (['PENDING'], 'pending'),
        ):
            session = self.start()
            self.gateway.attempts = [{'status': state} for state in states]
            self.assertEqual(self.detail(session).data['status'], expected)
        self.gateway.attempts = []
        old = self.start()
        GatewayRechargeSession.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(hours=2)
        )
        self.assertEqual(self.detail(old).data['status'], 'expired')

    def test_customer_cannot_see_another_customers_session(self):
        session = self.start()
        other, _ = _make_customer(username='ssl_other', phone='1777777777')
        token = Token.objects.create(user=other)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        self.assertEqual(self.detail(session).status_code, 404)

    # Existing behaviour

    def test_manual_recharge_does_not_accept_the_gateway_method(self):
        response = self.client.post(
            reverse('wallet:wallet-recharge'),
            {'amount': '500', 'payment_method': 'sslcommerz', 'transaction_id': 'X1'},
        )
        self.assertEqual(response.status_code, 400)
        _, txn, _ = request_recharge(
            self.profile, '500', payment_method='bkash', transaction_id='X1'
        )
        self.assertEqual(txn.status, 'pending')

    def test_production_settings_keep_the_sandbox_off(self):
        from pathlib import Path

        from django.conf import settings

        text = (Path(settings.BASE_DIR) / 'core/settings/prod.py').read_text(encoding='utf-8')
        self.assertIn('\nSSLCOMMERZ_ENABLED = False\n', text.replace('\r\n', '\n'))


@gateway_settings
class SslcommerzConcurrencyTests(GatewayMixin, TransactionTestCase):
    @skipUnless(connection.vendor == 'postgresql', 'Needs row locks.')
    def test_simultaneous_confirmations_credit_once(self):
        session = self.start()
        val_id = self.gateway.pay(session)

        def confirm(_):
            try:
                stale = GatewayRechargeSession.objects.get(pk=session.pk)
                return sslcommerz_recharge.confirm_payment(stale, val_id).status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(set(pool.map(confirm, range(8))), {'completed'})
        self.assert_credited_once(session)

    @skipUnless(connection.vendor == 'postgresql', 'Needs row locks.')
    def test_simultaneous_starts_with_one_key_open_one_session(self):
        def start(_):
            try:
                return self.start(idempotency_key='same').pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(len(set(pool.map(start, range(4)))), 1)
        self.assertEqual(len(self.gateway.calls), 1)
