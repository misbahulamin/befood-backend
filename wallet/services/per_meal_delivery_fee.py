"""Idempotent per-meal delivery fee debit beside meal payment."""

from __future__ import annotations

from decimal import Decimal

from django.db import IntegrityError, transaction

from orders.models import CustomerSubscription, OrderDelivery
from orders.services.wallet_balance_thresholds import evaluate_meal_stop_after_debit
from wallet.models import WalletTransaction
from wallet.services.delivery_fee_settings import get_delivery_fee_settings
from wallet.services.ledger import (
    InsufficientFundsError,
    WalletFrozenError,
    debit_wallet,
    get_or_create_wallet,
)
from wallet.services.subscription_delivery_fee import calculate_subscription_delivery_fee


PER_MEAL_IDEMPOTENCY_PREFIX = 'per-meal-delivery-fee:'


def per_meal_fee_idempotency_key(delivery: OrderDelivery) -> str:
    return f'{PER_MEAL_IDEMPOTENCY_PREFIX}{delivery.public_id}'


@transaction.atomic
def charge_per_meal_delivery_fee_for_delivery(
    delivery: OrderDelivery,
    *,
    evaluate_meal_stop: bool = True,
) -> WalletTransaction | None:
    """
    Debit per-meal delivery fee when the subscription method is per_meal.

    Returns the fee transaction, or None when not applicable.
    Meal debit amount must remain the slot final price (caller responsibility).
    """
    locked = (
        OrderDelivery.objects.select_for_update(of=('self',))
        .select_related('subscription', 'subscription__customer', 'subscription__meal')
        .get(pk=delivery.pk)
    )
    subscription = locked.subscription
    if subscription is None:
        return None
    if (
        subscription.delivery_fee_method
        != CustomerSubscription.DeliveryFeeMethod.PER_MEAL
    ):
        return None

    meal = getattr(subscription, 'meal', None)
    if meal and getattr(meal, 'is_free_delivery', False):
        return None

    settings_obj = get_delivery_fee_settings()
    if not settings_obj.per_meal_enabled:
        # Existing per_meal subscriptions still bill; only new subs are gated.
        pass

    priced = calculate_subscription_delivery_fee(
        subscription.meal_period_snapshot,
        getattr(subscription, 'quantity', 1) or 1,
        delivery_fee_method='per_meal',
        settings_obj=settings_obj,
        is_free_delivery=False,
    )
    amount = Decimal(priced['amount']).quantize(Decimal('0.01'))
    if amount <= Decimal('0.00'):
        return None

    customer = subscription.customer
    wallet = get_or_create_wallet(customer)
    idempotency_key = per_meal_fee_idempotency_key(locked)

    existing = (
        WalletTransaction.objects.filter(
            wallet=wallet,
            idempotency_key=idempotency_key,
        )
        .order_by('created_at')
        .first()
    )
    if existing is not None:
        return existing

    note = (
        f'Per-meal delivery fee: {subscription.meal_name_snapshot} '
        f'{locked.meal_period} on {locked.service_date.isoformat()}'
    )
    metadata = {
        'purpose': 'per_meal_delivery_fee',
        'delivery_fee_purpose': 'per_meal',
        'delivery_public_id': str(locked.public_id),
        'subscription_public_id': str(subscription.public_id),
        'fee_rule_code': priced.get('fee_rule_code'),
        'service_date': locked.service_date.isoformat(),
        'meal_period': locked.meal_period,
    }
    try:
        txn = debit_wallet(
            wallet,
            amount,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            method=WalletTransaction.Method.MANUAL,
            status=WalletTransaction.Status.COMPLETED,
            note=note,
            idempotency_key=idempotency_key,
            metadata=metadata,
        )
    except IntegrityError:
        raced = (
            WalletTransaction.objects.filter(
                wallet=wallet,
                idempotency_key=idempotency_key,
            )
            .order_by('created_at')
            .first()
        )
        return raced
    except (InsufficientFundsError, WalletFrozenError):
        # Meal already charged; leave fee for ops visibility via missing txn.
        # Do not roll back meal charge — raise so caller can decide.
        raise

    if evaluate_meal_stop:
        evaluate_meal_stop_after_debit(customer)
    return txn
