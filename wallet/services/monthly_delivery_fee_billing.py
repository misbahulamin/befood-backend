"""Shared monthly delivery-fee billing pipeline (auto + manual override)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from orders.models import CustomerSubscription, OrderDelivery
from orders.services.wallet_balance_thresholds import evaluate_meal_stop_after_debit
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import DeliveryFeePayment, Wallet, WalletTransaction
from wallet.services.delivery_fee_settings import get_delivery_fee_settings
from wallet.services.ledger import (
    IdempotencyConflictError,
    InsufficientFundsError,
    WalletError,
    WalletFrozenError,
    debit_wallet,
    get_or_create_wallet,
    validate_amount,
)
from wallet.services.subscription_delivery_fee import (
    SubscriptionDeliveryFeeError,
    count_active_subscribers_for_sub_location,
    estimate_fee_for_customer,
)


class MonthlyBillingError(WalletError):
    def __init__(self, message: str, *, code: str = 'MONTHLY_BILLING_ERROR'):
        super().__init__(message)
        self.code = code


class MonthlyBillingAlreadyPaidError(MonthlyBillingError):
    def __init__(self, message: str = 'Delivery fee already paid for this month.'):
        super().__init__(message, code='DELIVERY_FEE_ALREADY_PAID')


REASON_INSUFFICIENT_BALANCE = 'INSUFFICIENT_BALANCE'
REASON_INSUFFICIENT_RESIDUAL = 'INSUFFICIENT_NEXT_MEAL_RESIDUAL'
REASON_MISSING_METHOD = 'MISSING_FEE_METHOD'
REASON_MISSING_SUB_LOCATION = 'MISSING_SUB_LOCATION'
REASON_NO_MATCHING_TIER = 'NO_MATCHING_TIER'
REASON_WALLET_FROZEN = 'WALLET_FROZEN'
REASON_OUTSIDE_WINDOW = 'OUTSIDE_BILLING_WINDOW'
REASON_AUTOMATION_DISABLED = 'AUTOMATION_DISABLED'
REASON_NOT_MONTHLY = 'NOT_MONTHLY_METHOD'
REASON_FREE_DELIVERY = 'FREE_DELIVERY'
REASON_NO_CURRENT_MONTH_MEAL = 'NO_CURRENT_MONTH_MEAL'

_MONEY_QUANT = Decimal('0.01')


def billing_period_label(year: int, month: int) -> str:
    return f'{calendar.month_name[month]} {year}'


def billing_now(settings_obj=None) -> datetime:
    settings_obj = settings_obj or get_delivery_fee_settings()
    tz = ZoneInfo(settings_obj.billing_timezone or 'Asia/Dhaka')
    return timezone.now().astimezone(tz)


def is_inside_billing_window(when: datetime | None = None, settings_obj=None) -> bool:
    settings_obj = settings_obj or get_delivery_fee_settings()
    local = when or billing_now(settings_obj)
    day = local.day
    return settings_obj.billing_start_day <= day <= settings_obj.billing_end_day


def next_eligible_meal_price(customer: CustomerProfile) -> Decimal:
    """Final price of the next non-skipped scheduled delivery, or 0 if none."""
    from meals.services.slot_pricing import resolve_published_slot_for_delivery

    today = timezone.localdate()
    delivery = (
        OrderDelivery.objects.select_related('subscription', 'subscription__meal', 'order')
        .filter(
            subscription__customer=customer,
            subscription__status=CustomerSubscription.Status.ACTIVE,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
            service_date__gte=today,
        )
        .exclude(payment_status=OrderDelivery.PaymentStatus.CHARGED)
        .order_by('service_date', 'meal_period', 'id')
        .first()
    )
    if delivery is None:
        return Decimal('0.00')

    meal_id = None
    if delivery.subscription_id and delivery.subscription.meal_id:
        meal_id = delivery.subscription.meal_id
    elif delivery.order_id and delivery.order.meal_id:
        meal_id = delivery.order.meal_id

    if meal_id is not None:
        slot = resolve_published_slot_for_delivery(
            meal_id=meal_id,
            service_date=delivery.service_date,
            meal_period=delivery.meal_period,
        )
        if slot is not None and slot.final_meal_price_snapshot is not None:
            return Decimal(slot.final_meal_price_snapshot).quantize(Decimal('0.01'))

    if delivery.order_id and delivery.order.per_meal_price_snapshot is not None:
        return Decimal(delivery.order.per_meal_price_snapshot).quantize(Decimal('0.01'))
    return Decimal('0.00')


def month_date_bounds(year: int, month: int) -> tuple[date, date]:
    """Inclusive Asia/Dhaka calendar-month bounds for ``service_date`` filters."""
    days_in_month = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, days_in_month)


def customer_has_successful_meal_in_month(
    customer: CustomerProfile,
    year: int,
    month: int,
) -> bool:
    """
    True when the customer has at least one charged subscription meal delivery
    with a linked wallet debit whose ``service_date`` falls in ``(year, month)``.

    Recharges, delivery-fee transactions, and failed/unlinked meal rows do not qualify.
    """
    start, end = month_date_bounds(year, month)
    return OrderDelivery.objects.filter(
        subscription__customer_id=customer.pk,
        payment_status=OrderDelivery.PaymentStatus.CHARGED,
        wallet_transaction_id__isnull=False,
        service_date__gte=start,
        service_date__lte=end,
    ).exists()


def get_earliest_customer_subscription(
    customer: CustomerProfile,
) -> CustomerSubscription | None:
    """Earliest subscription activation for the customer (``started_on``, then ``id``)."""
    return (
        CustomerSubscription.objects.filter(customer_id=customer.pk)
        .order_by('started_on', 'id')
        .first()
    )


def is_first_ever_subscription(subscription: CustomerSubscription) -> bool:
    """True when ``subscription`` is the customer's first-ever activation row."""
    earliest = get_earliest_customer_subscription(subscription.customer)
    return earliest is not None and earliest.pk == subscription.pk


