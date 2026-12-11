"""Long low-balance meal-block auto-cancel pass and admin digest email."""

from __future__ import annotations

import calendar
import html
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from orders.models import (
    CustomerSubscription,
    LongMealBlockCancelRun,
    OrderDelivery,
    OrderWalletSettings,
    SubscriptionCancellation,
)
from orders.services.meal_demand import _meal_block_days_for_customer
from orders.services.meal_off import get_meal_off_settings, meal_off_business_now
from orders.services.subscription_service import cancel_subscription
from user_management.services.email_branding import (
    BRAND_DEEP_INK,
    BRAND_NAME,
    BRAND_WARM_WHITE,
    BRAND_YELLOW,
)
from wallet.models import DeliveryFeePayment
from wallet.services.funding_notifications import resolve_funding_admin_emails
from wallet.services.ledger import get_or_create_wallet

logger = logging.getLogger(__name__)

LONG_BLOCK_CANCEL_REASON = (
    'Automatic cancellation after the low-balance meal block exceeded the configured maximum.'
)

UNPAID_STATUSES = {
    DeliveryFeePayment.Status.PENDING,
    DeliveryFeePayment.Status.PROCESSING,
    DeliveryFeePayment.Status.FAILED,
    DeliveryFeePayment.Status.REQUIRES_REVIEW,
}

# Stable snake_case codes for manual-review rows and warning logs.
REVIEW_REASON_MISSING_PACKAGE = 'missing_package'
REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD = 'blank_or_unknown_method'
REVIEW_REASON_MISSING_PAYMENT = 'missing_payment'
REVIEW_REASON_SKIPPED_PAYMENT = 'skipped_payment'
REVIEW_REASON_NULL_AMOUNT = 'null_amount'
REVIEW_REASON_UNRECOGNIZED_STATUS = 'unrecognized_status'


@dataclass
class DueCustomerRow:
    customer_id: int
    name: str
    mobile: str
    method: str
    package_name: str
    last_payment_amount: Decimal | None
    last_payment_date: date | None
    payment_month: str
    delivered_meals_in_month: int
    wallet_balance: Decimal
    due_amount: Decimal
    payment_status: str


@dataclass
class ManualReviewRow:
    customer_id: int
    name: str
    mobile: str
    block_days: int
    method: str
    package_name: str
    is_free_delivery: bool | None
    last_payment_amount: Decimal | None
    last_payment_date: date | None
    payment_month: str
    payment_status: str
    wallet_balance: Decimal
    review_reason: str


@dataclass
class LongMealBlockCancelResult:
    target_date: date | None = None
    skipped_before_gate: bool = False
    already_completed: bool = False
    cancelled_count: int = 0
    due_count: int = 0
    manual_review_count: int = 0
    email_sent: bool = False
    email_state: str = LongMealBlockCancelRun.EmailState.PENDING
    errors: list[str] = field(default_factory=list)
    due_rows: list[DueCustomerRow] = field(default_factory=list)
    manual_review_rows: list[ManualReviewRow] = field(default_factory=list)

    def as_log_dict(self) -> dict:
        return {
            'target_date': self.target_date.isoformat() if self.target_date else None,
            'skipped_before_gate': self.skipped_before_gate,
            'already_completed': self.already_completed,
            'cancelled_count': self.cancelled_count,
            'due_count': self.due_count,
            'manual_review_count': self.manual_review_count,
            'email_sent': self.email_sent,
            'email_state': self.email_state,
            'errors': len(self.errors),
        }


def compute_gate_datetime(
    *,
    business_date: date,
    dinner_off_time: time,
    tz: ZoneInfo,
) -> datetime:
    """Dinner off truncated to the minute, minus one hour, on business_date."""
    dinner = dinner_off_time.replace(second=0, microsecond=0)
    return datetime.combine(business_date, dinner, tzinfo=tz) - timedelta(hours=1)


