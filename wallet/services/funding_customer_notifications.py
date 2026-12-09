"""Best-effort customer push + invoice email after funding resolution."""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from notifications.services.device_service import get_user_device_tokens
from notifications.services.fcm_service import FCMNotConfiguredError, send_to_tokens
from notifications.services.inbox_service import create_inbox_notification
from user_management.services.email_branding import build_brand_email_context
from wallet.models import WalletTransaction
from wallet.services.transaction_invoice import build_invoice_context

logger = logging.getLogger(__name__)

# Mobile deep-link screen key (documented for befood_mobile).
FUNDING_SCREEN = 'wallet'
RECHARGE_APPROVED_SCREEN = FUNDING_SCREEN
WITHDRAW_SCREEN = FUNDING_SCREEN

RECHARGE_APPROVED_TYPE = 'wallet_recharge_approved'
WITHDRAW_APPROVED_TYPE = 'wallet_withdraw_approved'
WITHDRAW_REJECTED_TYPE = 'wallet_withdraw_rejected'


def _format_amount(value) -> str:
    return f'{value:.2f}'


def _resolve_balance(txn: WalletTransaction):
    if txn.balance_after is not None:
        return txn.balance_after
    return txn.wallet.balance


def _send_push_and_inbox(
    *,
    user,
    title: str,
    body: str,
    notification_type: str,
    data: dict,
    screen: str = FUNDING_SCREEN,
) -> None:
    create_inbox_notification(
        user,
        title=title,
        body=body,
        notification_type=notification_type,
        screen=screen,
        data=data,
    )
    tokens = get_user_device_tokens(user)
    if not tokens:
        logger.info(
            'Skipping %s push: no tokens user_id=%s entity_id=%s',
            notification_type,
            getattr(user, 'pk', None),
            data.get('entity_id'),
        )
        return
    send_to_tokens(tokens, title, body, data)


def _send_recharge_approved_push(*, user, txn: WalletTransaction, amount, balance) -> None:
    amount_s = _format_amount(amount)
    balance_s = _format_amount(balance)
    reviewed_at = txn.reviewed_at or timezone.now()
    # EN primary title/body; BN companion retained (delivery-fee bilingual style).
    title = 'Wallet Credited Successfully'
    body = (
        f'BDT {amount_s} has been credited to your BeFood account. '
        f'Available Balance: BDT {balance_s}.\n\n'
        f'BDT {amount_s} আপনার BeFood অ্যাকাউন্টে জমা হয়েছে। '
        f'উপলব্ধ ব্যালেন্স: BDT {balance_s}।'
    )
    data = {
        'type': RECHARGE_APPROVED_TYPE,
        'screen': RECHARGE_APPROVED_SCREEN,
        'entity_type': 'wallet_transaction',
        'entity_id': str(txn.public_id),
        'amount': amount_s,
        'balance': balance_s,
        'invoice_number': txn.invoice_number or '',
        'approved_at': timezone.localtime(reviewed_at).isoformat(),
    }
    _send_push_and_inbox(
        user=user,
        title=title,
        body=body,
        notification_type=RECHARGE_APPROVED_TYPE,
        data=data,
        screen=RECHARGE_APPROVED_SCREEN,
    )


def _send_recharge_invoice_email(*, user, txn: WalletTransaction) -> None:
    email_addr = (getattr(user, 'email', None) or '').strip()
    if not email_addr:
        logger.info(
            'Skipping recharge invoice email: no address user_id=%s txn=%s',
            getattr(user, 'pk', None),
            txn.public_id,
        )
        return

    invoice = build_invoice_context(txn)
    context = build_brand_email_context(user, extra=invoice)
    subject = render_to_string(
        'emails/wallet_recharge_invoice_subject.txt',
        context,
    ).strip()
    text_body = render_to_string('emails/wallet_recharge_invoice_email.txt', context)
    html_body = render_to_string('emails/wallet_recharge_invoice_email.html', context)
    message = EmailMultiAlternatives(
        subject,
        text_body,
        settings.DEFAULT_FROM_EMAIL,
        [email_addr],
    )
    message.attach_alternative(html_body, 'text/html')
    message.send(fail_silently=False)


