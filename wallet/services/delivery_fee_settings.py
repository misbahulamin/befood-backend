"""Delivery fee settings singleton helpers and validation."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from django.core.exceptions import ValidationError
from django.db import transaction

from wallet.models import (
    DEFAULT_BILLING_END_DAY,
    DEFAULT_BILLING_START_DAY,
    DEFAULT_BILLING_TIMEZONE,
    DEFAULT_MIN_WALLET_BALANCE_FOR_FEE,
    DEFAULT_MONTHLY_DINNER_FEE,
    DEFAULT_MONTHLY_LUNCH_FEE,
    DEFAULT_PER_MEAL_FEE,
    DEFAULT_RETRY_DELAY_MINUTES,
    DeliveryFeePricingTier,
    DeliveryFeeSettings,
)

DEFAULT_BOTH_TIERS = (
    {
        'min_subscribers': 1,
        'max_subscribers': 2,
        'amount': Decimal('400.00'),
        'sort_order': 10,
        'code': 'both_sub_1_2',
    },
    {
        'min_subscribers': 3,
        'max_subscribers': 4,
        'amount': Decimal('350.00'),
        'sort_order': 20,
        'code': 'both_sub_3_4',
    },
    {
        'min_subscribers': 5,
        'max_subscribers': None,
        'amount': Decimal('300.00'),
        'sort_order': 30,
        'code': 'both_sub_5_plus',
    },
)


class DeliveryFeeSettingsError(ValidationError):
    """Invalid delivery-fee configuration."""

    def __init__(self, message, *, code: str = 'INVALID_DELIVERY_FEE_SETTINGS'):
        if isinstance(message, dict):
            super().__init__(message, code=code)
        else:
            super().__init__(message, code=code)
        self.code = code


def get_delivery_fee_settings() -> DeliveryFeeSettings:
    return DeliveryFeeSettings.load()


@transaction.atomic
def ensure_delivery_fee_defaults() -> DeliveryFeeSettings:
    """Ensure singleton settings and seed Both tiers when none exist."""
    settings_obj, _ = DeliveryFeeSettings.objects.get_or_create(
        pk=1,
        defaults={
            'per_meal_enabled': True,
            'monthly_enabled': True,
            'per_meal_amount': DEFAULT_PER_MEAL_FEE,
            'monthly_lunch_amount': DEFAULT_MONTHLY_LUNCH_FEE,
            'monthly_dinner_amount': DEFAULT_MONTHLY_DINNER_FEE,
            'billing_start_day': DEFAULT_BILLING_START_DAY,
            'billing_end_day': DEFAULT_BILLING_END_DAY,
            'min_wallet_balance_for_fee': DEFAULT_MIN_WALLET_BALANCE_FOR_FEE,
            'automation_enabled': False,
            'retry_delay_minutes': DEFAULT_RETRY_DELAY_MINUTES,
            'billing_timezone': DEFAULT_BILLING_TIMEZONE,
        },
    )
    if not DeliveryFeePricingTier.objects.exists():
        DeliveryFeePricingTier.objects.bulk_create(
            [
                DeliveryFeePricingTier(
                    min_subscribers=row['min_subscribers'],
                    max_subscribers=row['max_subscribers'],
                    amount=row['amount'],
                    is_active=True,
                    sort_order=row['sort_order'],
                    code=row['code'],
                )
                for row in DEFAULT_BOTH_TIERS
            ]
        )
    return settings_obj


def validate_billing_window(start_day: int, end_day: int) -> None:
    try:
        start = int(start_day)
        end = int(end_day)
    except (TypeError, ValueError) as exc:
        raise DeliveryFeeSettingsError(
            {'billing_window': ['Billing start and end days must be integers.']},
            code='INVALID_BILLING_WINDOW',
        ) from exc
    if start < 1 or start > 28 or end < 1 or end > 28:
        raise DeliveryFeeSettingsError(
            {
                'billing_window': [
                    'Billing start and end days must be between 1 and 28.'
                ]
            },
            code='INVALID_BILLING_WINDOW',
        )
    if end < start:
        raise DeliveryFeeSettingsError(
            {
                'billing_window': [
                    'Billing end day must be greater than or equal to start day.'
                ]
            },
            code='INVALID_BILLING_WINDOW',
        )


def _tier_range(tier) -> tuple[int, int | None]:
    return int(tier.min_subscribers), (
        None if tier.max_subscribers is None else int(tier.max_subscribers)
    )


def ranges_overlap(
    a_min: int,
    a_max: int | None,
    b_min: int,
    b_max: int | None,
) -> bool:
    a_hi = a_max if a_max is not None else 10**9
    b_hi = b_max if b_max is not None else 10**9
    return a_min <= b_hi and b_min <= a_hi


def validate_active_tier_ranges(tiers: Iterable) -> None:
    active = [t for t in tiers if getattr(t, 'is_active', True)]
    for tier in active:
        lo, hi = _tier_range(tier)
        if lo < 1:
            raise DeliveryFeeSettingsError(
                {'tiers': ['min_subscribers must be at least 1.']},
                code='INVALID_TIER_RANGE',
            )
        if hi is not None and hi < lo:
            raise DeliveryFeeSettingsError(
                {'tiers': ['max_subscribers must be >= min_subscribers.']},
                code='INVALID_TIER_RANGE',
            )
        amount = getattr(tier, 'amount', None)
        if amount is None or Decimal(str(amount)) <= Decimal('0.00'):
            raise DeliveryFeeSettingsError(
                {'tiers': ['Tier amount must be positive.']},
                code='INVALID_TIER_AMOUNT',
            )

    for i, left in enumerate(active):
        l_min, l_max = _tier_range(left)
        for right in active[i + 1 :]:
            r_min, r_max = _tier_range(right)
            if ranges_overlap(l_min, l_max, r_min, r_max):
                raise DeliveryFeeSettingsError(
                    {
                        'tiers': [
                            'Active Both pricing tiers must not have overlapping '
                            'subscriber-count ranges.'
                        ]
                    },
                    code='OVERLAPPING_TIERS',
                )


def validate_delivery_fee_settings(
    *,
    billing_start_day: int,
    billing_end_day: int,
    per_meal_amount=None,
    monthly_lunch_amount=None,
    monthly_dinner_amount=None,
    min_wallet_balance_for_fee=None,
    retry_delay_minutes=None,
) -> None:
    validate_billing_window(billing_start_day, billing_end_day)
    for field, value in (
        ('per_meal_amount', per_meal_amount),
        ('monthly_lunch_amount', monthly_lunch_amount),
        ('monthly_dinner_amount', monthly_dinner_amount),
    ):
        if value is None:
            continue
        if Decimal(str(value)) <= Decimal('0.00'):
            raise DeliveryFeeSettingsError(
                {field: ['Amount must be greater than zero.']},
                code='INVALID_AMOUNT',
            )
    if min_wallet_balance_for_fee is not None and Decimal(
        str(min_wallet_balance_for_fee)
    ) < Decimal('0.00'):
        raise DeliveryFeeSettingsError(
            {
                'min_wallet_balance_for_fee': [
                    'Minimum wallet balance cannot be negative.'
                ]
            },
            code='INVALID_MIN_BALANCE',
        )
    if retry_delay_minutes is not None:
        delay = int(retry_delay_minutes)
        if delay < 1:
            raise DeliveryFeeSettingsError(
                {'retry_delay_minutes': ['Retry delay must be at least 1 minute.']},
                code='INVALID_RETRY_DELAY',
            )


def update_delivery_fee_settings(**kwargs) -> DeliveryFeeSettings:
    """Validate and persist settings fields on the singleton."""
    settings_obj = get_delivery_fee_settings()
    data = {
        'billing_start_day': kwargs.get(
            'billing_start_day', settings_obj.billing_start_day
        ),
        'billing_end_day': kwargs.get('billing_end_day', settings_obj.billing_end_day),
        'per_meal_amount': kwargs.get('per_meal_amount', settings_obj.per_meal_amount),
        'monthly_lunch_amount': kwargs.get(
            'monthly_lunch_amount', settings_obj.monthly_lunch_amount
        ),
        'monthly_dinner_amount': kwargs.get(
            'monthly_dinner_amount', settings_obj.monthly_dinner_amount
        ),
        'min_wallet_balance_for_fee': kwargs.get(
            'min_wallet_balance_for_fee', settings_obj.min_wallet_balance_for_fee
        ),
        'retry_delay_minutes': kwargs.get(
            'retry_delay_minutes', settings_obj.retry_delay_minutes
        ),
    }
    validate_delivery_fee_settings(**data)

    updatable = (
        'per_meal_enabled',
        'monthly_enabled',
        'per_meal_amount',
        'monthly_lunch_amount',
        'monthly_dinner_amount',
        'billing_start_day',
        'billing_end_day',
        'min_wallet_balance_for_fee',
        'automation_enabled',
        'retry_delay_minutes',
        'billing_timezone',
    )
    changed = []
    for field in updatable:
        if field not in kwargs:
            continue
        setattr(settings_obj, field, kwargs[field])
        changed.append(field)
    if changed:
        settings_obj.save(update_fields=[*changed, 'updated_at'])
    return settings_obj


@transaction.atomic
def save_pricing_tier(
    *,
    tier: DeliveryFeePricingTier | None = None,
    min_subscribers: int,
    max_subscribers: int | None,
    amount,
    is_active: bool = True,
    sort_order: int = 0,
    code: str = '',
) -> DeliveryFeePricingTier:
    """Create or update a Both tier after overlap validation against other active tiers."""
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= Decimal('0.00'):
        raise DeliveryFeeSettingsError(
            {'amount': ['Tier amount must be positive.']},
            code='INVALID_TIER_AMOUNT',
        )
    if int(min_subscribers) < 1:
        raise DeliveryFeeSettingsError(
            {'min_subscribers': ['Must be at least 1.']},
            code='INVALID_TIER_RANGE',
        )
    if max_subscribers is not None and int(max_subscribers) < int(min_subscribers):
        raise DeliveryFeeSettingsError(
            {'max_subscribers': ['Must be greater than or equal to min_subscribers.']},
            code='INVALID_TIER_RANGE',
        )

    if tier is None:
        tier = DeliveryFeePricingTier()

    tier.min_subscribers = int(min_subscribers)
    tier.max_subscribers = (
        None if max_subscribers is None else int(max_subscribers)
    )
    tier.amount = amount
    tier.is_active = bool(is_active)
    tier.sort_order = int(sort_order)
    if code:
        tier.code = code.strip()
    elif not tier.code:
        upper = (
            str(tier.max_subscribers)
            if tier.max_subscribers is not None
            else 'plus'
        )
        tier.code = f'both_sub_{tier.min_subscribers}_{upper}'

    others = list(
        DeliveryFeePricingTier.objects.exclude(pk=tier.pk or 0).filter(is_active=True)
    )
    if tier.is_active:
        validate_active_tier_ranges([*others, tier])
    tier.save()
    return tier
