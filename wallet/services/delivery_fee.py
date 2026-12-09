"""Manual admin delivery-fee deduction from customer wallet."""

from __future__ import annotations

import calendar
from decimal import Decimal
from typing import Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from orders.services.wallet_balance_thresholds import evaluate_meal_stop_after_debit
from user_management.models import AdminProfile, CustomerProfile
from wallet.models import DeliveryFeePayment, Wallet, WalletTransaction
from wallet.services.ledger import (
    IdempotencyConflictError,
    InsufficientFundsError,
    InvalidAmountError,
    WalletError,
    WalletFrozenError,
    debit_wallet,
    get_or_create_wallet,
    validate_amount,
)


class DeliveryFeeError(WalletError):
    """Base delivery-fee domain error."""


class DeliveryFeeAlreadyPaidError(DeliveryFeeError):
    def __init__(self, message: str = 'Delivery fee already paid for this month.'):
        super().__init__(message)
        self.code = 'DELIVERY_FEE_ALREADY_PAID'


class DeliveryFeePeriodError(DeliveryFeeError):
    def __init__(self, message: str = 'Invalid payment month or year.'):
        super().__init__(message)
        self.code = 'DELIVERY_FEE_INVALID_PERIOD'


def billing_period_label(year: int, month: int) -> str:
    return f'{calendar.month_name[month]} {year}'


def _validate_period(payment_month: int, payment_year: int) -> tuple[int, int]:
    try:
        month = int(payment_month)
        year = int(payment_year)
    except (TypeError, ValueError) as exc:
        raise DeliveryFeePeriodError('payment_month and payment_year must be integers.') from exc
    if month < 1 or month > 12:
        raise DeliveryFeePeriodError('payment_month must be between 1 and 12.')
    if year < 2000 or year > 2100:
        raise DeliveryFeePeriodError('payment_year is out of allowed range.')
    return month, year


def _admin_display(admin: AdminProfile | None) -> str:
    if admin is None:
        return ''
    user = admin.user
    full = f'{user.first_name} {user.last_name}'.strip()
    return full or user.email or user.username


def _find_idempotent_payment(
    wallet: Wallet,
    idempotency_key: Optional[str],
) -> DeliveryFeePayment | None:
    if not idempotency_key:
        return None
    txn = (
        WalletTransaction.objects.filter(
            wallet=wallet,
            idempotency_key=idempotency_key,
            type=WalletTransaction.Type.DELIVERY_FEE_PAYMENT,
        )
        .select_related('delivery_fee_payment')
        .order_by('created_at')
        .first()
    )
    if txn is None:
        return None
    payment = getattr(txn, 'delivery_fee_payment', None)
    return payment


def serialize_delivery_fee_payment(payment: DeliveryFeePayment) -> dict:
    admin = payment.deducted_by_admin
    txn = payment.wallet_transaction
    amount = payment.amount
    return {
        'public_id': str(payment.public_id),
        'customer_public_id': str(payment.customer.public_id),
        'amount': (
            f'{amount.quantize(Decimal("0.01")):.2f}' if amount is not None else None
        ),
        'payment_month': payment.payment_month,
        'payment_year': payment.payment_year,
        'period_label': billing_period_label(payment.payment_year, payment.payment_month),
        'status': payment.status,
        'reason': payment.reason,
        'failure_reason': getattr(payment, 'failure_reason', '') or None,
        'source': payment.source,
        'fee_rule_code': payment.fee_rule_code or None,
        'pricing_snapshot': getattr(payment, 'pricing_snapshot', None) or {},
        'next_retry_at': getattr(payment, 'next_retry_at', None),
        'deducted_by_admin': _admin_display(admin) or None,
        'deducted_by_admin_id': admin.pk if admin else None,
        'wallet_transaction_public_id': str(txn.public_id) if txn else None,
        'wallet_balance_after': (
            f'{txn.balance_after.quantize(Decimal("0.01")):.2f}'
            if txn is not None and txn.balance_after is not None
            else None
        ),
        'created_at': payment.created_at,
        'paid_at': getattr(payment, 'paid_at', None)
        or (
            payment.created_at
            if payment.status == DeliveryFeePayment.Status.PAID
            else None
        ),
    }