def notify_customer_recharge_approved(txn_id: int) -> None:
    """
    Send FCM push then branded invoice email for a completed recharge.

    Never raises into callers — approval credit must stay committed.
    Push and email failures are isolated from each other.
    """
    try:
        txn = WalletTransaction.objects.select_related(
            'wallet__customer__user',
        ).get(pk=txn_id)
    except WalletTransaction.DoesNotExist:
        logger.warning('Recharge notify skipped: txn_id=%s missing', txn_id)
        return

    if txn.type != WalletTransaction.Type.RECHARGE:
        logger.info('Recharge notify skipped: not a recharge txn=%s', txn.public_id)
        return
    if txn.status != WalletTransaction.Status.COMPLETED:
        logger.info(
            'Recharge notify skipped: status=%s txn=%s',
            txn.status,
            txn.public_id,
        )
        return

    try:
        user = txn.wallet.customer.user
    except Exception:
        logger.exception('Recharge notify failed loading user txn=%s', txn.public_id)
        return

    amount = txn.amount
    balance = _resolve_balance(txn)

    try:
        _send_recharge_approved_push(user=user, txn=txn, amount=amount, balance=balance)
    except FCMNotConfiguredError:
        logger.info(
            'FCM not configured; skipped recharge-approved push txn=%s',
            txn.public_id,
        )
    except Exception:
        logger.exception('Recharge-approved push failed txn=%s', txn.public_id)

    try:
        _send_recharge_invoice_email(user=user, txn=txn)
    except Exception:
        logger.exception('Recharge invoice email failed txn=%s', txn.public_id)


def _send_withdraw_approved_push(
    *,
    user,
    txn: WalletTransaction,
    amount,
    balance,
    net_payout=None,
) -> None:
    from wallet.services.withdrawal_charges import resolve_net_payout

    amount_s = _format_amount(amount)
    net = net_payout if net_payout is not None else resolve_net_payout(txn)
    net_s = _format_amount(net)
    balance_s = _format_amount(balance)
    reviewed_at = txn.reviewed_at or timezone.now()
    title = 'Withdrawal Successful'
    body = (
        f'Your withdrawal of BDT {amount_s} was successful. '
        f'Net payout: BDT {net_s}. Available Balance: BDT {balance_s}.\n\n'
        f'আপনার BDT {amount_s} উইথড্রল সফল হয়েছে। '
        f'নেট পেআউট: BDT {net_s}। উপলব্ধ ব্যালেন্স: BDT {balance_s}।'
    )
    data = {
        'type': WITHDRAW_APPROVED_TYPE,
        'screen': WITHDRAW_SCREEN,
        'entity_type': 'wallet_transaction',
        'entity_id': str(txn.public_id),
        'amount': amount_s,
        'net_payout_amount': net_s,
        'balance': balance_s,
        'approved_at': timezone.localtime(reviewed_at).isoformat(),
    }
    _send_push_and_inbox(
        user=user,
        title=title,
        body=body,
        notification_type=WITHDRAW_APPROVED_TYPE,
        data=data,
        screen=WITHDRAW_SCREEN,
    )