def is_at_or_after_gate(
    *,
    now_local: datetime | None = None,
    meal_off_settings=None,
) -> tuple[bool, date, datetime]:
    """
    Return (due, business_today, gate_datetime).

    Gate is dinner_off_time - 1 hour in the meal-off timezone.
    """
    meal_off = meal_off_settings or get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)
    now = now_local or meal_off_business_now(meal_off)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)
    business_date = now.date()
    gate = compute_gate_datetime(
        business_date=business_date,
        dinner_off_time=meal_off.dinner_off_time,
        tz=tz,
    )
    return now >= gate, business_date, gate


def _customer_display_name(customer) -> str:
    user = getattr(customer, 'user', None)
    if user is None:
        return ''
    full = f'{getattr(user, "first_name", "")} {getattr(user, "last_name", "")}'.strip()
    return full or getattr(user, 'email', '') or ''


def _payment_display_date(payment: DeliveryFeePayment, tz: ZoneInfo) -> date | None:
    when = payment.paid_at or payment.created_at
    if when is None:
        return None
    if timezone.is_naive(when):
        when = timezone.make_aware(when, tz)
    return when.astimezone(tz).date()


def _delivered_meals_in_month(customer_id: int, year: int, month: int) -> int:
    month_start = date(year, month, 1)
    last_day = calendar.monthrange(year, month)[1]
    month_end = date(year, month, last_day)
    delivered = OrderDelivery.DeliveryStatus.DELIVERED
    scope = Q(order__customer_id=customer_id) | Q(subscription__customer_id=customer_id)
    return OrderDelivery.objects.filter(
        scope,
        status=delivered,
        service_date__gte=month_start,
        service_date__lte=month_end,
    ).count()


def _latest_non_reversed_payment(customer_id: int) -> DeliveryFeePayment | None:
    return (
        DeliveryFeePayment.objects.filter(customer_id=customer_id)
        .exclude(status=DeliveryFeePayment.Status.REVERSED)
        .order_by('-payment_year', '-payment_month', '-id')
        .first()
    )


def _wallet_balance(customer) -> Decimal:
    wallet = get_or_create_wallet(customer)
    return wallet.balance


def _free_delivery_label(value: bool | None) -> str:
    if value is None:
        return 'unknown'
    return 'yes' if value else 'no'


def _build_manual_review_row(
    customer,
    *,
    block_days: int,
    method: str,
    package_name: str,
    is_free_delivery: bool | None,
    payment: DeliveryFeePayment | None,
    review_reason: str,
    tz: ZoneInfo,
) -> ManualReviewRow:
    payment_month = ''
    last_amount = None
    last_date = None
    payment_status = ''
    if payment is not None:
        last_amount = payment.amount
        last_date = _payment_display_date(payment, tz)
        payment_month = f'{payment.payment_year:04d}-{payment.payment_month:02d}'
        payment_status = payment.status or ''
    return ManualReviewRow(
        customer_id=customer.pk,
        name=_customer_display_name(customer),
        mobile=getattr(customer, 'phone', '') or '',
        block_days=block_days,
        method=method,
        package_name=package_name,
        is_free_delivery=is_free_delivery,
        last_payment_amount=last_amount,
        last_payment_date=last_date,
        payment_month=payment_month,
        payment_status=payment_status,
        wallet_balance=_wallet_balance(customer),
        review_reason=review_reason,
    )


def _record_manual_review(
    result: LongMealBlockCancelResult,
    customer,
    *,
    block_days: int,
    method: str,
    package_name: str,
    is_free_delivery: bool | None,
    payment: DeliveryFeePayment | None,
    review_reason: str,
    tz: ZoneInfo,
    extra_log: str = '',
) -> None:
    row = _build_manual_review_row(
        customer,
        block_days=block_days,
        method=method,
        package_name=package_name,
        is_free_delivery=is_free_delivery,
        payment=payment,
        review_reason=review_reason,
        tz=tz,
    )
    result.manual_review_rows.append(row)
    result.manual_review_count += 1
    if extra_log:
        logger.warning(
            'long_meal_block_cancel manual_review customer_id=%s reason=%s %s',
            customer.pk,
            review_reason,
            extra_log,
        )
    else:
        logger.warning(
            'long_meal_block_cancel manual_review customer_id=%s reason=%s',
            customer.pk,
            review_reason,
        )