def compute_first_month_prorated_amount(
    full_amount: Decimal,
    *,
    year: int,
    month: int,
    started_on: date,
) -> dict:
    """
    Calendar pro-rata for the first billing month of a first-time subscriber.

    Formula: ``(full_amount * billable_days) / days_in_month`` quantized to 0.01.
    Billable days are inclusive from ``started_on.day`` through month end when
    ``started_on`` falls in ``(year, month)``; otherwise returns the full amount
    with ``proration_applied=False``.
    """
    days_in_month = calendar.monthrange(year, month)[1]
    full = Decimal(full_amount).quantize(_MONEY_QUANT)
    daily = (full / Decimal(days_in_month)).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)

    if started_on.year != year or started_on.month != month:
        return {
            'amount': full,
            'full_monthly_amount': full,
            'days_in_month': days_in_month,
            'remaining_billable_days': days_in_month,
            'daily_delivery_fee': daily,
            'proration_applied': False,
            'subscription_started_on': started_on.isoformat(),
        }

    billable_days = days_in_month - int(started_on.day) + 1
    billable_days = max(1, min(days_in_month, billable_days))
    amount = (
        (full * Decimal(billable_days)) / Decimal(days_in_month)
    ).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    return {
        'amount': amount,
        'full_monthly_amount': full,
        'days_in_month': days_in_month,
        'remaining_billable_days': billable_days,
        'daily_delivery_fee': daily,
        'proration_applied': True,
        'subscription_started_on': started_on.isoformat(),
    }


def _admin_display(admin: AdminProfile | None) -> str:
    if admin is None:
        return ''
    user = admin.user
    full = f'{user.first_name} {user.last_name}'.strip()
    return full or user.email or user.username