def _send_withdraw_rejected_push(
    *,
    user,
    txn: WalletTransaction,
    amount,
    reason: str = '',
    balance=None,
) -> None:
    amount_s = _format_amount(amount)
    balance_value = balance if balance is not None else _resolve_balance(txn)
    balance_s = _format_amount(balance_value)
    reviewed_at = txn.reviewed_at or timezone.now()
    reason_s = (reason or '').strip()
    title = 'Withdrawal Failed'
    en_body = (
        f'Your withdrawal request of BDT {amount_s} could not be completed. '
        f'Available Balance: BDT {balance_s}.'
    )
    bn_body = (
        f'আপনার BDT {amount_s} উইথড্রল অনুরোধ সম্পন্ন করা যায়নি। '
        f'উপলব্ধ ব্যালেন্স: BDT {balance_s}।'
    )
    if reason_s:
        en_body = f'{en_body} Reason: {reason_s}.'
        bn_body = f'{bn_body} কারণ: {reason_s}।'
    body = f'{en_body}\n\n{bn_body}'
    data = {
        'type': WITHDRAW_REJECTED_TYPE,
        'screen': WITHDRAW_SCREEN,
        'entity_type': 'wallet_transaction',
        'entity_id': str(txn.public_id),
        'amount': amount_s,
        'balance': balance_s,
        'rejected_at': timezone.localtime(reviewed_at).isoformat(),
        'rejection_reason': reason_s,
    }
    _send_push_and_inbox(
        user=user,
        title=title,
        body=body,
        notification_type=WITHDRAW_REJECTED_TYPE,
        data=data,
        screen=WITHDRAW_SCREEN,
    )


def notify_customer_withdraw_approved(txn_id: int) -> None:
    """Send FCM + inbox for a completed withdraw. Never raises into callers."""
    try:
        txn = WalletTransaction.objects.select_related(
            'wallet__customer__user',
        ).get(pk=txn_id)
    except WalletTransaction.DoesNotExist:
        logger.warning('Withdraw-approved notify skipped: txn_id=%s missing', txn_id)
        return

    if txn.type != WalletTransaction.Type.WITHDRAW:
        logger.info(
            'Withdraw-approved notify skipped: not a withdraw txn=%s',
            txn.public_id,
        )
        return
    if txn.status != WalletTransaction.Status.COMPLETED:
        logger.info(
            'Withdraw-approved notify skipped: status=%s txn=%s',
            txn.status,
            txn.public_id,
        )
        return

    try:
        user = txn.wallet.customer.user
    except Exception:
        logger.exception(
            'Withdraw-approved notify failed loading user txn=%s',
            txn.public_id,
        )
        return

    from wallet.services.withdrawal_charges import resolve_net_payout

    amount = txn.amount
    balance = _resolve_balance(txn)
    net_payout = resolve_net_payout(txn)

    try:
        _send_withdraw_approved_push(
            user=user,
            txn=txn,
            amount=amount,
            balance=balance,
            net_payout=net_payout,
        )
    except FCMNotConfiguredError:
        logger.info(
            'FCM not configured; skipped withdraw-approved push txn=%s',
            txn.public_id,
        )
    except Exception:
        logger.exception('Withdraw-approved push failed txn=%s', txn.public_id)


def notify_customer_withdraw_rejected(txn_id: int) -> None:
    """Send FCM + inbox for a rejected withdraw. Never raises into callers."""
    try:
        txn = WalletTransaction.objects.select_related(
            'wallet__customer__user',
        ).get(pk=txn_id)
    except WalletTransaction.DoesNotExist:
        logger.warning('Withdraw-rejected notify skipped: txn_id=%s missing', txn_id)
        return

    if txn.type != WalletTransaction.Type.WITHDRAW:
        logger.info(
            'Withdraw-rejected notify skipped: not a withdraw txn=%s',
            txn.public_id,
        )
        return
    if txn.status != WalletTransaction.Status.FAILED:
        logger.info(
            'Withdraw-rejected notify skipped: status=%s txn=%s',
            txn.status,
            txn.public_id,
        )
        return

    try:
        user = txn.wallet.customer.user
    except Exception:
        logger.exception(
            'Withdraw-rejected notify failed loading user txn=%s',
            txn.public_id,
        )
        return

    try:
        _send_withdraw_rejected_push(
            user=user,
            txn=txn,
            amount=txn.amount,
            reason=txn.rejection_reason or '',
            balance=_resolve_balance(txn),
        )
    except FCMNotConfiguredError:
        logger.info(
            'FCM not configured; skipped withdraw-rejected push txn=%s',
            txn.public_id,
        )
    except Exception:
        logger.exception('Withdraw-rejected push failed txn=%s', txn.public_id)
