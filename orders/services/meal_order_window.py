"""Shared Test/Guest Meal order-window eligibility (closed-at-or-after deadlines).

Subscription meal-off continues to use ``is_past_meal_cutoff`` (strict ``now > deadline``).
Test Meal and Guest Meal order + cancel use ``is_order_window_closed`` (``now >= deadline``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Iterable
from zoneinfo import ZoneInfo

from meals.services.slot_pricing import resolve_published_slot_for_delivery
from orders.models import MealOffSettings, OrderDelivery
from orders.services.meal_off import (
    get_meal_off_settings,
    meal_off_business_now,
    meal_off_deadline,
)

PERIODS = (
    OrderDelivery.MealPeriod.LUNCH,
    OrderDelivery.MealPeriod.DINNER,
)

REASON_DEADLINE_PASSED = 'DEADLINE_PASSED'
REASON_UNPUBLISHED = 'UNPUBLISHED'
REASON_PAST_DATE = 'PAST_DATE'
REASON_PERIOD_NOT_ALLOWED = 'PERIOD_NOT_ALLOWED'
REASON_OPEN = 'OPEN'

_MESSAGES = {
    REASON_DEADLINE_PASSED: {
        'en': 'Ordering deadline for this meal period has passed.',
        'bn': 'এই মিল পিরিয়ডের অর্ডার ডেডলাইন শেষ হয়ে গেছে।',
    },
    REASON_UNPUBLISHED: {
        'en': 'No published menu is available for this meal period.',
        'bn': 'এই মিল পিরিয়ডের জন্য প্রকাশিত মেনু নেই।',
    },
    REASON_PAST_DATE: {
        'en': 'Past service dates are not orderable.',
        'bn': 'অতীতের তারিখে অর্ডার করা যায় না।',
    },
    REASON_PERIOD_NOT_ALLOWED: {
        'en': 'This meal period is not available for your plan.',
        'bn': 'আপনার প্ল্যানে এই মিল পিরিয়ড নেই।',
    },
    REASON_OPEN: {
        'en': 'This meal period is open for ordering.',
        'bn': 'এই মিল পিরিয়ডে অর্ডার করা যায়।',
    },
}


PublishedChecker = Callable[[date, str], bool]


def _normalize_business_now(
    now: datetime | None,
    settings_obj: MealOffSettings,
) -> datetime:
    now_local = now or meal_off_business_now(settings_obj)
    if now_local.tzinfo is None:
        return now_local.replace(tzinfo=ZoneInfo(settings_obj.timezone))
    return now_local.astimezone(ZoneInfo(settings_obj.timezone))


def is_order_window_closed(
    service_date: date,
    meal_period: str,
    *,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
) -> bool:
    """True when business time is at or after the Meal OFF deadline (Test/Guest)."""
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = _normalize_business_now(now, settings_obj)
    deadline = meal_off_deadline(service_date, meal_period, settings_obj)
    return now_local >= deadline


def default_published_checker(meal_id: int | None) -> PublishedChecker:
    """Return a published-slot checker; if meal_id is None, treat all as published."""

    def _check(service_date: date, meal_period: str) -> bool:
        if meal_id is None:
            return True
        slot = resolve_published_slot_for_delivery(
            meal_id=meal_id,
            service_date=service_date,
            meal_period=meal_period,
        )
        return slot is not None and slot.final_meal_price_snapshot is not None

    return _check


@dataclass(frozen=True)
class PeriodWindow:
    period: str
    is_open: bool
    deadline_at: datetime
    reason_code: str
    message_en: str
    message_bn: str

    def to_dict(self) -> dict:
        return {
            'period': self.period,
            'is_open': self.is_open,
            'deadline_at': self.deadline_at.isoformat(),
            'reason_code': self.reason_code,
            'message_en': self.message_en,
            'message_bn': self.message_bn,
        }


@dataclass(frozen=True)
class OrderWindowEligibility:
    timezone: str
    business_date: date
    default_service_date: date | None
    default_meal_period: str | None
    periods: list[PeriodWindow]
    is_empty: bool
    empty_reason_code: str | None
    empty_message_en: str | None
    empty_message_bn: str | None
    # Date that ``periods`` describe; flags never apply to any other date.
    service_date: date | None = None

    def to_dict(self) -> dict:
        return {
            'timezone': self.timezone,
            'business_date': self.business_date.isoformat(),
            'default_service_date': (
                self.default_service_date.isoformat() if self.default_service_date else None
            ),
            'default_meal_period': self.default_meal_period,
            'service_date': self.service_date.isoformat() if self.service_date else None,
            'periods': [p.to_dict() for p in self.periods],
            'is_empty': self.is_empty,
            'empty_reason_code': self.empty_reason_code,
            'empty_message_en': self.empty_message_en,
            'empty_message_bn': self.empty_message_bn,
        }


def _messages(reason_code: str) -> tuple[str, str]:
    entry = _MESSAGES.get(reason_code, _MESSAGES[REASON_DEADLINE_PASSED])
    return entry['en'], entry['bn']


def evaluate_period_window(
    service_date: date,
    meal_period: str,
    *,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
    is_published: PublishedChecker | None = None,
    allowed_periods: Iterable[str] | None = None,
) -> PeriodWindow:
    """Evaluate a single service_date + period for Test/Guest ordering."""
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = _normalize_business_now(now, settings_obj)
    deadline = meal_off_deadline(service_date, meal_period, settings_obj)
    business_day = now_local.date()

    if allowed_periods is not None and meal_period not in set(allowed_periods):
        en, bn = _messages(REASON_PERIOD_NOT_ALLOWED)
        return PeriodWindow(
            period=meal_period,
            is_open=False,
            deadline_at=deadline,
            reason_code=REASON_PERIOD_NOT_ALLOWED,
            message_en=en,
            message_bn=bn,
        )

    if service_date < business_day:
        en, bn = _messages(REASON_PAST_DATE)
        return PeriodWindow(
            period=meal_period,
            is_open=False,
            deadline_at=deadline,
            reason_code=REASON_PAST_DATE,
            message_en=en,
            message_bn=bn,
        )

    checker = is_published or (lambda _d, _p: True)
    if not checker(service_date, meal_period):
        en, bn = _messages(REASON_UNPUBLISHED)
        return PeriodWindow(
            period=meal_period,
            is_open=False,
            deadline_at=deadline,
            reason_code=REASON_UNPUBLISHED,
            message_en=en,
            message_bn=bn,
        )

    if is_order_window_closed(
        service_date,
        meal_period,
        now=now_local,
        settings_obj=settings_obj,
    ):
        en, bn = _messages(REASON_DEADLINE_PASSED)
        return PeriodWindow(
            period=meal_period,
            is_open=False,
            deadline_at=deadline,
            reason_code=REASON_DEADLINE_PASSED,
            message_en=en,
            message_bn=bn,
        )

    en, bn = _messages(REASON_OPEN)
    return PeriodWindow(
        period=meal_period,
        is_open=True,
        deadline_at=deadline,
        reason_code=REASON_OPEN,
        message_en=en,
        message_bn=bn,
    )


def build_order_window_eligibility(
    *,
    meal_id: int | None = None,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
    is_published: PublishedChecker | None = None,
    allowed_periods: Iterable[str] | None = None,
    look_ahead_days: int = 14,
    service_date: date | None = None,
) -> OrderWindowEligibility:
    """
    Build default date/period + period rows for the requested (or default) service date.

    When ``service_date`` is omitted, periods describe the chosen default date.
    When provided, periods describe that date (still computing defaults for hints).
    """
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = _normalize_business_now(now, settings_obj)
    business_day = now_local.date()
    checker = is_published or default_published_checker(meal_id)
    allowed = list(allowed_periods) if allowed_periods is not None else list(PERIODS)

    default_date: date | None = None
    default_period: str | None = None

    for offset in range(0, max(look_ahead_days, 1) + 1):
        candidate = business_day + timedelta(days=offset)
        for period in PERIODS:
            if period not in allowed:
                continue
            window = evaluate_period_window(
                candidate,
                period,
                now=now_local,
                settings_obj=settings_obj,
                is_published=checker,
                allowed_periods=allowed,
            )
            if window.is_open:
                default_date = candidate
                default_period = period
                break
        if default_date is not None:
            break

    display_date = service_date if service_date is not None else default_date
    periods: list[PeriodWindow] = []
    if display_date is not None:
        for period in PERIODS:
            periods.append(
                evaluate_period_window(
                    display_date,
                    period,
                    now=now_local,
                    settings_obj=settings_obj,
                    is_published=checker,
                    allowed_periods=allowed,
                )
            )

    is_empty = default_date is None
    empty_code = None
    empty_en = None
    empty_bn = None
    if is_empty:
        empty_code = 'NO_ORDERABLE_WINDOW'
        empty_en = 'No orderable meal date is available right now.'
        empty_bn = 'এখন অর্ডারযোগ্য কোনো মিল তারিখ নেই।'

    return OrderWindowEligibility(
        timezone=settings_obj.timezone,
        business_date=business_day,
        default_service_date=default_date,
        default_meal_period=default_period,
        periods=periods,
        is_empty=is_empty,
        empty_reason_code=empty_code,
        empty_message_en=empty_en,
        empty_message_bn=empty_bn,
        service_date=display_date,
    )


def assert_order_window_open(
    service_date: date,
    meal_period: str,
    *,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
    is_published: PublishedChecker | None = None,
    allowed_periods: Iterable[str] | None = None,
) -> PeriodWindow:
    """Return the open period window or raise ValueError with reason_code."""
    window = evaluate_period_window(
        service_date,
        meal_period,
        now=now,
        settings_obj=settings_obj,
        is_published=is_published,
        allowed_periods=allowed_periods,
    )
    if not window.is_open:
        raise ValueError(window.reason_code)
    return window