def get_or_create_billing_row(
    customer: CustomerProfile,
    *,
    year: int,
    month: int,
    subscription: CustomerSubscription | None = None,
    source: str = DeliveryFeePayment.Source.AUTOMATIC,
) -> DeliveryFeePayment:
    existing = (
        DeliveryFeePayment.objects.filter(
            customer=customer,
            payment_year=year,
            payment_month=month,
        )
        .exclude(status=DeliveryFeePayment.Status.REVERSED)
        .order_by('-id')
        .first()
    )
    if existing is not None:
        return existing
    return DeliveryFeePayment.objects.create(
        customer=customer,
        subscription=subscription,
        payment_year=year,
        payment_month=month,
        status=DeliveryFeePayment.Status.PENDING,
        source=source,
        reason=f'{billing_period_label(year, month)} Delivery Fee',
    )


def _mark_billing(
    payment: DeliveryFeePayment,
    *,
    status: str,
    failure_reason: str = '',
    amount=None,
    fee_rule_code: str = '',
    pricing_snapshot: dict | None = None,
    next_retry_at=None,
    clear_retry: bool = False,
) -> DeliveryFeePayment:
    payment.status = status
    payment.failure_reason = failure_reason or ''
    if amount is not None:
        payment.amount = amount
    if fee_rule_code:
        payment.fee_rule_code = fee_rule_code
    if pricing_snapshot is not None:
        payment.pricing_snapshot = pricing_snapshot
    if clear_retry:
        payment.next_retry_at = None
    elif next_retry_at is not None:
        payment.next_retry_at = next_retry_at
    payment.save()
    return payment


def price_monthly_fee(
    subscription: CustomerSubscription,
    *,
    settings_obj=None,
) -> dict:
    settings_obj = settings_obj or get_delivery_fee_settings()
    meal = getattr(subscription, 'meal', None)
    return estimate_fee_for_customer(
        meal_preference=subscription.meal_period_snapshot,
        quantity=getattr(subscription, 'quantity', 1) or 1,
        customer=subscription.customer,
        is_free_delivery=bool(meal and getattr(meal, 'is_free_delivery', False)),
        delivery_fee_method='monthly',
        settings_obj=settings_obj,
    )


