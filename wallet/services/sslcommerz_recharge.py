"""Wallet recharge through the SSLCOMMERZ hosted payment page."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from wallet.models import GatewayRechargeSession, Wallet, WalletTransaction
from wallet.services import sslcommerz_client as client
from wallet.services.funding import (
    BelowRegularRechargePendingError,
    RechargeBelowMinimumError,
    _ensure_active_for_customer,
    _has_pending_below_regular,
    complete_gateway_recharge,
    resolve_recharge_minimum,
)
from wallet.services.ledger import (
    IdempotencyConflictError,
    WalletError,
    get_or_create_wallet,
    validate_amount,
)

logger = logging.getLogger(__name__)

Status = GatewayRechargeSession.Status

GATEWAY_MINIMUM = Decimal('10.00')
RECHECK_INTERVAL = timedelta(seconds=5)
SESSION_LIFETIME = timedelta(hours=1)
OPEN_STATUSES = (Status.INITIATED, Status.PENDING)
# A confirmed payment still wins over these: the customer's money has arrived.
UNPAID_STATUSES = (*OPEN_STATUSES, Status.FAILED, Status.CANCELLED, Status.EXPIRED)
# No customer data and no card number, not even a masked one.
STORED_FIELDS = (
    'status', 'tran_id', 'val_id', 'amount', 'store_amount', 'currency', 'currency_type',
    'currency_amount', 'bank_tran_id', 'card_type', 'tran_date', 'risk_level', 'risk_title',
)


class OnlineRechargeDisabledError(WalletError):
    code = 'ONLINE_RECHARGE_DISABLED'

    def __init__(self):
        super().__init__('Online payment is not available.')


class GatewayUnavailableError(WalletError):
    code = 'GATEWAY_UNAVAILABLE'

    def __init__(self):
        super().__init__('Payment gateway is not available. Please try again.')


def start_recharge(
    customer_profile, amount, *, idempotency_key: Optional[str] = None
) -> GatewayRechargeSession:
    """Open a hosted payment session. The wallet balance does not change here."""
    if not client.is_enabled():
        raise OnlineRechargeDisabledError()
    amount = validate_amount(amount)
    session, created = _reserve_session(customer_profile, amount, idempotency_key or None)
    if not created:
        return session

    # Outside any database transaction: never hold a wallet lock during a network call.
    try:
        url, session_key = client.create_session(_session_fields(session, customer_profile))
    except client.SslcommerzError as exc:
        GatewayRechargeSession.objects.filter(pk=session.pk, status=Status.INITIATED).update(
            status=Status.FAILED,
            failure_reason='gateway_init_failed',
            updated_at=timezone.now(),
        )
        raise GatewayUnavailableError() from exc
    GatewayRechargeSession.objects.filter(pk=session.pk, status=Status.INITIATED).update(
        status=Status.PENDING,
        gateway_url=url,
        gateway_session_key=session_key[:255],
        updated_at=timezone.now(),
    )
    session.refresh_from_db()
    return session


@transaction.atomic
def _reserve_session(customer_profile, amount, idempotency_key):
    wallet = Wallet.objects.select_for_update().get(
        pk=get_or_create_wallet(customer_profile).pk
    )
    if idempotency_key:
        existing = GatewayRechargeSession.objects.filter(
            wallet=wallet, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            if existing.amount != amount:
                raise IdempotencyConflictError(
                    'Idempotency key was already used with a different amount.'
                )
            return existing, False

    minimum = resolve_recharge_minimum(wallet)
    floor = max(minimum.effective_minimum, GATEWAY_MINIMUM)
    if amount < floor:
        raise RechargeBelowMinimumError(floor)
    if amount < minimum.regular_minimum and _has_pending_below_regular(
        wallet, minimum.regular_minimum
    ):
        raise BelowRegularRechargePendingError()
    _ensure_active_for_customer(wallet)
    return (
        GatewayRechargeSession.objects.create(
            wallet=wallet,
            tran_id=f'BF{uuid.uuid4().hex[:28]}',
            amount=amount,
            currency=wallet.currency,
            idempotency_key=idempotency_key,
        ),
        True,
    )


def _session_fields(session: GatewayRechargeSession, customer_profile) -> dict:
    user = customer_profile.user
    callback = settings.SSLCOMMERZ_CALLBACK_BASE_URL.rstrip('/') + '/wallet/recharge/sslcommerz'
    ipn_base = settings.SSLCOMMERZ_IPN_BASE_URL or settings.SSLCOMMERZ_CALLBACK_BASE_URL
    return {
        'total_amount': f'{session.amount:.2f}',
        'currency': session.currency,
        'tran_id': session.tran_id,
        'success_url': f'{callback}/callback/success/',
        'fail_url': f'{callback}/callback/fail/',
        'cancel_url': f'{callback}/callback/cancel/',
        'ipn_url': f"{ipn_base.rstrip('/')}/wallet/recharge/sslcommerz/ipn/",
        'emi_option': '0',
        'cus_name': (user.get_full_name() or 'BeFood customer')[:50],
        'cus_email': user.email if 0 < len(user.email or '') <= 50 else 'noreply@befood.com.bd',
        'cus_phone': str(customer_profile.phone or 'N/A')[:20],
        'cus_add1': 'Chattogram',
        'cus_city': 'Chattogram',
        'cus_postcode': '4203',
        'cus_country': 'Bangladesh',
        'shipping_method': 'NO',
        'num_of_item': '1',
        'product_name': 'BeFood wallet recharge',
        'product_category': 'Wallet',
        'product_profile': 'non-physical-goods',
    }


def confirm_payment(session: GatewayRechargeSession, val_id: str) -> GatewayRechargeSession:
    """
    Ask the gateway about ``val_id`` and credit the wallet once if it really was paid.

    Safe to call any number of times and from IPN, callback and status check at once.
    Raises SslcommerzError when the gateway gives no answer; nothing changes then.
    """
    if session.status not in UNPAID_STATUSES:
        return session
    payment = client.validate_payment(val_id)
    paid = str(payment.get('status') or '').upper() in {'VALID', 'VALIDATED'}
    if not paid or payment.get('tran_id') != session.tran_id:
        logger.warning('SSLCOMMERZ validation rejected tran_id=%s', session.tran_id)
        return session
    return _apply_paid(session.pk, payment)


@transaction.atomic
def _apply_paid(session_pk: int, payment: dict) -> GatewayRechargeSession:
    session = GatewayRechargeSession.objects.select_for_update().get(pk=session_pk)
    if session.status not in UNPAID_STATUSES:
        return session

    session.val_id = str(payment.get('val_id') or '')[:100]
    session.gateway_data = {
        key: str(payment[key])[:255] for key in STORED_FIELDS if payment.get(key) is not None
    }
    problem = _payment_problem(session, payment)
    if problem:
        session.status = Status.REVIEW
        session.failure_reason = problem
        logger.error('SSLCOMMERZ payment held tran_id=%s reason=%s', session.tran_id, problem)
    else:
        session.wallet_transaction = complete_gateway_recharge(
            session.wallet,
            session.amount,
            method=WalletTransaction.Method.SSLCOMMERZ,
            external_ref=session.tran_id,
            idempotency_key=f'sslcommerz:{session.tran_id}',
            metadata={'gateway': session.gateway_data, 'is_sandbox': session.is_sandbox},
        )
        session.status = Status.COMPLETED
        session.failure_reason = ''
        session.completed_at = timezone.now()
    session.save()
    return session


def _payment_problem(session: GatewayRechargeSession, payment: dict) -> str:
    """Why a confirmed payment must not be credited automatically, or an empty string."""
    if payment.get('currency_type') != session.currency:
        return 'currency_mismatch'
    for key in ('amount', 'currency_amount'):
        try:
            if Decimal(str(payment.get(key))) != session.amount:
                return 'amount_mismatch'
        except InvalidOperation:
            return 'amount_mismatch'
    if str(payment.get('risk_level')) != '0':
        return 'high_risk'
    return ''


def mark_unpaid(session: GatewayRechargeSession, status: str, reason: str = '') -> None:
    """Record failure, cancellation or expiry. Never overrides a finished payment."""
    GatewayRechargeSession.objects.filter(pk=session.pk, status__in=OPEN_STATUSES).update(
        status=status, failure_reason=reason, updated_at=timezone.now()
    )
    session.refresh_from_db()


def refresh_session(session: GatewayRechargeSession) -> GatewayRechargeSession:
    """
    Reconcile an open session with the gateway, so a lost IPN cannot lose a payment.

    A failed or cancelled session is checked too: the customer may have paid after all.
    """
    if session.status in (Status.COMPLETED, Status.REVIEW) or not client.is_enabled():
        return session
    now = timezone.now()
    claimed = (
        GatewayRechargeSession.objects.filter(pk=session.pk)
        .filter(
            Q(last_checked_at__isnull=True) | Q(last_checked_at__lt=now - RECHECK_INTERVAL)
        )
        .update(last_checked_at=now)
    )
    if not claimed:
        return session
    try:
        attempts = client.query_transaction(session.tran_id)
        for attempt in attempts:
            if str(attempt.get('status')).upper() in {'VALID', 'VALIDATED'} and attempt.get(
                'val_id'
            ):
                session = confirm_payment(session, str(attempt['val_id']))
                if session.status in (Status.COMPLETED, Status.REVIEW):
                    return session
    except client.SslcommerzError:
        return session

    states = {str(attempt.get('status')).upper() for attempt in attempts}
    if states and states <= {'FAILED', 'CANCELLED'}:
        cancelled = states == {'CANCELLED'}
        mark_unpaid(
            session,
            Status.CANCELLED if cancelled else Status.FAILED,
            '' if cancelled else 'payment_failed',
        )
    elif session.created_at < now - SESSION_LIFETIME:
        mark_unpaid(session, Status.EXPIRED, 'session_expired')
    return session


def find_by_tran_id(tran_id) -> Optional[GatewayRechargeSession]:
    return (
        GatewayRechargeSession.objects.select_related('wallet')
        .filter(tran_id=str(tran_id or ''))
        .first()
    )
