"""Shared withdraw fixtures for wallet tests after payout-method requirement."""

from decimal import Decimal

from wallet.services.funding import request_withdraw
from wallet.services.withdrawal_settings import (
    ensure_withdrawal_method_defaults,
    update_withdrawal_method_settings,
)

DEFAULT_BKASH_PAYOUT = {
    'account_number': '01712345678',
    'confirm_account_number': '01712345678',
}

DEFAULT_NAGAD_PAYOUT = {
    'account_number': '01812345678',
    'confirm_account_number': '01812345678',
}

DEFAULT_BANK_PAYOUT = {
    'bank_name': 'Demo Bank',
    'account_number': '1234567890',
    'account_holder_name': 'Test Customer',
    'branch_name': 'Gulshan',
}


def request_test_withdraw(profile, amount, **kwargs):
    """request_withdraw with default enabled bKash account details."""
    ensure_withdrawal_method_defaults()
    kwargs.setdefault('method', 'bkash')
    kwargs.setdefault('payout_account', dict(DEFAULT_BKASH_PAYOUT))
    return request_withdraw(profile, amount, **kwargs)


def set_method_fixed_fee(method: str, fee: Decimal) -> None:
    ensure_withdrawal_method_defaults()
    update_withdrawal_method_settings(method, fixed_fee=fee)