@transaction.atomic
def charge_delivery_fee(
    customer: CustomerProfile,
    amount,
    *,
    payment_month: int,
    payment_year: int,
    reason: str,
    actor_admin: AdminProfile,
    idempotency_key: Optional[str] = None,
    source: str = DeliveryFeePayment.Source.MANUAL,
    fee_rule_code: str = '',
    service_area_public_id=None,
    metadata: Optional[dict] = None,
) -> tuple[DeliveryFeePayment, bool]:
    """
    Debit customer wallet for a monthly delivery fee.

    Returns (payment, created). created=False on idempotent replay.
    Does not mutate Admin Wallet cash (custody model).
    """
    if actor_admin is None:
        raise DeliveryFeeError('Verified admin actor is required.')

    reason_clean = (reason or '').strip()
    if not reason_clean:
        raise DeliveryFeeError('reason is required.')

    month, year = _validate_period(payment_month, payment_year)
    amount = validate_amount(amount)
    wallet = get_or_create_wallet(customer)
    locked = Wallet.objects.select_for_update().get(pk=wallet.pk)

    existing = _find_idempotent_payment(locked, idempotency_key)
    if existing is not None:
        existing_amount = (existing.amount or Decimal('0.00')).quantize(Decimal('0.01'))
        if existing_amount != amount:
            raise IdempotencyConflictError(
                'Idempotency key was reused with a different amount.'
            )
        if (
            existing.payment_month != month
            or existing.payment_year != year
            or existing.customer_id != customer.pk
        ):
            raise IdempotencyConflictError(
                'Idempotency key was reused with different billing period or customer.'
            )
        return existing, False

    from wallet.services.monthly_delivery_fee_billing import (
        MonthlyBillingAlreadyPaidError,
        MonthlyBillingError,
        attempt_monthly_delivery_fee_billing,
    )

    try:
        payment, created = attempt_monthly_delivery_fee_billing(
            customer,
            payment_month=month,
            payment_year=year,
            actor_admin=actor_admin,
            amount_override=amount,
            reason=reason_clean,
            idempotency_key=idempotency_key,
            source=source or DeliveryFeePayment.Source.MANUAL,
            force_outside_window=True,
            bypass_automation_flag=True,
        )
    except MonthlyBillingAlreadyPaidError as exc:
        raise DeliveryFeeAlreadyPaidError(str(exc)) from exc
    except MonthlyBillingError as exc:
        raise DeliveryFeeError(str(exc)) from exc

    if payment.status == DeliveryFeePayment.Status.PAID:
        if created:
            updates = []
            if fee_rule_code:
                payment.fee_rule_code = fee_rule_code.strip()
                updates.append('fee_rule_code')
            if service_area_public_id is not None:
                payment.service_area_public_id = service_area_public_id
                updates.append('service_area_public_id')
            if metadata:
                payment.metadata = {**(payment.metadata or {}), **metadata}
                updates.append('metadata')
            if updates:
                payment.save(update_fields=[*updates, 'updated_at'])
        return payment, created

    reason_code = payment.failure_reason or payment.status
    if reason_code in {'INSUFFICIENT_BALANCE', 'INSUFFICIENT_NEXT_MEAL_RESIDUAL'}:
        raise InsufficientFundsError('Insufficient wallet balance')
    if reason_code == 'WALLET_FROZEN':
        raise WalletFrozenError('Wallet is frozen.')
    raise DeliveryFeeError(f'Unable to collect delivery fee ({reason_code}).')


def list_customer_delivery_fee_payments(customer: CustomerProfile):
    return (
        DeliveryFeePayment.objects.filter(customer=customer)
        .select_related(
            'deducted_by_admin__user',
            'wallet_transaction',
            'customer__user',
        )
        .order_by('-payment_year', '-payment_month', '-created_at', '-id')
    )


def build_delivery_fee_context(customer: CustomerProfile) -> dict:
    from user_management.services.admin_customer import (
        _display_name,
        build_active_subscription_payload,
        get_customer_wallet,
    )
    from user_management.validators import format_bd_phone_e164
    from wallet.services.monthly_delivery_fee_billing import next_eligible_meal_price

    wallet = get_customer_wallet(customer)
    if wallet is None:
        wallet = get_or_create_wallet(customer)

    history = [
        serialize_delivery_fee_payment(p)
        for p in list_customer_delivery_fee_payments(customer)[:24]
    ]
    today = timezone.localdate()
    current_rows = [
        h
        for h in history
        if h['payment_year'] == today.year and h['payment_month'] == today.month
    ]
    current_month_paid = next(
        (h for h in current_rows if h['status'] == DeliveryFeePayment.Status.PAID),
        None,
    )
    current_row = current_month_paid or (current_rows[0] if current_rows else None)

    phone = customer.phone or ''
    try:
        phone_display = format_bd_phone_e164(phone) if phone else ''
    except Exception:
        phone_display = phone

    active = build_active_subscription_payload(customer)
    sub_location = getattr(customer, 'delivery_sub_location', None)
    next_meal = next_eligible_meal_price(customer)

    return {
        'customer_public_id': str(customer.public_id),
        'customer_name': _display_name(customer),
        'phone': phone,
        'phone_display': phone_display or phone,
        'wallet_balance': f'{wallet.balance.quantize(Decimal("0.01")):.2f}',
        'recharge_balance': f'{wallet.recharge_balance.quantize(Decimal("0.01")):.2f}',
        'commission_balance': f'{wallet.commission_balance.quantize(Decimal("0.01")):.2f}',
        'wallet_status': wallet.status,
        'wallet_currency': wallet.currency,
        'active_subscription': active,
        'delivery_fee_method': (active or {}).get('delivery_fee_method'),
        'sub_location_public_id': (
            str(sub_location.public_id) if sub_location is not None else None
        ),
        'next_meal_reserve': f'{next_meal.quantize(Decimal("0.01")):.2f}',
        'current_month_status': current_row['status'] if current_row else None,
        'current_month_failure_reason': (
            current_row.get('failure_reason') if current_row else None
        ),
        'current_month_amount': current_row.get('amount') if current_row else None,
        'current_month_delivery_fee_paid': (
            current_month_paid['amount'] if current_month_paid else '0.00'
        ),
        'delivery_fee_history': history,
    }