@transaction.atomic
def attempt_monthly_delivery_fee_billing(
    customer: CustomerProfile,
    *,
    payment_month: int | None = None,
    payment_year: int | None = None,
    actor_admin: AdminProfile | None = None,
    amount_override=None,
    reason: str = '',
    idempotency_key: Optional[str] = None,
    source: str = DeliveryFeePayment.Source.AUTOMATIC,
    force_outside_window: bool = False,
    bypass_automation_flag: bool = False,
) -> tuple[DeliveryFeePayment, bool]:
    """
    Shared monthly fee attempt.

    Returns (payment, created_or_transitioned_to_paid).
    """
    settings_obj = get_delivery_fee_settings()
    local_now = billing_now(settings_obj)
    month = int(payment_month or local_now.month)
    year = int(payment_year or local_now.year)

    subscription = (
        CustomerSubscription.objects.select_related('meal', 'customer')
        .filter(customer=customer, status=CustomerSubscription.Status.ACTIVE)
        .first()
    )

    payment = (
        DeliveryFeePayment.objects.select_for_update()
        .filter(customer=customer, payment_year=year, payment_month=month)
        .exclude(status=DeliveryFeePayment.Status.REVERSED)
        .order_by('-id')
        .first()
    )
    if payment is None:
        payment = DeliveryFeePayment.objects.create(
            customer=customer,
            subscription=subscription,
            payment_year=year,
            payment_month=month,
            status=DeliveryFeePayment.Status.PENDING,
            source=source,
            reason=(reason or '').strip()
            or f'{billing_period_label(year, month)} Delivery Fee',
        )
        payment = DeliveryFeePayment.objects.select_for_update().get(pk=payment.pk)
    else:
        payment = DeliveryFeePayment.objects.select_for_update().get(pk=payment.pk)

    if payment.status == DeliveryFeePayment.Status.PAID:
        if source == DeliveryFeePayment.Source.MANUAL and actor_admin is not None:
            raise MonthlyBillingAlreadyPaidError(
                f'Delivery fee already paid for {billing_period_label(year, month)}.'
            )
        return payment, False

    is_manual_override = (
        source == DeliveryFeePayment.Source.MANUAL and amount_override is not None
    )

    if subscription is None and not is_manual_override:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.REQUIRES_REVIEW,
                failure_reason='NO_ACTIVE_SUBSCRIPTION',
            ),
            False,
        )

    if subscription is not None:
        payment.subscription = subscription

    meal = getattr(subscription, 'meal', None) if subscription else None
    # Skip free-delivery before missing-method review so blank methods stay SKIPPED.
    if meal and getattr(meal, 'is_free_delivery', False) and not is_manual_override:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.SKIPPED,
                failure_reason=REASON_FREE_DELIVERY,
                amount=Decimal('0.00'),
                fee_rule_code='free_delivery',
            ),
            False,
        )

    method = (
        (subscription.delivery_fee_method or '').strip() if subscription else ''
    )
    if not method and not is_manual_override:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.REQUIRES_REVIEW,
                failure_reason=REASON_MISSING_METHOD,
            ),
            False,
        )
    if (
        method
        and method != CustomerSubscription.DeliveryFeeMethod.MONTHLY
        and not is_manual_override
    ):
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.SKIPPED,
                failure_reason=REASON_NOT_MONTHLY,
            ),
            False,
        )
    if is_manual_override and not method:
        method = CustomerSubscription.DeliveryFeeMethod.MONTHLY

    if (
        source == DeliveryFeePayment.Source.AUTOMATIC
        and not bypass_automation_flag
        and not settings_obj.automation_enabled
    ):
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_AUTOMATION_DISABLED,
            ),
            False,
        )

    if (
        source == DeliveryFeePayment.Source.AUTOMATIC
        and not force_outside_window
        and not is_inside_billing_window(local_now, settings_obj)
        and payment.next_retry_at is None
    ):
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_OUTSIDE_WINDOW,
            ),
            False,
        )

    # Retry gate: if next_retry_at is in the future, skip.
    if (
        payment.next_retry_at is not None
        and payment.next_retry_at > timezone.now()
        and source == DeliveryFeePayment.Source.AUTOMATIC
        and actor_admin is None
    ):
        return payment, False

    # Automatic path requires at least one successful current-month meal charge.
    if source == DeliveryFeePayment.Source.AUTOMATIC and not is_manual_override:
        if not customer_has_successful_meal_in_month(customer, year, month):
            return (
                _mark_billing(
                    payment,
                    status=DeliveryFeePayment.Status.PENDING,
                    failure_reason=REASON_NO_CURRENT_MONTH_MEAL,
                    pricing_snapshot={
                        'eligibility_reason': REASON_NO_CURRENT_MONTH_MEAL,
                        'payment_month': month,
                        'payment_year': year,
                    },
                ),
                False,
            )

    try:
        if amount_override is not None:
            amount = validate_amount(amount_override)
            rule_code = 'manual_override'
            if subscription is not None:
                rule_code = (
                    subscription.delivery_fee_rule_code_snapshot or 'manual_override'
                )
            priced = {
                'amount': amount,
                'fee_rule_code': rule_code,
                'subscriber_count': count_active_subscribers_for_sub_location(
                    customer.delivery_sub_location_id
                ),
                'pricing_basis': 'manual_override',
            }
            proration = None
        else:
            priced = price_monthly_fee(subscription, settings_obj=settings_obj)
            amount = validate_amount(priced['amount'])
            proration = None
            if (
                source == DeliveryFeePayment.Source.AUTOMATIC
                and subscription is not None
                and method == CustomerSubscription.DeliveryFeeMethod.MONTHLY
                and is_first_ever_subscription(subscription)
            ):
                proration = compute_first_month_prorated_amount(
                    amount,
                    year=year,
                    month=month,
                    started_on=subscription.started_on,
                )
                amount = validate_amount(proration['amount'])
    except SubscriptionDeliveryFeeError as exc:
        status = DeliveryFeePayment.Status.REQUIRES_REVIEW
        code = exc.code or REASON_NO_MATCHING_TIER
        if code == 'MISSING_SUB_LOCATION':
            code = REASON_MISSING_SUB_LOCATION
        return (
            _mark_billing(
                payment,
                status=status,
                failure_reason=code,
            ),
            False,
        )

    pricing_snapshot = {
        'meal_period': (
            subscription.meal_period_snapshot if subscription is not None else None
        ),
        'quantity': (
            subscription.quantity if subscription is not None else None
        ),
        'delivery_fee_method': method,
        'amount': f'{amount:.2f}',
        'fee_rule_code': priced.get('fee_rule_code'),
        'subscriber_count': priced.get('subscriber_count'),
        'pricing_basis': priced.get('pricing_basis'),
        'tier': priced.get('tier'),
        'sub_location_id': customer.delivery_sub_location_id,
    }
    if proration is not None and proration.get('proration_applied'):
        pricing_snapshot.update(
            {
                'full_monthly_amount': f"{proration['full_monthly_amount']:.2f}",
                'subscription_started_on': proration['subscription_started_on'],
                'days_in_month': proration['days_in_month'],
                'remaining_billable_days': proration['remaining_billable_days'],
                'daily_delivery_fee': f"{proration['daily_delivery_fee']:.2f}",
                'proration_applied': True,
            }
        )
    else:
        pricing_snapshot['proration_applied'] = False

    wallet = get_or_create_wallet(customer)
    locked_wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)

    if locked_wallet.status == Wallet.Status.FROZEN:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_WALLET_FROZEN,
                amount=amount,
                fee_rule_code=priced.get('fee_rule_code') or '',
                pricing_snapshot=pricing_snapshot,
            ),
            False,
        )

    balance = Decimal(locked_wallet.balance).quantize(Decimal('0.01'))
    min_balance = Decimal(settings_obj.min_wallet_balance_for_fee).quantize(
        Decimal('0.01')
    )
    next_meal = next_eligible_meal_price(customer)

    if balance < min_balance:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_INSUFFICIENT_BALANCE,
                amount=amount,
                fee_rule_code=priced.get('fee_rule_code') or '',
                pricing_snapshot=pricing_snapshot,
            ),
            False,
        )
    if balance - amount < next_meal:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_INSUFFICIENT_RESIDUAL,
                amount=amount,
                fee_rule_code=priced.get('fee_rule_code') or '',
                pricing_snapshot={
                    **pricing_snapshot,
                    'next_meal_price': f'{next_meal:.2f}',
                    'wallet_balance': f'{balance:.2f}',
                },
            ),
            False,
        )

    if idempotency_key:
        existing_txn = (
            WalletTransaction.objects.filter(
                wallet=locked_wallet,
                idempotency_key=idempotency_key,
                type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            )
            .select_related('delivery_fee_payment')
            .first()
        )
        if existing_txn is not None:
            existing_payment = getattr(existing_txn, 'delivery_fee_payment', None)
            if existing_payment is not None:
                return existing_payment, False
            raise IdempotencyConflictError(
                'Idempotency key reused without a linked delivery fee payment.'
            )

    payment.status = DeliveryFeePayment.Status.PROCESSING
    payment.amount = amount
    payment.fee_rule_code = priced.get('fee_rule_code') or ''
    payment.pricing_snapshot = pricing_snapshot
    payment.failure_reason = ''
    payment.save(
        update_fields=[
            'status',
            'amount',
            'fee_rule_code',
            'pricing_snapshot',
            'failure_reason',
            'subscription',
            'updated_at',
        ]
    )

    period = billing_period_label(year, month)
    note = f'{period} Delivery Fee'
    reason_clean = (reason or '').strip() or note
    meta = {
        'purpose': 'monthly_delivery_fee',
        'delivery_fee_purpose': 'monthly',
        'payment_month': month,
        'payment_year': year,
        'reason': reason_clean,
        'pricing_snapshot': pricing_snapshot,
    }
    if actor_admin is not None:
        meta['actor_admin_id'] = actor_admin.pk
        meta['actor_admin_name'] = _admin_display(actor_admin)

    try:
        txn = debit_wallet(
            locked_wallet,
            amount,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
            method=WalletTransaction.Method.MANUAL,
            status=WalletTransaction.Status.COMPLETED,
            note=note,
            idempotency_key=idempotency_key or None,
            metadata=meta,
        )
    except InsufficientFundsError:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_INSUFFICIENT_BALANCE,
                amount=amount,
                pricing_snapshot=pricing_snapshot,
            ),
            False,
        )
    except WalletFrozenError:
        return (
            _mark_billing(
                payment,
                status=DeliveryFeePayment.Status.PENDING,
                failure_reason=REASON_WALLET_FROZEN,
                amount=amount,
                pricing_snapshot=pricing_snapshot,
            ),
            False,
        )

    now = timezone.now()
    if actor_admin is not None:
        txn.reviewed_by = actor_admin.user
        txn.reviewed_at = now
        txn.save(update_fields=['reviewed_by', 'reviewed_at', 'updated_at'])

    try:
        # Ensure unique paid constraint race safety.
        paid_exists = (
            DeliveryFeePayment.objects.select_for_update()
            .filter(
                customer=customer,
                payment_year=year,
                payment_month=month,
                status=DeliveryFeePayment.Status.PAID,
            )
            .exclude(pk=payment.pk)
            .exists()
        )
        if paid_exists:
            raise MonthlyBillingAlreadyPaidError(
                f'Delivery fee already paid for {period}.'
            )

        payment.status = DeliveryFeePayment.Status.PAID
        payment.wallet_transaction = txn
        payment.amount = amount
        payment.reason = reason_clean
        payment.source = source
        payment.deducted_by_admin = actor_admin
        payment.paid_at = now
        payment.next_retry_at = None
        payment.failure_reason = ''
        payment.pricing_snapshot = pricing_snapshot
        payment.fee_rule_code = priced.get('fee_rule_code') or ''
        payment.save()
    except IntegrityError as exc:
        raise MonthlyBillingAlreadyPaidError(
            f'Delivery fee already paid for {period}.'
        ) from exc

    txn_meta = dict(txn.metadata or {})
    txn_meta['delivery_fee_payment_public_id'] = str(payment.public_id)
    txn.metadata = txn_meta
    txn.save(update_fields=['metadata', 'updated_at'])

    evaluate_meal_stop_after_debit(customer)

    payment_id = payment.pk

    def _notify():
        from wallet.services.delivery_fee_notifications import (
            notify_customer_delivery_fee_deducted,
        )

        notify_customer_delivery_fee_deducted(payment_id)

    transaction.on_commit(_notify)
    return payment, True


