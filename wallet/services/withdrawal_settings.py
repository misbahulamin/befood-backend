"""Withdrawal method settings helpers and validation."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from django.core.exceptions import ValidationError
from django.db import transaction

from wallet.models import (
    DEFAULT_WITHDRAWAL_METHOD_DISPLAY_NAMES,
    WITHDRAWAL_METHOD_CODES,
    WithdrawalMethodSettings,
)

MONEY_QUANT = Decimal('0.01')
PERCENT_QUANT = Decimal('0.0001')


class WithdrawalSettingsError(ValidationError):
    """Invalid withdrawal method configuration."""

    def __init__(self, message, *, code: str = 'INVALID_WITHDRAWAL_SETTINGS'):
        super().__init__(message, code=code)
        self.code = code


def _as_money(value, *, field: str) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(MONEY_QUANT)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise WithdrawalSettingsError(
            {field: ['Must be a valid decimal amount with up to 2 places.']},
            code='INVALID_MONEY',
        ) from exc
    if amount < Decimal('0.00'):
        raise WithdrawalSettingsError(
            {field: ['Must be greater than or equal to 0.00.']},
            code='NEGATIVE_FEE',
        )
    return amount


def _as_percent(value, *, field: str) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(PERCENT_QUANT)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise WithdrawalSettingsError(
            {field: ['Must be a valid percentage with up to 4 decimal places.']},
            code='INVALID_PERCENT',
        ) from exc
    if amount < Decimal('0.00'):
        raise WithdrawalSettingsError(
            {field: ['Must be greater than or equal to 0.00.']},
            code='NEGATIVE_FEE',
        )
    return amount


def _as_optional_money(value, *, field: str) -> Decimal | None:
    if value is None or value == '':
        return None
    amount = _as_money(value, field=field)
    if amount < Decimal('0.01'):
        raise WithdrawalSettingsError(
            {field: ['When set, must be at least 0.01.']},
            code='INVALID_MONEY',
        )
    return amount


@transaction.atomic
def ensure_withdrawal_method_defaults() -> list[WithdrawalMethodSettings]:
    """Seed bkash/nagad/bank rows (enabled, zero fees) when missing."""
    created: list[WithdrawalMethodSettings] = []
    for code in WITHDRAWAL_METHOD_CODES:
        obj, was_created = WithdrawalMethodSettings.objects.get_or_create(
            method=code,
            defaults={
                'display_name': DEFAULT_WITHDRAWAL_METHOD_DISPLAY_NAMES[code],
                'is_enabled': True,
                'fixed_fee': Decimal('0.00'),
                'percent_fee': Decimal('0.0000'),
                'percent_base_adjustment': Decimal('0.00'),
                'min_amount': None,
                'max_amount': None,
                'routing_number_required': False,
            },
        )
        if was_created:
            created.append(obj)
    return list(
        WithdrawalMethodSettings.objects.filter(method__in=WITHDRAWAL_METHOD_CODES).order_by(
            'method'
        )
    )


def list_withdrawal_method_settings() -> list[WithdrawalMethodSettings]:
    ensure_withdrawal_method_defaults()
    return list(WithdrawalMethodSettings.objects.order_by('method'))


def get_withdrawal_method_settings(method: str) -> WithdrawalMethodSettings:
    ensure_withdrawal_method_defaults()
    normalized = (method or '').strip().lower()
    try:
        return WithdrawalMethodSettings.objects.get(method=normalized)
    except WithdrawalMethodSettings.DoesNotExist as exc:
        raise WithdrawalSettingsError(
            {'method': [f'Unknown withdrawal method: {normalized}.']},
            code='UNKNOWN_METHOD',
        ) from exc


def snapshot_method_settings(settings_obj: WithdrawalMethodSettings) -> dict[str, Any]:
    """Immutable JSON-safe snapshot stored on withdraw create."""
    return {
        'method': settings_obj.method,
        'display_name': settings_obj.display_name,
        'is_enabled': settings_obj.is_enabled,
        'fixed_fee': f'{settings_obj.fixed_fee.quantize(MONEY_QUANT):.2f}',
        'percent_fee': f'{settings_obj.percent_fee.quantize(PERCENT_QUANT):.4f}',
        'percent_base_adjustment': (
            f'{settings_obj.percent_base_adjustment.quantize(MONEY_QUANT):.2f}'
        ),
        'min_amount': (
            None
            if settings_obj.min_amount is None
            else f'{settings_obj.min_amount.quantize(MONEY_QUANT):.2f}'
        ),
        'max_amount': (
            None
            if settings_obj.max_amount is None
            else f'{settings_obj.max_amount.quantize(MONEY_QUANT):.2f}'
        ),
        'routing_number_required': bool(settings_obj.routing_number_required),
    }


def update_withdrawal_method_settings(
    method: str,
    *,
    display_name: str | None = None,
    is_enabled: bool | None = None,
    fixed_fee=None,
    percent_fee=None,
    percent_base_adjustment=None,
    min_amount=None,
    max_amount=None,
    routing_number_required: bool | None = None,
    clear_min_amount: bool = False,
    clear_max_amount: bool = False,
) -> WithdrawalMethodSettings:
    """
    Patch one method's configuration.

    Rejects unknown keys at the serializer layer; this helper never accepts
    arbitrary formula strings.
    """
    obj = get_withdrawal_method_settings(method)
    updates: list[str] = []

    if display_name is not None:
        name = (display_name or '').strip()
        if not name:
            raise WithdrawalSettingsError(
                {'display_name': ['Display name is required.']},
                code='INVALID_DISPLAY_NAME',
            )
        obj.display_name = name[:64]
        updates.append('display_name')

    if is_enabled is not None:
        obj.is_enabled = bool(is_enabled)
        updates.append('is_enabled')

    if fixed_fee is not None:
        obj.fixed_fee = _as_money(fixed_fee, field='fixed_fee')
        updates.append('fixed_fee')

    if percent_fee is not None:
        obj.percent_fee = _as_percent(percent_fee, field='percent_fee')
        updates.append('percent_fee')

    if percent_base_adjustment is not None:
        obj.percent_base_adjustment = _as_money(
            percent_base_adjustment,
            field='percent_base_adjustment',
        )
        updates.append('percent_base_adjustment')

    if clear_min_amount:
        obj.min_amount = None
        updates.append('min_amount')
    elif min_amount is not None:
        obj.min_amount = _as_optional_money(min_amount, field='min_amount')
        updates.append('min_amount')

    if clear_max_amount:
        obj.max_amount = None
        updates.append('max_amount')
    elif max_amount is not None:
        obj.max_amount = _as_optional_money(max_amount, field='max_amount')
        updates.append('max_amount')

    if routing_number_required is not None:
        obj.routing_number_required = bool(routing_number_required)
        updates.append('routing_number_required')

    if (
        obj.min_amount is not None
        and obj.max_amount is not None
        and obj.max_amount < obj.min_amount
    ):
        raise WithdrawalSettingsError(
            {'max_amount': ['max_amount must be greater than or equal to min_amount.']},
            code='INVALID_AMOUNT_BOUNDS',
        )

    if updates:
        updates.append('updated_at')
        obj.save(update_fields=updates)
    return obj


def update_withdrawal_methods_bulk(
    methods: Iterable[dict[str, Any]],
) -> list[WithdrawalMethodSettings]:
    """Apply a list of method patches; each item must include ``method``."""
    with transaction.atomic():
        for row in methods:
            if not isinstance(row, dict):
                raise WithdrawalSettingsError(
                    {'methods': ['Each method update must be an object.']},
                    code='INVALID_METHODS_PAYLOAD',
                )
            method = (row.get('method') or '').strip().lower()
            if method not in WITHDRAWAL_METHOD_CODES:
                raise WithdrawalSettingsError(
                    {'method': [f'Unknown withdrawal method: {method}.']},
                    code='UNKNOWN_METHOD',
                )
            forbidden = {'formula', 'expression', 'script', 'eval'}
            bad = forbidden.intersection(row.keys())
            if bad:
                raise WithdrawalSettingsError(
                    {name: ['Arbitrary formula fields are not supported.'] for name in bad},
                    code='FORMULA_NOT_ALLOWED',
                )
            clear_min = 'min_amount' in row and row.get('min_amount') is None
            clear_max = 'max_amount' in row and row.get('max_amount') is None
            kwargs: dict[str, Any] = {
                'clear_min_amount': clear_min,
                'clear_max_amount': clear_max,
            }
            for key in (
                'display_name',
                'is_enabled',
                'fixed_fee',
                'percent_fee',
                'percent_base_adjustment',
                'routing_number_required',
            ):
                if key in row:
                    kwargs[key] = row[key]
            if 'min_amount' in row and not clear_min:
                kwargs['min_amount'] = row['min_amount']
            if 'max_amount' in row and not clear_max:
                kwargs['max_amount'] = row['max_amount']
            update_withdrawal_method_settings(method, **kwargs)
    return list_withdrawal_method_settings()
