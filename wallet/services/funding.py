"""Manual-verification customer funding: request, approve, reject."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import NamedTuple, Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from orders.services.order_wallet_settings import get_order_wallet_settings
from wallet.models import Wallet, WalletTransaction
from wallet.services.ledger import (
    BUCKET_RECHARGE,
    STRATEGY_RECHARGE_ONLY,
    IdempotencyConflictError,
    InsufficientFundsError,
    InvalidAmountError,
    ManualFundingDisabledError,
    PendingTransactionError,
    PlatformFloatError,
    WalletError,
    WalletFrozenError,
    _apply_credit,
    _apply_debit,
    _manual_funding_enabled,
    _snapshot_after,
    _sync_admin_wallet_recharge,
    _sync_admin_wallet_withdraw,
    get_or_create_wallet,
    validate_amount,
)
from wallet.services.withdrawable import compute_maximum_withdrawable

logger = logging.getLogger(__name__)

PROVIDER_RECHARGE_METHODS = frozenset(WalletTransaction.PROVIDER_RECHARGE_METHODS)


class RechargeMinimumResolution(NamedTuple):
    """Customer-effective recharge floor from Admin Settings + recharge history."""

    is_first_time: bool
    effective_minimum: Decimal
    regular_minimum: Decimal


class DuplicateProviderRefError(WalletError):
    """Recharge provider transaction id already used."""

    def __init__(self, message: str = 'This payment transaction id was already used.'):
        super().__init__(message)
        self.code = 'DUPLICATE_PROVIDER_REF'


class FundingRequestConflictError(WalletError):
    """Approve/reject attempted on a non-pending funding request."""

    def __init__(self, message: str = 'Funding request has already been processed.'):
        super().__init__(message)
        self.code = 'FUNDING_ALREADY_PROCESSED'


class RechargeBelowMinimumError(WalletError):
    """Recharge amount is below the customer-effective minimum."""

    def __init__(self, minimum: Decimal):
        self.minimum = minimum.quantize(Decimal('0.01'))
        super().__init__(f'Minimum recharge amount is {self.minimum:.2f} BDT.')
        self.code = 'RECHARGE_BELOW_MINIMUM'


class BelowRegularRechargePendingError(WalletError):
    """Second below-regular pending blocked while one already exists."""

    def __init__(
        self,
        message: str = (
            'A below-regular recharge request is already pending. '
            'Wait for approval or rejection before submitting another.'
        ),
    ):
        super().__init__(message)
        self.code = 'BELOW_REGULAR_RECHARGE_PENDING'


class FirstTimeFloorConflictError(WalletError):
    """Approve blocked: first-time floor already consumed by a completed recharge."""

    def __init__(
        self,
        message: str = (
            'This recharge cannot be approved because a completed recharge '
            'already exists and the amount is below the regular minimum.'
        ),
    ):
        super().__init__(message)
        self.code = 'FIRST_TIME_FLOOR_CONFLICT'


def resolve_recharge_minimum(wallet: Wallet) -> RechargeMinimumResolution:
    """
    Derive first-time flag and effective minimum from live Admin Settings.

    First-time = no completed ``type=recharge`` history. Referral/refund/adjustment
    credits and pending/failed recharges do not end first-time eligibility.
    """
    settings_obj = get_order_wallet_settings()
    regular = Decimal(settings_obj.minimum_recharge_amount).quantize(Decimal('0.01'))
    subscription_min = Decimal(settings_obj.min_wallet_balance_to_order).quantize(
        Decimal('0.01')
    )
    is_first_time = not WalletTransaction.objects.filter(
        wallet_id=wallet.pk,
        type=WalletTransaction.Type.RECHARGE,
        status=WalletTransaction.Status.COMPLETED,
    ).exists()
    effective = subscription_min if is_first_time else regular
    return RechargeMinimumResolution(
        is_first_time=is_first_time,
        effective_minimum=effective,
        regular_minimum=regular,
    )


def _has_pending_below_regular(wallet: Wallet, regular_minimum: Decimal) -> bool:
    return WalletTransaction.objects.filter(
        wallet_id=wallet.pk,
        type=WalletTransaction.Type.RECHARGE,
        status=WalletTransaction.Status.PENDING,
        amount__lt=regular_minimum,
    ).exists()


def sanitize_transaction_id(value: str) -> str:
    return (value or '').strip()


def _normalize_payment_method(method: str) -> str:
    normalized = (method or '').strip().lower()
    if normalized not in PROVIDER_RECHARGE_METHODS:
        raise InvalidAmountError(
            'payment_method must be one of: bkash, nagad, bank.'
        )
    return normalized


def _fingerprint_matches(
    existing: WalletTransaction,
    *,
    txn_type: str,
    amount: Decimal,
    method: str,
    external_ref: str,
    account_fp: str = '',
) -> bool:
    if existing.type != txn_type:
        return False
    if existing.amount != amount:
        return False
    if txn_type == WalletTransaction.Type.RECHARGE:
        return existing.method == method and existing.external_ref == external_ref
    # Withdraw fingerprint: type + amount + method + account identity.
    if existing.method != method:
        return False
    existing_fp = ''
    if isinstance(existing.metadata, dict):
        existing_fp = existing.metadata.get('payout_account_fingerprint') or ''
    return existing_fp == (account_fp or '')


def _lookup_idempotent(
    wallet: Wallet,
    idempotency_key: Optional[str],
    *,
    txn_type: str,
    amount: Decimal,
    method: str,
    external_ref: str,
    account_fp: str = '',
) -> Optional[WalletTransaction]:
    if not idempotency_key:
        return None
    existing = (
        WalletTransaction.objects.filter(wallet=wallet, idempotency_key=idempotency_key)
        .order_by('created_at')
        .first()
    )
    if existing is None:
        return None
    if not _fingerprint_matches(
        existing,
        txn_type=txn_type,
        amount=amount,
        method=method,
        external_ref=external_ref,
        account_fp=account_fp,
    ):
        raise IdempotencyConflictError(
            'Idempotency key was already used with a different funding payload.'
        )
    return existing


def _ensure_active_for_customer(wallet: Wallet) -> None:
    if wallet.status == Wallet.Status.FROZEN:
        raise WalletFrozenError('Wallet is frozen and cannot accept new funding requests.')


def _provider_ref_taken(method: str, external_ref: str, *, exclude_pk=None) -> bool:
    """True if a live (pending/completed) provider recharge already owns this ref."""
    qs = WalletTransaction.objects.filter(
        type=WalletTransaction.Type.RECHARGE,
        method=method,
        external_ref=external_ref,
        status__in=[
            WalletTransaction.Status.PENDING,
            WalletTransaction.Status.COMPLETED,
        ],
    )
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()


def _schedule_funding_notification(txn_id: int, kind: str) -> None:
    """Schedule admin email after commit; never raise into the request path."""

    def _send():
        try:
            from wallet.services.funding_notifications import (
                notify_admins_pending_recharge,
                notify_admins_pending_withdraw,
            )

            txn = WalletTransaction.objects.select_related(
                'wallet__customer__user',
            ).get(pk=txn_id)
            if kind == 'recharge':
                notify_admins_pending_recharge(txn)
            else:
                notify_admins_pending_withdraw(txn)
        except Exception:
            logger.exception(
                'Failed to send funding admin notification for txn_id=%s kind=%s',
                txn_id,
                kind,
            )

    transaction.on_commit(_send)


def _schedule_customer_recharge_approved_notification(txn_id: int) -> None:
    """Schedule customer push + invoice email after commit; never raise."""

    def _send():
        try:
            from wallet.services.funding_customer_notifications import (
                notify_customer_recharge_approved,
            )

            notify_customer_recharge_approved(txn_id)
        except Exception:
            logger.exception(
                'Failed customer recharge-approved notification for txn_id=%s',
                txn_id,
            )

    transaction.on_commit(_send)


def _schedule_customer_withdraw_resolved_notification(
    txn_id: int,
    *,
    outcome: str,
) -> None:
    """Schedule customer withdraw approve/reject push after commit; never raise."""

    def _send():
        try:
            from wallet.services.funding_customer_notifications import (
                notify_customer_withdraw_approved,
                notify_customer_withdraw_rejected,
            )

            if outcome == 'approved':
                notify_customer_withdraw_approved(txn_id)
            else:
                notify_customer_withdraw_rejected(txn_id)
        except Exception:
            logger.exception(
                'Failed customer withdraw-%s notification for txn_id=%s',
                outcome,
                txn_id,
            )

    transaction.on_commit(_send)


@transaction.atomic
def request_recharge(
    customer_profile,
    amount,
    *,
    payment_method: str,
    transaction_id: str,
    note: str = '',
    idempotency_key: Optional[str] = None,
) -> tuple[Wallet, WalletTransaction, bool]:
    """
    Create a pending recharge (no balance change).

    Returns (wallet, txn, created) where created=False on idempotent replay.
    """
    if not _manual_funding_enabled():
        raise ManualFundingDisabledError('Manual wallet funding is currently disabled.')

    amount = validate_amount(amount)
    method = _normalize_payment_method(payment_method)
    external_ref = sanitize_transaction_id(transaction_id)
    if not external_ref:
        raise InvalidAmountError('transaction_id is required.')

    wallet = get_or_create_wallet(customer_profile)
    locked = Wallet.objects.select_for_update().get(pk=wallet.pk)

    existing = _lookup_idempotent(
        locked,
        idempotency_key,
        txn_type=WalletTransaction.Type.RECHARGE,
        amount=amount,
        method=method,
        external_ref=external_ref,
    )
    if existing is not None:
        locked.refresh_from_db()
        return locked, existing, False

    resolution = resolve_recharge_minimum(locked)
    if amount < resolution.effective_minimum:
        raise RechargeBelowMinimumError(resolution.effective_minimum)
    if amount < resolution.regular_minimum and _has_pending_below_regular(
        locked, resolution.regular_minimum
    ):
        raise BelowRegularRechargePendingError()

    _ensure_active_for_customer(locked)

    if _provider_ref_taken(method, external_ref):
        raise DuplicateProviderRefError()

    try:
        txn = WalletTransaction.objects.create(
            wallet=locked,
            type=WalletTransaction.Type.RECHARGE,
            direction=WalletTransaction.Direction.CREDIT,
            amount=amount,
            balance_after=None,
            status=WalletTransaction.Status.PENDING,
            method=method,
            external_ref=external_ref,
            idempotency_key=idempotency_key or None,
            note=note or '',
        )
    except IntegrityError as exc:
        # Concurrent idempotency key or duplicate provider ref.
        if idempotency_key:
            raced = (
                WalletTransaction.objects.filter(
                    wallet=locked,
                    idempotency_key=idempotency_key,
                )
                .order_by('created_at')
                .first()
            )
            if raced is not None:
                if not _fingerprint_matches(
                    raced,
                    txn_type=WalletTransaction.Type.RECHARGE,
                    amount=amount,
                    method=method,
                    external_ref=external_ref,
                ):
                    raise IdempotencyConflictError(
                        'Idempotency key was already used with a different funding payload.'
                    ) from exc
                locked.refresh_from_db()
                return locked, raced, False
        if _provider_ref_taken(method, external_ref):
            raise DuplicateProviderRefError() from exc
        raise

    _schedule_funding_notification(txn.pk, 'recharge')
    locked.refresh_from_db()
    return locked, txn, True


@transaction.atomic
def request_withdraw(
    customer_profile,
    amount,
    *,
    method: str,
    payout_account: Optional[dict] = None,
    note: str = '',
    idempotency_key: Optional[str] = None,
) -> tuple[Wallet, WalletTransaction, bool]:
    """
    Create a pending withdraw and immediately reserve (debit) gross amount.

    Requires an enabled payout method and validated account details.
    Stores charge, net payout, and immutable fee snapshot on the transaction.

    Returns (wallet, txn, created).
    """
    from wallet.services.withdrawal_accounts import (
        account_fingerprint,
        validate_payout_account,
    )
    from wallet.services.withdrawal_charges import calculate_withdrawal_charge
    from wallet.services.withdrawal_settings import get_withdrawal_method_settings

    if not _manual_funding_enabled():
        raise ManualFundingDisabledError('Manual wallet funding is currently disabled.')

    amount = validate_amount(amount)
    method_settings = get_withdrawal_method_settings(method)
    normalized_account = validate_payout_account(
        method_settings.method,
        payout_account,
        settings_obj=method_settings,
    )
    charge_result = calculate_withdrawal_charge(amount, method_settings)
    account_fp = account_fingerprint(method_settings.method, normalized_account)
    external_ref = ''
    method = method_settings.method

    wallet = get_or_create_wallet(customer_profile)
    locked = Wallet.objects.select_for_update().get(pk=wallet.pk)

    existing = _lookup_idempotent(
        locked,
        idempotency_key,
        txn_type=WalletTransaction.Type.WITHDRAW,
        amount=amount,
        method=method,
        external_ref=external_ref,
        account_fp=account_fp,
    )
    if existing is not None:
        locked.refresh_from_db()
        return locked, existing, False

    _ensure_active_for_customer(locked)

    from orders.services.meal_payment import compute_finalized_meal_liability
    from orders.services.subscription_service import get_active_subscription

    meal_stop = get_order_wallet_settings().meal_stop_threshold
    has_active = get_active_subscription(customer_profile) is not None
    liability = Decimal('0.00')
    if not has_active:
        liability = compute_finalized_meal_liability(customer_profile)
    max_withdrawable = compute_maximum_withdrawable(
        locked.recharge_balance,
        meal_stop,
        has_active_subscription=has_active,
        finalized_meal_liability=liability,
    )
    if amount > max_withdrawable:
        if has_active:
            detail = (
                f'Maximum withdrawable is {max_withdrawable:.2f}. '
                f'Please keep at least {meal_stop:.2f} recharge balance for meal service.'
            )
        else:
            detail = (
                f'Maximum withdrawable is {max_withdrawable:.2f}. '
                f'Recharge must cover finalized meal liability of {liability:.2f}.'
            )
        raise InsufficientFundsError(detail)

    sid = transaction.savepoint()
    # Recharge-only: commission_balance is never withdrawn. Gross reserved.
    _apply_debit(locked, amount, STRATEGY_RECHARGE_ONLY)
    locked.save(
        update_fields=[
            'balance',
            'recharge_balance',
            'commission_balance',
            'updated_at',
        ]
    )
    snap = _snapshot_after(locked)
    metadata = {
        'payout_account_fingerprint': account_fp,
        'withdrawal': {
            'gross_amount': f'{charge_result.gross_amount:.2f}',
            'withdrawal_charge': f'{charge_result.withdrawal_charge:.2f}',
            'net_payout_amount': f'{charge_result.net_payout_amount:.2f}',
        },
    }

    try:
        txn = WalletTransaction.objects.create(
            wallet=locked,
            type=WalletTransaction.Type.WITHDRAW,
            direction=WalletTransaction.Direction.DEBIT,
            amount=amount,
            balance_after=snap['balance_after'],
            recharge_balance_after=snap['recharge_balance_after'],
            commission_balance_after=snap['commission_balance_after'],
            status=WalletTransaction.Status.PENDING,
            method=method,
            external_ref=external_ref,
            idempotency_key=idempotency_key or None,
            note=note or '',
            metadata=metadata,
            withdrawal_charge=charge_result.withdrawal_charge,
            net_payout_amount=charge_result.net_payout_amount,
            payout_account=normalized_account,
            charge_config_snapshot=charge_result.snapshot,
        )
    except IntegrityError as exc:
        transaction.savepoint_rollback(sid)
        locked.refresh_from_db()
        if idempotency_key:
            raced = (
                WalletTransaction.objects.filter(
                    wallet=locked,
                    idempotency_key=idempotency_key,
                )
                .order_by('created_at')
                .first()
            )
            if raced is not None:
                if not _fingerprint_matches(
                    raced,
                    txn_type=WalletTransaction.Type.WITHDRAW,
                    amount=amount,
                    method=method,
                    external_ref=external_ref,
                    account_fp=account_fp,
                ):
                    raise IdempotencyConflictError(
                        'Idempotency key was already used with a different funding payload.'
                    ) from exc
                return locked, raced, False
        raise

    transaction.savepoint_commit(sid)
    _schedule_funding_notification(txn.pk, 'withdraw')
    wallet.balance = locked.balance
    wallet.recharge_balance = locked.recharge_balance
    wallet.commission_balance = locked.commission_balance
    return locked, txn, True


@transaction.atomic
def approve_recharge(
    txn: WalletTransaction,
    *,
    reviewed_by,
    enforce_minimum: bool = True,
) -> WalletTransaction:
    """Approve pending recharge: credit customer + Admin Wallet custody.

    ``enforce_minimum=False`` is only for money that a gateway has already collected.

    Attaches transient ``meal_service_restored`` (bool) from meal-stop resume
    evaluation for the admin approve API response.
    """
    from orders.services.wallet_balance_thresholds import maybe_resume_after_wallet_credit
    from wallet.services.transaction_invoice import ensure_invoice_for_recharge

    locked_txn = WalletTransaction.objects.select_for_update().get(pk=txn.pk)
    if locked_txn.type != WalletTransaction.Type.RECHARGE:
        raise PendingTransactionError('Not a recharge funding request.')
    if locked_txn.status != WalletTransaction.Status.PENDING:
        raise FundingRequestConflictError()

    wallet = Wallet.objects.select_for_update().get(pk=locked_txn.wallet_id)
    # Admin resolution allowed even if wallet is frozen after submit.

    regular_minimum = Decimal(
        get_order_wallet_settings().minimum_recharge_amount
    ).quantize(Decimal('0.01'))
    if enforce_minimum and locked_txn.amount < regular_minimum:
        has_completed_recharge = WalletTransaction.objects.filter(
            wallet_id=wallet.pk,
            type=WalletTransaction.Type.RECHARGE,
            status=WalletTransaction.Status.COMPLETED,
        ).exists()
        if has_completed_recharge:
            raise FirstTimeFloorConflictError()

    previous_balance = wallet.balance
    _apply_credit(wallet, locked_txn.amount, BUCKET_RECHARGE)
    wallet.save(
        update_fields=[
            'balance',
            'recharge_balance',
            'commission_balance',
            'updated_at',
        ]
    )
    snap = _snapshot_after(wallet)

    now = timezone.now()
    locked_txn.status = WalletTransaction.Status.COMPLETED
    locked_txn.balance_after = snap['balance_after']
    locked_txn.recharge_balance_after = snap['recharge_balance_after']
    locked_txn.commission_balance_after = snap['commission_balance_after']
    locked_txn.reviewed_by = reviewed_by
    locked_txn.reviewed_at = now
    locked_txn.rejection_reason = ''
    locked_txn.save(
        update_fields=[
            'status',
            'balance_after',
            'recharge_balance_after',
            'commission_balance_after',
            'reviewed_by',
            'reviewed_at',
            'rejection_reason',
            'updated_at',
        ]
    )
    ensure_invoice_for_recharge(locked_txn, previous_balance=previous_balance)
    _sync_admin_wallet_recharge(locked_txn)
    # Same spendable balance / threshold math as cron via shared helper.
    locked_txn.meal_service_restored = maybe_resume_after_wallet_credit(wallet.customer)
    try:
        from wallet.services.monthly_delivery_fee_billing import (
            schedule_pending_billing_retries_after_recharge,
        )

        schedule_pending_billing_retries_after_recharge(wallet.customer)
    except Exception:
        # Recharge must succeed even if billing retry scheduling fails.
        pass
    _schedule_customer_recharge_approved_notification(locked_txn.pk)
    try:
        from analytics.services.emit import emit_wallet_recharge_success

        emit_wallet_recharge_success(
            user=wallet.customer.user,
            transaction_id=locked_txn.pk,
        )
    except Exception:
        pass
    return locked_txn


@transaction.atomic
def complete_gateway_recharge(
    wallet: Wallet,
    amount,
    *,
    method: str,
    external_ref: str,
    idempotency_key: str,
    metadata: Optional[dict] = None,
) -> WalletTransaction:
    """
    Credit a recharge that a payment gateway has collected and confirmed.

    Runs the same completion as an admin approval (custody, invoice, meal resume, fee
    retry, notification). The caller must have validated the payment with the gateway.
    Idempotent per wallet and key.
    """
    amount = validate_amount(amount)
    if not idempotency_key:
        raise InvalidAmountError('idempotency_key is required.')
    locked = Wallet.objects.select_for_update().get(pk=wallet.pk)
    existing = _lookup_idempotent(
        locked,
        idempotency_key,
        txn_type=WalletTransaction.Type.RECHARGE,
        amount=amount,
        method=method,
        external_ref=external_ref,
    )
    if existing is not None:
        return existing
    txn = WalletTransaction.objects.create(
        wallet=locked,
        type=WalletTransaction.Type.RECHARGE,
        direction=WalletTransaction.Direction.CREDIT,
        amount=amount,
        status=WalletTransaction.Status.PENDING,
        method=method,
        external_ref=external_ref,
        idempotency_key=idempotency_key,
        metadata=metadata or {},
    )
    return approve_recharge(txn, reviewed_by=None, enforce_minimum=False)


@transaction.atomic
def reject_recharge(
    txn: WalletTransaction,
    *,
    reviewed_by,
    reason: str = '',
) -> WalletTransaction:
    locked_txn = WalletTransaction.objects.select_for_update().get(pk=txn.pk)
    if locked_txn.type != WalletTransaction.Type.RECHARGE:
        raise PendingTransactionError('Not a recharge funding request.')
    if locked_txn.status != WalletTransaction.Status.PENDING:
        raise FundingRequestConflictError()

    # Lock wallet for consistent ordering with approve paths.
    Wallet.objects.select_for_update().get(pk=locked_txn.wallet_id)

    now = timezone.now()
    locked_txn.status = WalletTransaction.Status.FAILED
    locked_txn.reviewed_by = reviewed_by
    locked_txn.reviewed_at = now
    locked_txn.rejection_reason = (reason or '').strip()[:500]
    locked_txn.save(
        update_fields=[
            'status',
            'reviewed_by',
            'reviewed_at',
            'rejection_reason',
            'updated_at',
        ]
    )
    try:
        from analytics.services.emit import emit_wallet_recharge_failed

        emit_wallet_recharge_failed(
            user=locked_txn.wallet.customer.user,
            transaction_id=locked_txn.pk,
        )
    except Exception:
        pass
    return locked_txn


@transaction.atomic
def approve_withdraw(
    txn: WalletTransaction,
    *,
    reviewed_by,
    external_ref: str = '',
    admin_note: str = '',
) -> WalletTransaction:
    """
    Finalize pending withdraw and debit Admin Wallet custody by **net payout**.

    Float shortfall raises PlatformFloatError and leaves the request pending
    with review fields untouched (full rollback of this atomic block).
    """
    locked_txn = WalletTransaction.objects.select_for_update().get(pk=txn.pk)
    if locked_txn.type != WalletTransaction.Type.WITHDRAW:
        raise PendingTransactionError('Not a withdraw funding request.')
    if locked_txn.status != WalletTransaction.Status.PENDING:
        raise FundingRequestConflictError()

    Wallet.objects.select_for_update().get(pk=locked_txn.wallet_id)

    # Mark completed then custody-sync; float shortfall rolls back the atomic block.
    now = timezone.now()
    locked_txn.status = WalletTransaction.Status.COMPLETED
    locked_txn.reviewed_by = reviewed_by
    locked_txn.reviewed_at = now
    locked_txn.rejection_reason = ''
    ref = (external_ref or '').strip()[:255]
    if ref:
        locked_txn.external_ref = ref
    note = (admin_note or '').strip()[:500]
    if note:
        locked_txn.admin_note = note
    update_fields = [
        'status',
        'reviewed_by',
        'reviewed_at',
        'rejection_reason',
        'updated_at',
    ]
    if ref:
        update_fields.append('external_ref')
    if note:
        update_fields.append('admin_note')
    locked_txn.save(update_fields=update_fields)
    try:
        _sync_admin_wallet_withdraw(locked_txn)
    except PlatformFloatError:
        # Full atomic rollback restores pending + untouched review fields.
        raise

    _schedule_customer_withdraw_resolved_notification(
        locked_txn.pk,
        outcome='approved',
    )
    return locked_txn


@transaction.atomic
def reject_withdraw(
    txn: WalletTransaction,
    *,
    reviewed_by,
    reason: str = '',
) -> WalletTransaction:
    """
    Reject pending withdraw: release reservation credit.

    Attaches transient ``meal_service_restored`` (bool) from meal-stop resume
    evaluation for the admin reject API response (same helper as approve_recharge).
    """
    from orders.services.wallet_balance_thresholds import maybe_resume_after_wallet_credit

    locked_txn = WalletTransaction.objects.select_for_update().get(pk=txn.pk)
    if locked_txn.type != WalletTransaction.Type.WITHDRAW:
        raise PendingTransactionError('Not a withdraw funding request.')
    if locked_txn.status != WalletTransaction.Status.PENDING:
        raise FundingRequestConflictError()

    wallet = Wallet.objects.select_for_update().get(pk=locked_txn.wallet_id)
    # Release reservation even if wallet was frozen after submit.
    _apply_credit(wallet, locked_txn.amount, BUCKET_RECHARGE)
    wallet.save(
        update_fields=[
            'balance',
            'recharge_balance',
            'commission_balance',
            'updated_at',
        ]
    )
    snap = _snapshot_after(wallet)

    now = timezone.now()
    locked_txn.status = WalletTransaction.Status.FAILED
    locked_txn.balance_after = snap['balance_after']
    locked_txn.recharge_balance_after = snap['recharge_balance_after']
    locked_txn.commission_balance_after = snap['commission_balance_after']
    locked_txn.reviewed_by = reviewed_by
    locked_txn.reviewed_at = now
    locked_txn.rejection_reason = (reason or '').strip()[:500]
    locked_txn.save(
        update_fields=[
            'status',
            'balance_after',
            'recharge_balance_after',
            'commission_balance_after',
            'reviewed_by',
            'reviewed_at',
            'rejection_reason',
            'updated_at',
        ]
    )
    # Same spendable balance / threshold math as recharge approve via shared helper.
    locked_txn.meal_service_restored = maybe_resume_after_wallet_credit(wallet.customer)
    _schedule_customer_withdraw_resolved_notification(
        locked_txn.pk,
        outcome='rejected',
    )
    return locked_txn
