"""Central Decimal withdrawal charge calculator."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from wallet.models import WithdrawalMethodSettings
from wallet.services.withdrawal_settings import (
    WithdrawalSettingsError,
    get_withdrawal_method_settings,
    snapshot_method_settings,
)

MONEY_QUANT = Decimal('0.01')


class WithdrawalChargeError(WithdrawalSettingsError):
    """Charge preview/create validation failure."""

    def __init__(self, message, *, code: str = 'INVALID_WITHDRAWAL_CHARGE'):
        super().__init__(message, code=code)


@dataclass(frozen=True)
class WithdrawalChargeResult:
    gross_amount: Decimal
    withdrawal_charge: Decimal
    net_payout_amount: Decimal
    method: str
    snapshot: dict[str, Any]


def _quantize_money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANT)


def calculate_withdrawal_charge(
    gross_amount: Decimal,
    settings_obj: WithdrawalMethodSettings,
) -> WithdrawalChargeResult:
    """
    Compute charge and net payout for an enabled method.

    percent_base = max(gross - base_adjustment, 0)
    charge = fixed_fee + (percent_base * percent_fee / 100)
    net = gross - charge
    """
    gross = _quantize_money(gross_amount)
    if gross <= Decimal('0.00'):
        raise WithdrawalChargeError(
            {'amount': ['Amount must be greater than zero.']},
            code='INVALID_AMOUNT',
        )

    if not settings_obj.is_enabled:
        raise WithdrawalChargeError(
            {'method': [f'Withdrawal method {settings_obj.method} is disabled.']},
            code='METHOD_DISABLED',
        )

    if settings_obj.min_amount is not None and gross < settings_obj.min_amount:
        raise WithdrawalChargeError(
            {
                'amount': [
                    f'Minimum withdrawal for {settings_obj.method} is '
                    f'{settings_obj.min_amount.quantize(MONEY_QUANT):.2f}.'
                ]
            },
            code='BELOW_METHOD_MINIMUM',
        )
    if settings_obj.max_amount is not None and gross > settings_obj.max_amount:
        raise WithdrawalChargeError(
            {
                'amount': [
                    f'Maximum withdrawal for {settings_obj.method} is '
                    f'{settings_obj.max_amount.quantize(MONEY_QUANT):.2f}.'
                ]
            },
            code='ABOVE_METHOD_MAXIMUM',
        )

    fixed = _quantize_money(settings_obj.fixed_fee or Decimal('0.00'))
    percent = Decimal(settings_obj.percent_fee or 0)
    base_adj = _quantize_money(settings_obj.percent_base_adjustment or Decimal('0.00'))
    percent_base = max(gross - base_adj, Decimal('0.00'))
    percent_part = _quantize_money(percent_base * percent / Decimal('100'))
    charge = _quantize_money(fixed + percent_part)
    net = _quantize_money(gross - charge)

    if charge >= gross or net <= Decimal('0.00'):
        raise WithdrawalChargeError(
            {
                'amount': [
                    'Withdrawal charge must leave a net payout greater than zero.'
                ]
            },
            code='CHARGE_CONSUMES_PAYOUT',
        )

    snapshot = snapshot_method_settings(settings_obj)
    snapshot['calculation'] = {
        'gross_amount': f'{gross:.2f}',
        'percent_base': f'{percent_base:.2f}',
        'percent_part': f'{percent_part:.2f}',
        'fixed_fee': f'{fixed:.2f}',
        'withdrawal_charge': f'{charge:.2f}',
        'net_payout_amount': f'{net:.2f}',
    }

    return WithdrawalChargeResult(
        gross_amount=gross,
        withdrawal_charge=charge,
        net_payout_amount=net,
        method=settings_obj.method,
        snapshot=snapshot,
    )


def calculate_withdrawal_charge_for_method(
    gross_amount: Decimal,
    method: str,
) -> WithdrawalChargeResult:
    settings_obj = get_withdrawal_method_settings(method)
    return calculate_withdrawal_charge(gross_amount, settings_obj)


def resolve_net_payout(txn) -> Decimal:
    """Net payout for custody/display; legacy null net means gross amount."""
    if getattr(txn, 'net_payout_amount', None) is not None:
        return _quantize_money(txn.net_payout_amount)
    return _quantize_money(txn.amount)


def resolve_withdrawal_charge(txn) -> Decimal:
    if getattr(txn, 'withdrawal_charge', None) is not None:
        return _quantize_money(txn.withdrawal_charge)
    return Decimal('0.00')