def schedule_pending_billing_retries_after_recharge(
    customer: CustomerProfile,
    *,
    settings_obj=None,
) -> int:
    """Mark pending billings retry-eligible after configured delay. Returns count."""
    settings_obj = settings_obj or get_delivery_fee_settings()
    delay = timedelta(minutes=int(settings_obj.retry_delay_minutes or 10))
    when = timezone.now() + delay
    updated = (
        DeliveryFeePayment.objects.filter(
            customer=customer,
            status=DeliveryFeePayment.Status.PENDING,
        )
        .filter(
            Q(failure_reason__in=[
                REASON_INSUFFICIENT_BALANCE,
                REASON_INSUFFICIENT_RESIDUAL,
                REASON_WALLET_FROZEN,
                '',
            ])
            | Q(failure_reason='')
        )
        .update(next_retry_at=when, updated_at=timezone.now())
    )
    return int(updated)


def iter_eligible_monthly_subscription_ids(*, batch_size: int = 100):
    """Yield active monthly-method subscription PKs in pages."""
    last_id = 0
    while True:
        ids = list(
            CustomerSubscription.objects.filter(
                status=CustomerSubscription.Status.ACTIVE,
                delivery_fee_method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
                pk__gt=last_id,
            )
            .order_by('pk')
            .values_list('pk', flat=True)[:batch_size]
        )
        if not ids:
            break
        yield from ids
        last_id = ids[-1]


