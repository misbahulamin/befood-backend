from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError

from orders.models import OrderWalletSettings


def get_order_wallet_settings() -> OrderWalletSettings:
    return OrderWalletSettings.load()


def _quantize_non_negative(amount: Decimal, *, field: str) -> Decimal:
    if amount < 0:
        raise ValidationError({field: 'Amount must be greater than or equal to zero.'})
    if amount.as_tuple().exponent < -2:
        raise ValidationError({field: 'Amount must have at most 2 decimal places.'})
    return amount.quantize(Decimal('0.01'))


def validate_threshold_ordering(
    *,
    min_wallet_balance_to_order: Decimal,
    low_balance_reminder_threshold: Decimal,
    meal_stop_threshold: Decimal,
) -> None:
    if not (
        min_wallet_balance_to_order
        > low_balance_reminder_threshold
        > meal_stop_threshold
        >= 0
    ):
        raise ValidationError(
            {
                'non_field_errors': [
                    'Thresholds must satisfy: subscription minimum > '
                    'low balance reminder > meal stop ≥ 0.'
                ]
            }
        )


def update_order_wallet_settings(
    *,
    min_wallet_balance_to_order: Decimal | None = None,
    low_balance_reminder_threshold: Decimal | None = None,
    meal_stop_threshold: Decimal | None = None,
    minimum_recharge_amount: Decimal | None = None,
    guest_meal_box_price: Decimal | None = None,
    guest_meal_monthly_limit: int | None = None,
    test_meal_box_price: Decimal | None = None,
    test_meal_lifetime_quota: int | None = None,
    max_meal_block_days: int | None = None,
) -> OrderWalletSettings:
    settings_obj = OrderWalletSettings.load()
    next_min = (
        min_wallet_balance_to_order
        if min_wallet_balance_to_order is not None
        else settings_obj.min_wallet_balance_to_order
    )
    next_reminder = (
        low_balance_reminder_threshold
        if low_balance_reminder_threshold is not None
        else settings_obj.low_balance_reminder_threshold
    )
    next_stop = (
        meal_stop_threshold
        if meal_stop_threshold is not None
        else settings_obj.meal_stop_threshold
    )

    next_min = _quantize_non_negative(next_min, field='min_wallet_balance_to_order')
    next_reminder = _quantize_non_negative(
        next_reminder, field='low_balance_reminder_threshold'
    )
    next_stop = _quantize_non_negative(next_stop, field='meal_stop_threshold')
    next_minimum_recharge = (
        minimum_recharge_amount
        if minimum_recharge_amount is not None
        else settings_obj.minimum_recharge_amount
    )
    next_minimum_recharge = _quantize_non_negative(
        next_minimum_recharge, field='minimum_recharge_amount'
    )
    next_box = (
        guest_meal_box_price
        if guest_meal_box_price is not None
        else settings_obj.guest_meal_box_price
    )
    next_box = _quantize_non_negative(next_box, field='guest_meal_box_price')
    next_guest_limit = (
        guest_meal_monthly_limit
        if guest_meal_monthly_limit is not None
        else settings_obj.guest_meal_monthly_limit
    )
    try:
        next_guest_limit = int(next_guest_limit)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            {'guest_meal_monthly_limit': 'Must be a positive integer.'}
        ) from exc
    if next_guest_limit < 1:
        raise ValidationError(
            {'guest_meal_monthly_limit': 'Must be a positive integer.'}
        )
    next_test_box = (
        test_meal_box_price
        if test_meal_box_price is not None
        else settings_obj.test_meal_box_price
    )
    next_test_box = _quantize_non_negative(next_test_box, field='test_meal_box_price')
    next_test_quota = (
        test_meal_lifetime_quota
        if test_meal_lifetime_quota is not None
        else settings_obj.test_meal_lifetime_quota
    )
    try:
        next_test_quota = int(next_test_quota)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            {'test_meal_lifetime_quota': 'Must be a positive integer.'}
        ) from exc
    if next_test_quota < 1:
        raise ValidationError(
            {'test_meal_lifetime_quota': 'Must be a positive integer.'}
        )
    next_max_block_days = (
        max_meal_block_days
        if max_meal_block_days is not None
        else settings_obj.max_meal_block_days
    )
    try:
        next_max_block_days = int(next_max_block_days)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            {'max_meal_block_days': 'Must be a positive integer.'}
        ) from exc
    if next_max_block_days < 1:
        raise ValidationError(
            {'max_meal_block_days': 'Must be a positive integer.'}
        )
    from wallet.services.ledger import MAX_FUNDING_AMOUNT

    if next_minimum_recharge > MAX_FUNDING_AMOUNT:
        raise ValidationError(
            {'minimum_recharge_amount': f'Amount must not exceed {MAX_FUNDING_AMOUNT}.'}
        )
    validate_threshold_ordering(
        min_wallet_balance_to_order=next_min,
        low_balance_reminder_threshold=next_reminder,
        meal_stop_threshold=next_stop,
    )

    settings_obj.min_wallet_balance_to_order = next_min
    settings_obj.low_balance_reminder_threshold = next_reminder
    settings_obj.meal_stop_threshold = next_stop
    settings_obj.minimum_recharge_amount = next_minimum_recharge
    settings_obj.guest_meal_box_price = next_box
    settings_obj.guest_meal_monthly_limit = next_guest_limit
    settings_obj.test_meal_box_price = next_test_box
    settings_obj.test_meal_lifetime_quota = next_test_quota
    settings_obj.max_meal_block_days = next_max_block_days
    settings_obj.save()
    return settings_obj


def parse_decimal_amount(value) -> Decimal:
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError('Amount must be a valid decimal number.') from exc
    return amount
