"""Subscription delivery-fee pricing (settings-driven; Both by subscriber count)."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from orders.models import CustomerSubscription
from wallet.models import DeliveryFeePricingTier, DeliveryFeeSettings
from wallet.services.delivery_fee_settings import get_delivery_fee_settings


class SubscriptionDeliveryFeeError(Exception):
    """Invalid inputs for subscription delivery-fee calculation."""

    def __init__(self, message: str, *, code: str = 'INVALID_QUANTITY'):
        super().__init__(message)
        self.code = code


FEE_RULE_SINGLE_LUNCH = 'monthly_lunch'
FEE_RULE_SINGLE_DINNER = 'monthly_dinner'
FEE_RULE_FREE_DELIVERY = 'free_delivery'
FEE_RULE_PER_MEAL = 'per_meal'

# Legacy aliases kept for older snapshots / tests that still reference quantity codes.
FEE_RULE_SINGLE = 'single_period'
FEE_RULE_BOTH_1_3 = 'both_q_1_3'
FEE_RULE_BOTH_4_5 = 'both_q_4_5'
FEE_RULE_BOTH_6_PLUS = 'both_q_6_plus'

SUPPORTED_PREFERENCES = frozenset({'lunch', 'dinner', 'both'})
SUPPORTED_FEE_METHODS = frozenset({'per_meal', 'monthly'})


def normalize_quantity(value) -> int:
    """Return a positive integer quantity (min 1). Quantity is meal serving count only."""
    try:
        qty = int(value)
    except (TypeError, ValueError) as exc:
        raise SubscriptionDeliveryFeeError(
            'quantity must be a positive integer.',
            code='INVALID_QUANTITY',
        ) from exc
    if qty < 1:
        raise SubscriptionDeliveryFeeError(
            'quantity must be at least 1.',
            code='INVALID_QUANTITY',
        )
    return qty


def count_active_subscribers_for_sub_location(sub_location_id) -> int:
    """Distinct customers with an active subscription assigned to the sub-location."""
    if sub_location_id is None:
        return 0
    return (
        CustomerSubscription.objects.filter(
            status=CustomerSubscription.Status.ACTIVE,
            customer__delivery_sub_location_id=sub_location_id,
        )
        .values('customer_id')
        .distinct()
        .count()
    )


def find_active_both_tier(
    subscriber_count: int,
    *,
    tiers=None,
) -> Optional[DeliveryFeePricingTier]:
    """Return the active tier covering ``subscriber_count``, or None."""
    count = int(subscriber_count)
    if count < 1:
        return None
    qs = tiers
    if qs is None:
        qs = DeliveryFeePricingTier.objects.filter(is_active=True).order_by(
            'sort_order', 'min_subscribers', 'id'
        )
    for tier in qs:
        lo = tier.min_subscribers
        hi = tier.max_subscribers
        if count < lo:
            continue
        if hi is None or count <= hi:
            return tier
    return None


def calculate_subscription_delivery_fee(
    meal_preference: str,
    quantity,
    *,
    is_free_delivery: bool = False,
    subscriber_count: int | None = None,
    settings_obj: DeliveryFeeSettings | None = None,
    delivery_fee_method: str | None = None,
) -> dict:
    """
    Canonical delivery fee from preference + settings.

    Monthly Both pricing uses **sub-location active subscriber count**, not quantity.
    ``quantity`` remains meal serving count and is returned for display only.
    """
    preference = (meal_preference or '').strip().lower()
    if preference not in SUPPORTED_PREFERENCES:
        raise SubscriptionDeliveryFeeError(
            'meal_preference must be lunch, dinner, or both.',
            code='INVALID_MEAL_PREFERENCE',
        )
    qty = normalize_quantity(quantity)
    settings_obj = settings_obj or get_delivery_fee_settings()
    method = (delivery_fee_method or 'monthly').strip().lower()
    if method not in SUPPORTED_FEE_METHODS:
        raise SubscriptionDeliveryFeeError(
            'delivery_fee_method must be per_meal or monthly.',
            code='INVALID_FEE_METHOD',
        )

    if is_free_delivery:
        return {
            'meal_period': preference,
            'quantity': qty,
            'amount': Decimal('0.00'),
            'fee_rule_code': FEE_RULE_FREE_DELIVERY,
            'subscriber_count': subscriber_count,
            'delivery_fee_method': method,
            'pricing_basis': 'free_delivery',
        }

    if method == 'per_meal':
        amount = Decimal(settings_obj.per_meal_amount).quantize(Decimal('0.01'))
        return {
            'meal_period': preference,
            'quantity': qty,
            'amount': amount,
            'fee_rule_code': FEE_RULE_PER_MEAL,
            'subscriber_count': subscriber_count,
            'delivery_fee_method': method,
            'pricing_basis': 'per_meal',
        }

    if preference == 'lunch':
        amount = Decimal(settings_obj.monthly_lunch_amount).quantize(Decimal('0.01'))
        return {
            'meal_period': preference,
            'quantity': qty,
            'amount': amount,
            'fee_rule_code': FEE_RULE_SINGLE_LUNCH,
            'subscriber_count': subscriber_count,
            'delivery_fee_method': method,
            'pricing_basis': 'monthly_single',
        }

    if preference == 'dinner':
        amount = Decimal(settings_obj.monthly_dinner_amount).quantize(Decimal('0.01'))
        return {
            'meal_period': preference,
            'quantity': qty,
            'amount': amount,
            'fee_rule_code': FEE_RULE_SINGLE_DINNER,
            'subscriber_count': subscriber_count,
            'delivery_fee_method': method,
            'pricing_basis': 'monthly_single',
        }

    if subscriber_count is None:
        raise SubscriptionDeliveryFeeError(
            'subscriber_count is required for Both monthly pricing.',
            code='MISSING_SUBSCRIBER_COUNT',
        )
    count = int(subscriber_count)
    if count < 1:
        raise SubscriptionDeliveryFeeError(
            'subscriber_count must be at least 1 for Both monthly pricing.',
            code='INVALID_SUBSCRIBER_COUNT',
        )
    tier = find_active_both_tier(count)
    if tier is None:
        raise SubscriptionDeliveryFeeError(
            'No active Both pricing tier covers this subscriber count.',
            code='NO_MATCHING_TIER',
        )
    amount = Decimal(tier.amount).quantize(Decimal('0.01'))
    rule = (tier.code or '').strip() or f'both_sub_{tier.min_subscribers}'
    return {
        'meal_period': preference,
        'quantity': qty,
        'amount': amount,
        'fee_rule_code': rule,
        'subscriber_count': count,
        'delivery_fee_method': method,
        'pricing_basis': 'monthly_both_subscriber_count',
        'tier': {
            'id': tier.pk,
            'min_subscribers': tier.min_subscribers,
            'max_subscribers': tier.max_subscribers,
            'amount': f'{amount:.2f}',
            'code': rule,
        },
    }


def format_fee_summary(result: dict) -> dict:
    """API-facing fee summary (decimal string amount)."""
    amount = result['amount']
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))
    payload = {
        'meal_period': result['meal_period'],
        'quantity': result['quantity'],
        'monthly_delivery_fee': f'{amount.quantize(Decimal("0.01")):.2f}',
        'fee_rule_code': result['fee_rule_code'],
    }
    if result.get('subscriber_count') is not None:
        payload['subscriber_count'] = result['subscriber_count']
    if result.get('delivery_fee_method'):
        payload['delivery_fee_method'] = result['delivery_fee_method']
    if result.get('pricing_basis'):
        payload['pricing_basis'] = result['pricing_basis']
    if result.get('tier'):
        payload['tier'] = result['tier']
    return payload


def estimate_fee_for_customer(
    *,
    meal_preference: str,
    quantity,
    customer=None,
    sub_location_id=None,
    is_free_delivery: bool = False,
    delivery_fee_method: str = 'monthly',
    settings_obj: DeliveryFeeSettings | None = None,
) -> dict:
    """Price a fee using the customer's (or explicit) sub-location subscriber count."""
    settings_obj = settings_obj or get_delivery_fee_settings()
    preference = (meal_preference or '').strip().lower()
    # Free delivery never needs sub-location / subscriber-count resolution.
    if is_free_delivery:
        return calculate_subscription_delivery_fee(
            preference,
            quantity,
            is_free_delivery=True,
            settings_obj=settings_obj,
            delivery_fee_method=delivery_fee_method,
        )
    count = None
    resolved_sub_location_id = sub_location_id
    if resolved_sub_location_id is None and customer is not None:
        resolved_sub_location_id = getattr(customer, 'delivery_sub_location_id', None)
    if preference == 'both' and (delivery_fee_method or 'monthly') == 'monthly':
        if resolved_sub_location_id is None:
            raise SubscriptionDeliveryFeeError(
                'A delivery sub-location is required to estimate Both monthly fees.',
                code='MISSING_SUB_LOCATION',
            )
        count = count_active_subscribers_for_sub_location(resolved_sub_location_id)
        if customer is not None:
            already = CustomerSubscription.objects.filter(
                status=CustomerSubscription.Status.ACTIVE,
                customer_id=customer.pk,
                customer__delivery_sub_location_id=resolved_sub_location_id,
            ).exists()
            if not already:
                count = max(count, 0) + 1
        count = max(count, 1)
    return calculate_subscription_delivery_fee(
        preference,
        quantity,
        is_free_delivery=is_free_delivery,
        subscriber_count=count,
        settings_obj=settings_obj,
        delivery_fee_method=delivery_fee_method,
    )