def _eligible_subscriptions(target_date: date, max_days: int):
    qs = (
        CustomerSubscription.objects.filter(status=CustomerSubscription.Status.ACTIVE)
        .select_related('customer', 'customer__user', 'meal')
        .filter(
            customer__meal_service_blocked_low_balance=True,
            customer__meal_service_blocked_at__isnull=False,
        )
        .order_by('id')
    )
    eligible = []
    for sub in qs:
        days = _meal_block_days_for_customer(sub.customer, target_date)
        if days is not None and days > max_days:
            eligible.append(sub)
    return eligible


def _claim_or_resume_run(target_date: date) -> LongMealBlockCancelRun | None:
    """
    Return a run row to process, or None when today's pass already completed.
    """
    existing = LongMealBlockCancelRun.objects.filter(target_date=target_date).first()
    if existing is not None:
        if existing.status == LongMealBlockCancelRun.Status.COMPLETED:
            return None
        if existing.status == LongMealBlockCancelRun.Status.RUNNING:
            # Stale lock from a crashed process — resume.
            existing.status = LongMealBlockCancelRun.Status.RUNNING
            existing.save(update_fields=['status', 'updated_at'])
            return existing
        # failed → resume
        existing.status = LongMealBlockCancelRun.Status.RUNNING
        existing.error_text = ''
        existing.save(update_fields=['status', 'error_text', 'updated_at'])
        return existing

    try:
        return LongMealBlockCancelRun.objects.create(
            target_date=target_date,
            status=LongMealBlockCancelRun.Status.RUNNING,
            email_state=LongMealBlockCancelRun.EmailState.PENDING,
        )
    except IntegrityError:
        existing = LongMealBlockCancelRun.objects.filter(target_date=target_date).first()
        if existing is None or existing.status == LongMealBlockCancelRun.Status.COMPLETED:
            return None
        return existing