def process_monthly_delivery_fee_billing_batch(
    *,
    batch_size: int = 100,
    payment_month: int | None = None,
    payment_year: int | None = None,
    force_outside_window: bool = False,
) -> dict:
    """Process one billing run over eligible monthly subscriptions."""
    settings_obj = get_delivery_fee_settings()
    local_now = billing_now(settings_obj)
    month = int(payment_month or local_now.month)
    year = int(payment_year or local_now.year)

    stats = {
        'examined': 0,
        'paid': 0,
        'pending': 0,
        'skipped': 0,
        'requires_review': 0,
        'already_paid': 0,
        'errors': 0,
        'payment_month': month,
        'payment_year': year,
        'inside_window': is_inside_billing_window(local_now, settings_obj),
        'automation_enabled': settings_obj.automation_enabled,
    }

    # Also retry pending rows whose next_retry_at is due (including legacy blanks → review).
    due_pending = list(
        DeliveryFeePayment.objects.filter(
            status=DeliveryFeePayment.Status.PENDING,
            payment_year=year,
            payment_month=month,
        )
        .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=timezone.now()))
        .values_list('customer_id', flat=True)[: batch_size * 2]
    )

    customer_ids = set(due_pending)
    for sub_id in iter_eligible_monthly_subscription_ids(batch_size=batch_size):
        sub = CustomerSubscription.objects.select_related('customer').get(pk=sub_id)
        customer_ids.add(sub.customer_id)

    for customer_id in customer_ids:
        stats['examined'] += 1
        try:
            customer = CustomerProfile.objects.get(pk=customer_id)
            payment, paid = attempt_monthly_delivery_fee_billing(
                customer,
                payment_month=month,
                payment_year=year,
                source=DeliveryFeePayment.Source.AUTOMATIC,
                force_outside_window=force_outside_window,
            )
            if paid:
                stats['paid'] += 1
            elif payment.status == DeliveryFeePayment.Status.PAID:
                stats['already_paid'] += 1
            elif payment.status == DeliveryFeePayment.Status.PENDING:
                stats['pending'] += 1
            elif payment.status == DeliveryFeePayment.Status.SKIPPED:
                stats['skipped'] += 1
            elif payment.status == DeliveryFeePayment.Status.REQUIRES_REVIEW:
                stats['requires_review'] += 1
        except Exception:
            stats['errors'] += 1
    return stats


