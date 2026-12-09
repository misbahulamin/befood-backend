"""Payout account field descriptors, validation, masking, and fingerprints."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from wallet.models import WITHDRAWAL_METHOD_CODES, WithdrawalMethodSettings
from wallet.services.withdrawal_settings import (
    WithdrawalSettingsError,
    get_withdrawal_method_settings,
)

MOBILE_ACCOUNT_RE = re.compile(r'^01[3-9]\d{8}$')


class WithdrawalAccountError(WithdrawalSettingsError):
    def __init__(self, message, *, code: str = 'INVALID_PAYOUT_ACCOUNT'):
        super().__init__(message, code=code)


FIELD_ACCOUNT_NUMBER = {
    'name': 'account_number',
    'label': 'Account number',
    'input_type': 'tel',
    'required': True,
}
FIELD_CONFIRM_ACCOUNT = {
    'name': 'confirm_account_number',
    'label': 'Confirm account number',
    'input_type': 'tel',
    'required': True,
}
FIELD_BANK_NAME = {
    'name': 'bank_name',
    'label': 'Bank name',
    'input_type': 'text',
    'required': True,
}
FIELD_ACCOUNT_HOLDER = {
    'name': 'account_holder_name',
    'label': 'Account holder name',
    'input_type': 'text',
    'required': True,
}
FIELD_BRANCH = {
    'name': 'branch_name',
    'label': 'Branch name',
    'input_type': 'text',
    'required': True,
}


def _routing_field(*, required: bool) -> dict[str, Any]:
    return {
        'name': 'routing_number',
        'label': 'Routing number',
        'input_type': 'text',
        'required': required,
    }


def required_fields_for_method(settings_obj: WithdrawalMethodSettings) -> list[dict[str, Any]]:
    if settings_obj.method in (
        WithdrawalMethodSettings.Method.BKASH,
        WithdrawalMethodSettings.Method.NAGAD,
    ):
        return [FIELD_ACCOUNT_NUMBER, FIELD_CONFIRM_ACCOUNT]
    if settings_obj.method == WithdrawalMethodSettings.Method.BANK:
        return [
            FIELD_BANK_NAME,
            FIELD_ACCOUNT_NUMBER,
            FIELD_ACCOUNT_HOLDER,
            FIELD_BRANCH,
            _routing_field(required=bool(settings_obj.routing_number_required)),
        ]
    return []


def customer_method_descriptor(settings_obj: WithdrawalMethodSettings) -> dict[str, Any]:
    return {
        'method': settings_obj.method,
        'display_name': settings_obj.display_name,
        'is_enabled': settings_obj.is_enabled,
        'fixed_fee': f'{settings_obj.fixed_fee:.2f}',
        'percent_fee': f'{settings_obj.percent_fee:.4f}',
        'percent_base_adjustment': f'{settings_obj.percent_base_adjustment:.2f}',
        'min_amount': (
            None if settings_obj.min_amount is None else f'{settings_obj.min_amount:.2f}'
        ),
        'max_amount': (
            None if settings_obj.max_amount is None else f'{settings_obj.max_amount:.2f}'
        ),
        'required_fields': required_fields_for_method(settings_obj),
    }


def _require_str(payload: dict, field: str, *, max_len: int = 128) -> str:
    raw = payload.get(field)
    if raw is None:
        raise WithdrawalAccountError(
            {field: ['This field is required.']},
            code='MISSING_FIELD',
        )
    value = str(raw).strip()
    if not value:
        raise WithdrawalAccountError(
            {field: ['This field is required.']},
            code='MISSING_FIELD',
        )
    if len(value) > max_len:
        raise WithdrawalAccountError(
            {field: [f'Must be at most {max_len} characters.']},
            code='FIELD_TOO_LONG',
        )
    return value


def _normalize_mobile_account(value: str, *, field: str) -> str:
    digits = re.sub(r'\D', '', value)
    if digits.startswith('880') and len(digits) == 13:
        digits = '0' + digits[3:]
    if not MOBILE_ACCOUNT_RE.match(digits):
        raise WithdrawalAccountError(
            {field: ['Enter a valid Bangladesh mobile wallet number (01XXXXXXXXX).']},
            code='INVALID_MOBILE_ACCOUNT',
        )
    return digits


def validate_payout_account(
    method: str,
    account_payload: dict[str, Any] | None,
    *,
    settings_obj: WithdrawalMethodSettings | None = None,
) -> dict[str, Any]:
    """
    Validate and normalize payout account details for create.

    Confirm fields are validated then dropped from the stored payload.
    """
    normalized_method = (method or '').strip().lower()
    if normalized_method not in WITHDRAWAL_METHOD_CODES:
        raise WithdrawalAccountError(
            {'method': [f'Unknown withdrawal method: {normalized_method}.']},
            code='UNKNOWN_METHOD',
        )
    settings_obj = settings_obj or get_withdrawal_method_settings(normalized_method)
    if not settings_obj.is_enabled:
        raise WithdrawalAccountError(
            {'method': [f'Withdrawal method {normalized_method} is disabled.']},
            code='METHOD_DISABLED',
        )
    if not isinstance(account_payload, dict):
        raise WithdrawalAccountError(
            {'payout_account': ['Payout account details are required.']},
            code='MISSING_PAYOUT_ACCOUNT',
        )

    if normalized_method in (
        WithdrawalMethodSettings.Method.BKASH,
        WithdrawalMethodSettings.Method.NAGAD,
    ):
        account_number = _normalize_mobile_account(
            _require_str(account_payload, 'account_number', max_len=20),
            field='account_number',
        )
        confirm = _normalize_mobile_account(
            _require_str(account_payload, 'confirm_account_number', max_len=20),
            field='confirm_account_number',
        )
        if account_number != confirm:
            raise WithdrawalAccountError(
                {'confirm_account_number': ['Account numbers do not match.']},
                code='ACCOUNT_CONFIRM_MISMATCH',
            )
        return {
            'account_number': account_number,
        }

    # bank
    bank_name = _require_str(account_payload, 'bank_name', max_len=128)
    account_number = _require_str(account_payload, 'account_number', max_len=64)
    account_holder_name = _require_str(
        account_payload, 'account_holder_name', max_len=128
    )
    branch_name = _require_str(account_payload, 'branch_name', max_len=128)
    routing_raw = account_payload.get('routing_number')
    routing_number = ''
    if routing_raw is not None and str(routing_raw).strip():
        routing_number = str(routing_raw).strip()[:64]
    if settings_obj.routing_number_required and not routing_number:
        raise WithdrawalAccountError(
            {'routing_number': ['Routing number is required for bank withdrawals.']},
            code='ROUTING_REQUIRED',
        )
    result = {
        'bank_name': bank_name,
        'account_number': account_number,
        'account_holder_name': account_holder_name,
        'branch_name': branch_name,
    }
    if routing_number:
        result['routing_number'] = routing_number
    return result


def mask_account_number(account_number: str | None) -> str | None:
    if not account_number:
        return None
    digits = str(account_number).strip()
    if len(digits) <= 4:
        return '*' * len(digits)
    return f"{'*' * max(len(digits) - 4, 4)}{digits[-4:]}"


def payout_account_summary_for_customer(payout_account: dict | None) -> dict[str, Any] | None:
    if not payout_account:
        return None
    account_number = payout_account.get('account_number')
    summary: dict[str, Any] = {
        'masked_account_number': mask_account_number(account_number),
    }
    if payout_account.get('bank_name'):
        summary['bank_name'] = payout_account.get('bank_name')
    if payout_account.get('account_holder_name'):
        summary['account_holder_name'] = payout_account.get('account_holder_name')
    if payout_account.get('branch_name'):
        summary['branch_name'] = payout_account.get('branch_name')
    # Never include full account_number or routing_number for customers.
    return summary


def account_fingerprint(method: str, payout_account: dict[str, Any]) -> str:
    """Stable hash of method + normalized account identity for idempotency."""
    parts = [method.strip().lower()]
    for key in (
        'account_number',
        'bank_name',
        'account_holder_name',
        'branch_name',
        'routing_number',
    ):
        if key in payout_account and payout_account[key] is not None:
            parts.append(f'{key}={str(payout_account[key]).strip().lower()}')
    digest = hashlib.sha256('|'.join(parts).encode('utf-8')).hexdigest()
    return digest[:64]


CUSTOMER_STATUS_MAP = {
    'pending': 'Pending',
    'completed': 'Successful',
    'failed': 'Failed',
    'cancelled': 'Failed',
}


def customer_facing_withdraw_status(internal_status: str) -> str:
    return CUSTOMER_STATUS_MAP.get(internal_status, internal_status)