def _evaluate_and_act(
    subscription: CustomerSubscription,
    *,
    target_date: date,
    max_days: int,
    tz: ZoneInfo,
    result: LongMealBlockCancelResult,
) -> None:
    with transaction.atomic():
        locked = (
            CustomerSubscription.objects.select_for_update()
            .select_related('customer', 'customer__user', 'meal')
            .get(pk=subscription.pk)
        )
        if locked.status != CustomerSubscription.Status.ACTIVE:
            return

        customer = locked.customer
        days = _meal_block_days_for_customer(customer, target_date)
        if days is None or days <= max_days:
            return

        meal = locked.meal
        if meal is None or not hasattr(meal, 'is_free_delivery'):
            _record_manual_review(
                result,
                customer,
                block_days=days,
                method=(locked.delivery_fee_method or '').strip(),
                package_name=locked.meal_name_snapshot or '',
                is_free_delivery=None,
                payment=None,
                review_reason=REVIEW_REASON_MISSING_PACKAGE,
                tz=tz,
            )
            return

        if bool(meal.is_free_delivery):
            cancel_subscription(
                locked,
                today=target_date,
                cancel_source=CustomerSubscription.CancelSource.SYSTEM,
                reason_code=SubscriptionCancellation.ReasonCode.OTHER,
                reason_text=LONG_BLOCK_CANCEL_REASON,
            )
            result.cancelled_count += 1
            return

        package_name = getattr(meal, 'meal_name', '') or locked.meal_name_snapshot
        method = (locked.delivery_fee_method or '').strip()
        if method not in {
            CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
            CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        }:
            _record_manual_review(
                result,
                customer,
                block_days=days,
                method=method,
                package_name=package_name,
                is_free_delivery=False,
                payment=None,
                review_reason=REVIEW_REASON_BLANK_OR_UNKNOWN_METHOD,
                tz=tz,
                extra_log=f'method={method!r}',
            )
            return

        if method == CustomerSubscription.DeliveryFeeMethod.PER_MEAL:
            cancel_subscription(
                locked,
                today=target_date,
                cancel_source=CustomerSubscription.CancelSource.SYSTEM,
                reason_code=SubscriptionCancellation.ReasonCode.OTHER,
                reason_text=LONG_BLOCK_CANCEL_REASON,
            )
            result.cancelled_count += 1
            return

        # monthly
        payment = _latest_non_reversed_payment(customer.pk)
        if payment is None:
            _record_manual_review(
                result,
                customer,
                block_days=days,
                method=method,
                package_name=package_name,
                is_free_delivery=False,
                payment=None,
                review_reason=REVIEW_REASON_MISSING_PAYMENT,
                tz=tz,
            )
            return
        if payment.status == DeliveryFeePayment.Status.SKIPPED:
            _record_manual_review(
                result,
                customer,
                block_days=days,
                method=method,
                package_name=package_name,
                is_free_delivery=False,
                payment=payment,
                review_reason=REVIEW_REASON_SKIPPED_PAYMENT,
                tz=tz,
            )
            return
        if payment.amount is None:
            _record_manual_review(
                result,
                customer,
                block_days=days,
                method=method,
                package_name=package_name,
                is_free_delivery=False,
                payment=payment,
                review_reason=REVIEW_REASON_NULL_AMOUNT,
                tz=tz,
            )
            return

        if payment.status == DeliveryFeePayment.Status.PAID:
            cancel_subscription(
                locked,
                today=target_date,
                cancel_source=CustomerSubscription.CancelSource.SYSTEM,
                reason_code=SubscriptionCancellation.ReasonCode.OTHER,
                reason_text=LONG_BLOCK_CANCEL_REASON,
            )
            result.cancelled_count += 1
            return

        if payment.status in UNPAID_STATUSES:
            row = DueCustomerRow(
                customer_id=customer.pk,
                name=_customer_display_name(customer),
                mobile=getattr(customer, 'phone', '') or '',
                method=method,
                package_name=package_name,
                last_payment_amount=payment.amount,
                last_payment_date=_payment_display_date(payment, tz),
                payment_month=f'{payment.payment_year:04d}-{payment.payment_month:02d}',
                delivered_meals_in_month=_delivered_meals_in_month(
                    customer.pk, payment.payment_year, payment.payment_month
                ),
                wallet_balance=_wallet_balance(customer),
                due_amount=payment.amount,
                payment_status=payment.status,
            )
            result.due_rows.append(row)
            result.due_count += 1
            return

        _record_manual_review(
            result,
            customer,
            block_days=days,
            method=method,
            package_name=package_name,
            is_free_delivery=False,
            payment=payment,
            review_reason=REVIEW_REASON_UNRECOGNIZED_STATUS,
            tz=tz,
            extra_log=f'status={payment.status}',
        )


def _format_due_section_plain(rows: list[DueCustomerRow], total_due: Decimal) -> list[str]:
    lines = [
        'Due (unpaid monthly delivery fee)',
        f'Customers due: {len(rows)}',
        f'Total due: ৳{total_due}',
        '',
    ]
    for row in rows:
        lines.extend(
            [
                f'- {row.name} / {row.mobile}',
                f'  method={row.method} package={row.package_name}',
                f'  last_payment_amount={row.last_payment_amount} '
                f'date={row.last_payment_date} month={row.payment_month}',
                f'  delivered_meals={row.delivered_meals_in_month} '
                f'wallet={row.wallet_balance} due={row.due_amount} status={row.payment_status}',
                '',
            ]
        )
    return lines


