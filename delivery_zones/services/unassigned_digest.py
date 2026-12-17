"""Admin digest for customers missing delivery sub-location (meal-off gated)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone as dt_timezone
from html import escape
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError
from django.db.models import Count, Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from delivery_zones.models import UnassignedDeliveryDigestRun
from orders.models import CustomerSubscription, OrderDelivery, TestMealOrder
from orders.services.meal_off import (
    get_meal_off_settings,
    meal_off_business_now,
    meal_off_deadline,
)
from orders.services.test_meal import QUOTA_STATUSES, lifetime_quota_limit
from orders.services.wallet_balance_thresholds import customer_display_name, customer_phone
from user_management.models import CustomerProfile
from user_management.services.email_branding import (
    BRAND_DEEP_INK,
    BRAND_NAME,
    BRAND_WARM_WHITE,
    BRAND_YELLOW,
)
from wallet.services.funding_notifications import resolve_funding_admin_emails

logger = logging.getLogger(__name__)

PLACEHOLDER = 'N/A'
VALID_SLOTS = frozenset({'evening', 'night'})  # deprecated; accepted for callers
VALID_MEAL_PERIODS = frozenset(
    {
        OrderDelivery.MealPeriod.LUNCH,
        OrderDelivery.MealPeriod.DINNER,
    }
)
DIGEST_AFTER_CUTOFF_MINUTES = 5
USER_TYPE_ACTIVE_SUBSCRIBER = 'Active Subscriber'
USER_TYPE_TEST_MEAL = 'Test Meal'
STATUS_UNASSIGNED = 'Unassigned'
STATUS_ASSIGNED = 'Assigned'
ASSIGNMENT_TAB_QUERY = 'tab=delivery'


@dataclass
class UnassignedDigestRow:
    customer_id: int
    public_id: str
    name: str
    phone: str
    email: str
    user_type: str
    meal_period: str
    zone_status: str
    sub_location_status: str
    deep_link: str
    sort_key: datetime | None = None


@dataclass
class UnassignedDigestRunResult:
    dry_run: bool = False
    service_date: date | None = None
    meal_period: str | None = None
    slot: str | None = None  # deprecated log label
    skipped_before_gate: bool = False
    already_completed: bool = False
    candidate_count: int = 0
    email_sent: bool = False
    errors: int = 0
    rows: list[UnassignedDigestRow] = field(default_factory=list)

    def as_log_dict(self) -> dict:
        return {
            'dry_run': self.dry_run,
            'service_date': self.service_date.isoformat() if self.service_date else None,
            'meal_period': self.meal_period,
            'slot': self.slot,
            'skipped_before_gate': self.skipped_before_gate,
            'already_completed': self.already_completed,
            'candidate_count': self.candidate_count,
            'email_sent': self.email_sent,
            'errors': self.errors,
        }


def business_today() -> date:
    return meal_off_business_now(get_meal_off_settings()).date()


def compute_digest_gate_datetime(
    *,
    service_date: date,
    meal_period: str,
    meal_off_settings=None,
) -> datetime:
    """Meal-off deadline for the period plus DIGEST_AFTER_CUTOFF_MINUTES."""
    deadline = meal_off_deadline(service_date, meal_period, meal_off_settings)
    truncated = deadline.replace(second=0, microsecond=0)
    return truncated + timedelta(minutes=DIGEST_AFTER_CUTOFF_MINUTES)


def is_at_or_after_digest_gate(
    *,
    meal_period: str,
    service_date: date | None = None,
    now_local: datetime | None = None,
    meal_off_settings=None,
) -> tuple[bool, date, datetime]:
    """
    Return (due, service_date, gate_datetime).

    Gate is meal_off_deadline(service_date, meal_period) + 5 minutes.
    """
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    meal_off = meal_off_settings or get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)
    now = now_local or meal_off_business_now(meal_off)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)

    target_date = service_date or now.date()
    gate = compute_digest_gate_datetime(
        service_date=target_date,
        meal_period=meal_period,
        meal_off_settings=meal_off,
    )
    return now >= gate, target_date, gate


def customer_assignment_deep_link(customer: CustomerProfile) -> str:
    """Absolute Admin Customer 360 assignment deep link (navigation only, not auth)."""
    base = getattr(settings, 'FRONTEND_URL', '').rstrip('/')
    return f'{base}/admin/customers/{customer.public_id}?{ASSIGNMENT_TAB_QUERY}'


def format_subscription_time(created_at) -> str:
    """Render a timestamp in MealOffSettings / Asia/Dhaka timezone."""
    if created_at is None:
        return PLACEHOLDER
    meal_off = get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)
    aware = created_at
    if timezone.is_naive(aware):
        aware = timezone.make_aware(aware, timezone.get_current_timezone())
    local = aware.astimezone(tz)
    return local.isoformat(timespec='seconds')


def customer_email(customer) -> str:
    email = (getattr(customer.user, 'email', None) or '').strip()
    return email or PLACEHOLDER


def unassigned_active_subscriptions_queryset() -> QuerySet[CustomerSubscription]:
    """Category A: active subscriptions with null delivery_sub_location."""
    return (
        CustomerSubscription.objects.filter(
            status=CustomerSubscription.Status.ACTIVE,
            customer__delivery_sub_location__isnull=True,
        )
        .select_related('customer', 'customer__user')
        .order_by('created_at', 'id')
    )


def _assignment_status_labels(customer: CustomerProfile) -> tuple[str, str]:
    """Return (zone_status, sub_location_status) display labels."""
    if customer.delivery_sub_location_id is not None:
        return STATUS_ASSIGNED, STATUS_ASSIGNED
    return STATUS_UNASSIGNED, STATUS_UNASSIGNED


def _category_b_customer_queryset() -> QuerySet[CustomerProfile]:
    """
    Category B: unassigned customers with quota-counting Test Meal history
    or current Test Meal eligibility (no active sub + remaining quota > 0).
    """
    limit = lifetime_quota_limit()
    active_sub = CustomerSubscription.objects.filter(
        customer_id=OuterRef('pk'),
        status=CustomerSubscription.Status.ACTIVE,
    )
    return (
        CustomerProfile.objects.filter(delivery_sub_location__isnull=True)
        .annotate(
            quota_used=Count(
                'test_meal_orders',
                filter=Q(test_meal_orders__order_status__in=QUOTA_STATUSES),
            ),
            has_active_sub=Exists(active_sub),
        )
        .filter(Q(quota_used__gt=0) | (Q(has_active_sub=False) & Q(quota_used__lt=limit)))
        .select_related('user')
        .order_by('id')
    )


def build_unassigned_digest_rows(
    *,
    meal_period: str,
    queryset: QuerySet[CustomerSubscription] | None = None,
) -> list[UnassignedDigestRow]:
    """
    Build deduped digest rows for Category A + Category B.

    Preference: Active Subscriber when a customer qualifies under both.
    """
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    by_customer: dict[int, UnassignedDigestRow] = {}

    sub_qs = (
        queryset
        if queryset is not None
        else unassigned_active_subscriptions_queryset()
    )
    for subscription in sub_qs.iterator(chunk_size=200):
        customer = subscription.customer
        zone_status, sub_status = _assignment_status_labels(customer)
        by_customer[customer.pk] = UnassignedDigestRow(
            customer_id=customer.pk,
            public_id=str(customer.public_id),
            name=customer_display_name(customer),
            phone=customer_phone(customer),
            email=customer_email(customer),
            user_type=USER_TYPE_ACTIVE_SUBSCRIBER,
            meal_period=meal_period,
            zone_status=zone_status,
            sub_location_status=sub_status,
            deep_link=customer_assignment_deep_link(customer),
            sort_key=subscription.created_at,
        )

    for customer in _category_b_customer_queryset().iterator(chunk_size=200):
        if customer.pk in by_customer:
            continue
        zone_status, sub_status = _assignment_status_labels(customer)
        latest_order = (
            TestMealOrder.objects.filter(
                customer_id=customer.pk,
                order_status__in=QUOTA_STATUSES,
            )
            .order_by('-created_at', '-id')
            .only('created_at')
            .first()
        )
        sort_key = (
            latest_order.created_at
            if latest_order is not None
            else getattr(customer, 'created_at', None)
        )
        by_customer[customer.pk] = UnassignedDigestRow(
            customer_id=customer.pk,
            public_id=str(customer.public_id),
            name=customer_display_name(customer),
            phone=customer_phone(customer),
            email=customer_email(customer),
            user_type=USER_TYPE_TEST_MEAL,
            meal_period=meal_period,
            zone_status=zone_status,
            sub_location_status=sub_status,
            deep_link=customer_assignment_deep_link(customer),
            sort_key=sort_key,
        )

    rows = list(by_customer.values())
    rows.sort(
        key=lambda row: (
            row.sort_key or datetime.min.replace(tzinfo=dt_timezone.utc),
            row.customer_id,
        )
    )
    return rows


def _claim_or_resume_run(
    service_date: date,
    meal_period: str,
) -> UnassignedDeliveryDigestRun | None:
    """Return a run row to process, or None when this pass already completed."""
    existing = UnassignedDeliveryDigestRun.objects.filter(
        service_date=service_date,
        meal_period=meal_period,
    ).first()
    if existing is not None:
        if existing.status == UnassignedDeliveryDigestRun.Status.COMPLETED:
            return None
        existing.status = UnassignedDeliveryDigestRun.Status.RUNNING
        existing.error_text = ''
        existing.save(update_fields=['status', 'error_text', 'updated_at'])
        return existing

    try:
        return UnassignedDeliveryDigestRun.objects.create(
            service_date=service_date,
            meal_period=meal_period,
            status=UnassignedDeliveryDigestRun.Status.RUNNING,
        )
    except IntegrityError:
        existing = UnassignedDeliveryDigestRun.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
        ).first()
        if existing is None or existing.status == UnassignedDeliveryDigestRun.Status.COMPLETED:
            return None
        return existing


def _complete_run(
    run: UnassignedDeliveryDigestRun,
    *,
    candidate_count: int,
    email_sent: bool,
    error_text: str = '',
    status: str = UnassignedDeliveryDigestRun.Status.COMPLETED,
) -> None:
    run.status = status
    run.candidate_count = candidate_count
    run.email_sent = email_sent
    run.error_text = error_text
    run.finished_at = timezone.now()
    run.save(
        update_fields=[
            'status',
            'candidate_count',
            'email_sent',
            'error_text',
            'finished_at',
            'updated_at',
        ]
    )


def _format_admin_plain(rows: list[UnassignedDigestRow], meal_period: str) -> str:
    lines = [
        f'Unassigned delivery digest — {meal_period}',
        f'Total: {len(rows)}',
        '',
        'Name | User Type | Meal Period | Zone | Sub-location | Phone | Email | Deep Link',
        '-' * 88,
    ]
    for row in rows:
        lines.append(
            f'{row.name} | {row.user_type} | {row.meal_period} | '
            f'{row.zone_status} | {row.sub_location_status} | '
            f'{row.phone} | {row.email} | {row.deep_link}'
        )
        lines.append('')
        lines.append(f'Name: {row.name}')
        lines.append(f'Deep Link: {row.deep_link}')
        lines.append(f'User Type: {row.user_type}')
        lines.append(f'Meal Period: {row.meal_period}')
        lines.append(f'Zone Status: {row.zone_status}')
        lines.append(f'Sub-location Status: {row.sub_location_status}')
        lines.append(f'Phone: {row.phone}')
        lines.append(f'Email: {row.email}')
        lines.append('-' * 32)
    return '\n'.join(lines)


def _format_admin_html(rows: list[UnassignedDigestRow], meal_period: str) -> str:
    rows_html = []
    for row in rows:
        name_cell = (
            f'<a href="{escape(row.deep_link, quote=True)}">'
            f'{escape(row.name)}</a>'
        )
        rows_html.append(
            '<tr>'
            f'<td style="border:1px solid #ccc;padding:8px;">{name_cell}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.user_type)}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.meal_period)}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.zone_status)}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.sub_location_status)}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.phone)}</td>'
            f'<td style="border:1px solid #ccc;padding:8px;">{escape(row.email)}</td>'
            '</tr>'
        )
    body = (
        f'<p>Unassigned delivery digest — {escape(meal_period)} '
        f'({len(rows)} customers).</p>'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        'style="border-collapse:collapse;width:100%;font-size:13px;">'
        '<thead><tr>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Name</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">User Type</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Meal Period</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Zone</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Sub-location</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Phone</th>'
        '<th style="border:1px solid #ccc;padding:8px;background:#f5f5f5;text-align:left;">Email</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
    )
    return (
        f'<div style="font-family:Arial,sans-serif;color:{BRAND_DEEP_INK};'
        f'background:{BRAND_WARM_WHITE};padding:16px;">'
        f'<h2 style="color:{BRAND_DEEP_INK};border-bottom:3px solid {BRAND_YELLOW};'
        f'padding-bottom:8px;">{BRAND_NAME} — Unassigned Delivery Digest</h2>'
        f'{body}'
        '</div>'
    )


def notify_admins_unassigned_delivery_digest(
    *,
    rows: list[UnassignedDigestRow],
    meal_period: str,
    dry_run: bool = False,
) -> bool:
    """
    Email verified admins the unassigned-delivery digest.

    Empty candidate lists skip send (no inbox heartbeat). Dry-run skips send.
    Returns True when an email was sent.
    """
    if dry_run:
        logger.info(
            'Dry-run: skipping unassigned delivery digest email '
            'meal_period=%s candidate_count=%s',
            meal_period,
            len(rows),
        )
        return False

    if not rows:
        logger.info(
            'Skipping unassigned delivery digest email meal_period=%s '
            'candidate_count=0 (none pending)',
            meal_period,
        )
        return False

    recipients = resolve_funding_admin_emails()
    if not recipients:
        logger.warning('No admin recipients for unassigned delivery digest; skipping.')
        return False

    count = len(rows)
    subject = f'[BeFood] Unassigned delivery subscribers — {meal_period} ({count})'
    text_body = _format_admin_plain(rows, meal_period)
    html_body = _format_admin_html(rows, meal_period)
    message = EmailMultiAlternatives(
        subject,
        text_body,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
    )
    message.attach_alternative(html_body, 'text/html')
    message.send(fail_silently=False)
    return True


def run_unassigned_delivery_digest(
    *,
    meal_period: str,
    service_date: date | None = None,
    dry_run: bool = False,
    force: bool = False,
    now_local: datetime | None = None,
    slot: str | None = None,
) -> UnassignedDigestRunResult:
    """
    Gate → claim → build candidates → empty-skip or send → complete ledger.

    Lunch and dinner are independent. Dry-run neither sends nor completes ledger.
    """
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    normalized_slot = (slot or '').strip().lower() or None
    if normalized_slot is not None and normalized_slot not in VALID_SLOTS:
        logger.warning('Unknown digest slot=%s; continuing without slot label', slot)
        normalized_slot = None

    result = UnassignedDigestRunResult(
        dry_run=dry_run,
        meal_period=meal_period,
        slot=normalized_slot,
    )

    meal_off = get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)

    if force:
        now = now_local or meal_off_business_now(meal_off)
        if now.tzinfo is None:
            now = now.replace(tzinfo=tz)
        else:
            now = now.astimezone(tz)
        target_date = service_date or now.date()
        due = True
    else:
        due, target_date, _gate = is_at_or_after_digest_gate(
            meal_period=meal_period,
            service_date=service_date,
            now_local=now_local,
            meal_off_settings=meal_off,
        )

    result.service_date = target_date
    if not due:
        result.skipped_before_gate = True
        logger.info('Unassigned digest before gate: %s', result.as_log_dict())
        return result

    run = None
    if not dry_run:
        run = _claim_or_resume_run(target_date, meal_period)
        if run is None:
            result.already_completed = True
            existing = UnassignedDeliveryDigestRun.objects.filter(
                service_date=target_date,
                meal_period=meal_period,
            ).first()
            if existing is not None:
                result.candidate_count = existing.candidate_count
                result.email_sent = existing.email_sent
            logger.info('Unassigned digest already completed: %s', result.as_log_dict())
            return result

    try:
        result.rows = build_unassigned_digest_rows(meal_period=meal_period)
        result.candidate_count = len(result.rows)
    except Exception:
        result.errors += 1
        logger.exception('Unassigned delivery digest query failed')
        if run is not None:
            _complete_run(
                run,
                candidate_count=0,
                email_sent=False,
                error_text='query_failed',
                status=UnassignedDeliveryDigestRun.Status.FAILED,
            )
        return result

    if dry_run:
        logger.info('Unassigned digest dry-run: %s', result.as_log_dict())
        return result

    assert run is not None
    try:
        result.email_sent = notify_admins_unassigned_delivery_digest(
            rows=result.rows,
            meal_period=meal_period,
            dry_run=False,
        )
        _complete_run(
            run,
            candidate_count=result.candidate_count,
            email_sent=result.email_sent,
        )
    except Exception as exc:
        result.errors += 1
        logger.exception('Unassigned delivery digest email failed')
        _complete_run(
            run,
            candidate_count=result.candidate_count,
            email_sent=False,
            error_text=str(exc),
            status=UnassignedDeliveryDigestRun.Status.FAILED,
        )

    logger.info('Unassigned digest finished: %s', result.as_log_dict())
    return result


def run_unassigned_delivery_digest_all_periods(
    *,
    service_date: date | None = None,
    dry_run: bool = False,
    force: bool = False,
    now_local: datetime | None = None,
    slot: str | None = None,
) -> list[UnassignedDigestRunResult]:
    """Run lunch then dinner passes (independent gates and ledgers)."""
    results = []
    for period in (
        OrderDelivery.MealPeriod.LUNCH,
        OrderDelivery.MealPeriod.DINNER,
    ):
        results.append(
            run_unassigned_delivery_digest(
                meal_period=period,
                service_date=service_date,
                dry_run=dry_run,
                force=force,
                now_local=now_local,
                slot=slot,
            )
        )
    return results
