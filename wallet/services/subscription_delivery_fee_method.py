"""Resolve and snapshot subscription delivery fee methods."""

from __future__ import annotations

from decimal import Decimal

from orders.models import CustomerSubscription
from wallet.services.delivery_fee_settings import get_delivery_fee_settings
from wallet.services.subscription_delivery_fee import (
    SubscriptionDeliveryFeeError,
    estimate_fee_for_customer,
    format_fee_summary,
)


class DeliveryFeeMethodError(SubscriptionDeliveryFeeError):
    """Invalid or unavailable delivery fee method selection."""


BOTH_BILLING_NOTICE = (
    'Final monthly Both fee uses the active subscriber count in your '
    'sub-location at billing time and may differ from this estimate.'
)


def resolve_enabled_methods(settings_obj=None) -> list[str]:
    settings_obj = settings_obj or get_delivery_fee_settings()
    methods = []
    if settings_obj.per_meal_enabled:
        methods.append(CustomerSubscription.DeliveryFeeMethod.PER_MEAL)
    if settings_obj.monthly_enabled:
        methods.append(CustomerSubscription.DeliveryFeeMethod.MONTHLY)
    return methods


def require_enabled_method(method: str | None, *, settings_obj=None) -> str:
    settings_obj = settings_obj or get_delivery_fee_settings()
    cleaned = (method or '').strip().lower()
    if not cleaned:
        raise DeliveryFeeMethodError(
            'delivery_fee_method is required.',
            code='DELIVERY_FEE_METHOD_REQUIRED',
        )
    if cleaned not in {
        CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
        CustomerSubscription.DeliveryFeeMethod.MONTHLY,
    }:
        raise DeliveryFeeMethodError(
            'delivery_fee_method must be per_meal or monthly.',
            code='INVALID_DELIVERY_FEE_METHOD',
        )
    enabled = set(resolve_enabled_methods(settings_obj))
    if cleaned not in enabled:
        raise DeliveryFeeMethodError(
            f'Delivery fee method "{cleaned}" is not currently available.',
            code='DELIVERY_FEE_METHOD_DISABLED',
        )
    return cleaned


def build_fee_method_snapshot(
    *,
    customer,
    meal_preference: str,
    quantity,
    delivery_fee_method: str,
    is_free_delivery: bool = False,
    settings_obj=None,
) -> dict:
    settings_obj = settings_obj or get_delivery_fee_settings()
    method = require_enabled_method(delivery_fee_method, settings_obj=settings_obj)
    priced = estimate_fee_for_customer(
        meal_preference=meal_preference,
        quantity=quantity,
        customer=customer,
        is_free_delivery=is_free_delivery,
        delivery_fee_method=method,
        settings_obj=settings_obj,
    )
    amount = priced['amount']
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))
    return {
        'delivery_fee_method': method,
        'delivery_fee_amount_snapshot': amount.quantize(Decimal('0.01')),
        'delivery_fee_rule_code_snapshot': priced.get('fee_rule_code') or '',
        'delivery_fee_pricing_snapshot': {
            **format_fee_summary(priced),
            'amount': f'{amount.quantize(Decimal("0.01")):.2f}',
            'is_free_delivery': bool(is_free_delivery),
        },
    }


def build_available_methods_estimate(
    *,
    customer,
    meal_preference: str,
    quantity,
    is_free_delivery: bool = False,
    settings_obj=None,
) -> dict:
    """Return enabled methods with priced options for estimate APIs."""
    settings_obj = settings_obj or get_delivery_fee_settings()
    methods = []
    notice = None
    preference = (meal_preference or '').strip().lower()

    for method in resolve_enabled_methods(settings_obj):
        entry = {
            'delivery_fee_method': method,
            'is_enabled': True,
            'amount': None,
            'fee_rule_code': None,
            'subscriber_count': None,
            'pricing_basis': None,
            'error_code': None,
            'detail': None,
        }
        try:
            priced = estimate_fee_for_customer(
                meal_preference=preference,
                quantity=quantity,
                customer=customer,
                is_free_delivery=is_free_delivery,
                delivery_fee_method=method,
                settings_obj=settings_obj,
            )
            amount = priced['amount']
            if not isinstance(amount, Decimal):
                amount = Decimal(str(amount))
            entry['amount'] = f'{amount.quantize(Decimal("0.01")):.2f}'
            entry['fee_rule_code'] = priced.get('fee_rule_code')
            entry['subscriber_count'] = priced.get('subscriber_count')
            entry['pricing_basis'] = priced.get('pricing_basis')
            if method == 'monthly' and preference == 'both' and not is_free_delivery:
                notice = BOTH_BILLING_NOTICE
                entry['billing_time_notice'] = BOTH_BILLING_NOTICE
        except SubscriptionDeliveryFeeError as exc:
            entry['error_code'] = exc.code
            entry['detail'] = str(exc)
        methods.append(entry)

    return {
        'meal_preference': preference,
        'quantity': int(quantity),
        'available_methods': methods,
        'billing_time_notice': notice,
        'settings': {
            'per_meal_enabled': settings_obj.per_meal_enabled,
            'monthly_enabled': settings_obj.monthly_enabled,
            'per_meal_amount': f'{Decimal(settings_obj.per_meal_amount):.2f}',
            'monthly_lunch_amount': f'{Decimal(settings_obj.monthly_lunch_amount):.2f}',
            'monthly_dinner_amount': f'{Decimal(settings_obj.monthly_dinner_amount):.2f}',
        },
    }