def _format_review_section_plain(rows: list[ManualReviewRow]) -> list[str]:
    lines = [
        'Manual review (do not auto-cancel)',
        f'Customers for review: {len(rows)}',
        '',
    ]
    for row in rows:
        lines.extend(
            [
                f'- {row.name} / {row.mobile} (customer_id={row.customer_id})',
                f'  block_days={row.block_days} method={row.method} package={row.package_name}',
                f'  free_delivery={_free_delivery_label(row.is_free_delivery)}',
                f'  last_payment_amount={row.last_payment_amount} '
                f'date={row.last_payment_date} month={row.payment_month} '
                f'status={row.payment_status}',
                f'  wallet={row.wallet_balance} review_reason={row.review_reason}',
                '',
            ]
        )
    return lines


def _format_digest_plain(
    due_rows: list[DueCustomerRow],
    review_rows: list[ManualReviewRow],
    *,
    total_due: Decimal,
) -> str:
    lines = [
        f'{BRAND_NAME} — Long meal-block digest',
        f'Due customers: {len(due_rows)} (total due ৳{total_due})',
        f'Manual review customers: {len(review_rows)}',
        '',
    ]
    if due_rows:
        lines.extend(_format_due_section_plain(due_rows, total_due))
    if review_rows:
        lines.extend(_format_review_section_plain(review_rows))
    return '\n'.join(lines)


def _due_html_table(rows: list[DueCustomerRow]) -> str:
    header = (
        '<tr>'
        '<th>Name</th><th>Mobile</th><th>Method</th><th>Package</th>'
        '<th>Last payment amount</th><th>Last payment date</th><th>Payment month</th>'
        '<th>Delivered meals</th><th>Wallet balance</th><th>Due amount</th><th>Status</th>'
        '</tr>'
    )
    body_rows = []
    for row in rows:
        body_rows.append(
            '<tr>'
            f'<td>{html.escape(row.name)}</td>'
            f'<td>{html.escape(row.mobile)}</td>'
            f'<td>{html.escape(row.method)}</td>'
            f'<td>{html.escape(row.package_name)}</td>'
            f'<td>{html.escape(str(row.last_payment_amount))}</td>'
            f'<td>{html.escape(str(row.last_payment_date or ""))}</td>'
            f'<td>{html.escape(row.payment_month)}</td>'
            f'<td>{row.delivered_meals_in_month}</td>'
            f'<td>{html.escape(str(row.wallet_balance))}</td>'
            f'<td>{html.escape(str(row.due_amount))}</td>'
            f'<td>{html.escape(row.payment_status)}</td>'
            '</tr>'
        )
    return (
        f'<table border="1" cellpadding="6" cellspacing="0" '
        f'style="border-collapse:collapse;width:100%;font-size:13px;">'
        f'<thead>{header}</thead><tbody>{"".join(body_rows)}</tbody></table>'
    )


def _review_html_table(rows: list[ManualReviewRow]) -> str:
    header = (
        '<tr>'
        '<th>Customer ID</th><th>Name</th><th>Mobile</th><th>Block days</th>'
        '<th>Method</th><th>Package</th><th>Free delivery</th>'
        '<th>Last payment amount</th><th>Last payment date</th><th>Payment month</th>'
        '<th>Payment status</th><th>Wallet balance</th><th>Review reason</th>'
        '</tr>'
    )
    body_rows = []
    for row in rows:
        body_rows.append(
            '<tr>'
            f'<td>{row.customer_id}</td>'
            f'<td>{html.escape(row.name)}</td>'
            f'<td>{html.escape(row.mobile)}</td>'
            f'<td>{row.block_days}</td>'
            f'<td>{html.escape(row.method)}</td>'
            f'<td>{html.escape(row.package_name)}</td>'
            f'<td>{html.escape(_free_delivery_label(row.is_free_delivery))}</td>'
            f'<td>{html.escape(str(row.last_payment_amount if row.last_payment_amount is not None else ""))}</td>'
            f'<td>{html.escape(str(row.last_payment_date or ""))}</td>'
            f'<td>{html.escape(row.payment_month)}</td>'
            f'<td>{html.escape(row.payment_status)}</td>'
            f'<td>{html.escape(str(row.wallet_balance))}</td>'
            f'<td>{html.escape(row.review_reason)}</td>'
            '</tr>'
        )
    return (
        f'<table border="1" cellpadding="6" cellspacing="0" '
        f'style="border-collapse:collapse;width:100%;font-size:13px;">'
        f'<thead>{header}</thead><tbody>{"".join(body_rows)}</tbody></table>'
    )