def preview_sub_location_billing(sub_location, *, settings_obj=None) -> dict:
    """Read-only billing preview for a sub-location (no wallet mutation)."""
    settings_obj = settings_obj or get_delivery_fee_settings()
    sub_location_id = sub_location.pk if hasattr(sub_location, 'pk') else sub_location
    count = count_active_subscribers_for_sub_location(sub_location_id)
    subscriptions = list(
        CustomerSubscription.objects.filter(
            status=CustomerSubscription.Status.ACTIVE,
            customer__delivery_sub_location_id=sub_location_id,
            delivery_fee_method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        ).select_related('customer', 'meal')
    )
    projected = Decimal('0.00')
    rows = []
    for sub in subscriptions:
        try:
            priced = price_monthly_fee(sub, settings_obj=settings_obj)
            amount = Decimal(priced['amount']).quantize(Decimal('0.01'))
            projected += amount
            rows.append(
                {
                    'customer_public_id': str(sub.customer.public_id),
                    'subscription_public_id': str(sub.public_id),
                    'meal_period': sub.meal_period_snapshot,
                    'amount': f'{amount:.2f}',
                    'fee_rule_code': priced.get('fee_rule_code'),
                    'subscriber_count': priced.get('subscriber_count'),
                }
            )
        except SubscriptionDeliveryFeeError as exc:
            rows.append(
                {
                    'customer_public_id': str(sub.customer.public_id),
                    'subscription_public_id': str(sub.public_id),
                    'meal_period': sub.meal_period_snapshot,
                    'amount': None,
                    'error_code': exc.code,
                    'detail': str(exc),
                }
            )
    return {
        'sub_location_id': sub_location_id,
        'active_subscriber_count': count,
        'monthly_eligible_count': len(subscriptions),
        'projected_collection': f'{projected:.2f}',
        'rows': rows,
    }