def _format_digest_html(
    due_rows: list[DueCustomerRow],
    review_rows: list[ManualReviewRow],
    *,
    total_due: Decimal,
) -> str:
    sections: list[str] = [
        f'<p>Due customers: <strong>{len(due_rows)}</strong> '
        f'(total due <strong>৳{html.escape(str(total_due))}</strong>)<br/>'
        f'Manual review customers: <strong>{len(review_rows)}</strong></p>'
        f'<p style="font-size:12px;color:#555;">Manual review rows are not auto-cancelled; '
        f'ops must decide unsubscribe or fix fee data.</p>'
    ]
    if due_rows:
        sections.append('<h3 style="margin-top:20px;">Due</h3>')
        sections.append(_due_html_table(due_rows))
    if review_rows:
        sections.append('<h3 style="margin-top:20px;">Manual review</h3>')
        sections.append(_review_html_table(review_rows))
    return (
        f'<div style="font-family:Arial,sans-serif;color:{BRAND_DEEP_INK};'
        f'background:{BRAND_WARM_WHITE};padding:16px;">'
        f'<h2 style="color:{BRAND_DEEP_INK};border-bottom:3px solid {BRAND_YELLOW};'
        f'padding-bottom:8px;">{BRAND_NAME} — Long meal-block digest</h2>'
        f'{"".join(sections)}'
        '</div>'
    )


def send_admin_digest_email(
    due_rows: list[DueCustomerRow],
    review_rows: list[ManualReviewRow],
    *,
    target_date: date,
) -> bool:
    if not due_rows and not review_rows:
        return False
    recipients = resolve_funding_admin_emails()
    if not recipients:
        logger.warning(
            'No admin recipients for long meal-block digest email; leaving run failed.'
        )
        return False
    total_due = sum((r.due_amount for r in due_rows), Decimal('0.00'))
    subject = (
        f'[BeFood] Long meal-block digest '
        f'({target_date.isoformat()}, due={len(due_rows)}, review={len(review_rows)})'
    )
    message = EmailMultiAlternatives(
        subject,
        _format_digest_plain(due_rows, review_rows, total_due=total_due),
        settings.DEFAULT_FROM_EMAIL,
        recipients,
    )
    message.attach_alternative(
        _format_digest_html(due_rows, review_rows, total_due=total_due),
        'text/html',
    )
    message.send(fail_silently=False)
    return True


def send_due_admin_email(rows: list[DueCustomerRow], *, target_date: date) -> bool:
    """Backward-compatible wrapper; prefer send_admin_digest_email."""
    return send_admin_digest_email(rows, [], target_date=target_date)


def run_long_meal_block_cancel_pass(
    *,
    now_local: datetime | None = None,
    force: bool = False,
) -> LongMealBlockCancelResult:
    """
    Self-gated daily pass: cancel over-long low-balance blocks after fee checks.

    When force=True, skip the dinner-off gate (tests / manual ops).
    """
    result = LongMealBlockCancelResult()
    meal_off = get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)

    if force:
        now = now_local or meal_off_business_now(meal_off)
        if now.tzinfo is None:
            now = now.replace(tzinfo=tz)
        else:
            now = now.astimezone(tz)
        due = True
        business_date = now.date()
    else:
        due, business_date, _gate = is_at_or_after_gate(
            now_local=now_local,
            meal_off_settings=meal_off,
        )

    result.target_date = business_date
    if not due:
        result.skipped_before_gate = True
        return result

    run = _claim_or_resume_run(business_date)
    if run is None:
        result.already_completed = True
        existing = LongMealBlockCancelRun.objects.filter(target_date=business_date).first()
        if existing is not None:
            result.cancelled_count = existing.cancelled_count
            result.due_count = existing.due_count
            result.manual_review_count = existing.manual_review_count
            result.email_state = existing.email_state
            # This invocation did not send; email_state still reflects the ledger.
            result.email_sent = False
        return result

    wallet_settings = OrderWalletSettings.load()
    max_days = int(wallet_settings.max_meal_block_days)

    # Resume: do not re-cancel already-cancelled; rebuild due/review when email not sent.
    need_email = run.email_state != LongMealBlockCancelRun.EmailState.SENT

    eligible = _eligible_subscriptions(business_date, max_days)
    for sub in eligible:
        try:
            _evaluate_and_act(
                sub,
                target_date=business_date,
                max_days=max_days,
                tz=tz,
                result=result,
            )
        except Exception as exc:  # noqa: BLE001 — one failure must not stop the loop
            msg = f'customer_id={sub.customer_id} subscription_id={sub.pk}: {exc}'
            result.errors.append(msg)
            logger.exception('long_meal_block_cancel customer failed: %s', msg)

    needs_digest = bool(result.due_rows or result.manual_review_rows)
    email_sent = False
    email_state = run.email_state
    if not need_email:
        email_state = LongMealBlockCancelRun.EmailState.SENT
        result.email_sent = False
    elif not needs_digest:
        email_state = LongMealBlockCancelRun.EmailState.NOT_REQUIRED
    else:
        try:
            email_sent = send_admin_digest_email(
                result.due_rows,
                result.manual_review_rows,
                target_date=business_date,
            )
            if email_sent:
                email_state = LongMealBlockCancelRun.EmailState.SENT
            else:
                # No recipients — leave failed so ops can retry.
                email_state = LongMealBlockCancelRun.EmailState.PENDING
                result.errors.append('No admin recipients for digest email.')
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f'email_failed: {exc}')
            logger.exception('long_meal_block_cancel email failed')
            email_state = LongMealBlockCancelRun.EmailState.PENDING

    result.email_sent = email_sent
    result.email_state = email_state

    # Merge counts with prior partial run (resume).
    run.cancelled_count = (run.cancelled_count or 0) + result.cancelled_count
    # Due/review reflect this evaluation pass when rebuilding the digest.
    if need_email:
        run.due_count = result.due_count
        run.manual_review_count = result.manual_review_count
    run.email_state = email_state

    if result.errors and email_state == LongMealBlockCancelRun.EmailState.PENDING and needs_digest:
        run.status = LongMealBlockCancelRun.Status.FAILED
        run.error_text = '\n'.join(result.errors)[:4000]
        run.finished_at = None
    elif result.errors and not needs_digest and email_state != LongMealBlockCancelRun.EmailState.SENT:
        # Customer-level errors only — still complete if email not required / sent.
        run.status = LongMealBlockCancelRun.Status.COMPLETED
        run.error_text = '\n'.join(result.errors)[:4000]
        run.finished_at = timezone.now()
    else:
        run.status = LongMealBlockCancelRun.Status.COMPLETED
        run.error_text = '\n'.join(result.errors)[:4000] if result.errors else ''
        run.finished_at = timezone.now()
        if email_state == LongMealBlockCancelRun.EmailState.PENDING and needs_digest:
            run.status = LongMealBlockCancelRun.Status.FAILED
            run.finished_at = None

    run.save(
        update_fields=[
            'cancelled_count',
            'due_count',
            'manual_review_count',
            'email_state',
            'status',
            'error_text',
            'finished_at',
            'updated_at',
        ]
    )

    # Expose cumulative cancelled count for callers.
    result.cancelled_count = run.cancelled_count
    result.due_count = run.due_count
    result.manual_review_count = run.manual_review_count
    return result
