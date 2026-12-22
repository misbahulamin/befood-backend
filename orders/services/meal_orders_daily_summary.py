"""Lightweight ops daily order-count summary for Test Meal + Guest Meal badges."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from orders.models import GuestMealOrder, MealOffSettings, OrderDelivery, TestMealOrder
from orders.services.meal_off import (
    get_current_delivery_period,
    get_meal_off_settings,
    meal_off_business_now,
    meal_off_deadline,
)


def resolve_ops_meal_period_for_summary(
    now: datetime | None = None,
    *,
    settings_obj: MealOffSettings | None = None,
) -> tuple[date, str, datetime]:
    """
    Resolve (service_date, lunch|dinner, meal_period_ends_at) for ops badges.

    When ``get_current_delivery_period`` returns period ``None`` (local time at or
    before lunch_off), map to upcoming lunch on the same business date.
    """
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = now or meal_off_business_now(settings_obj)
    service_date, period = get_current_delivery_period(
        now_local,
        settings_obj=settings_obj,
    )
    tz = ZoneInfo(settings_obj.timezone)

    if period is None:
        resolved = OrderDelivery.MealPeriod.LUNCH
        ends_at = meal_off_deadline(service_date, resolved, settings_obj)
    elif period == OrderDelivery.MealPeriod.LUNCH:
        resolved = period
        ends_at = meal_off_deadline(
            service_date,
            OrderDelivery.MealPeriod.DINNER,
            settings_obj,
        )
    else:
        resolved = OrderDelivery.MealPeriod.DINNER
        # Next calendar day's lunch_off — when overnight None→lunch mapping flips.
        ends_at = meal_off_deadline(
            service_date + timedelta(days=1),
            OrderDelivery.MealPeriod.LUNCH,
            settings_obj,
        )

    if ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=tz)
    return service_date, resolved, ends_at


def count_test_meals_for_period(service_date: date, meal_period: str) -> int:
    return (
        TestMealOrder.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
        )
        .exclude(
            order_status__in=(
                TestMealOrder.OrderStatus.CANCELLED,
                TestMealOrder.OrderStatus.FAILED,
            )
        )
        .count()
    )


def count_guest_meals_for_period(service_date: date, meal_period: str) -> int:
    return (
        GuestMealOrder.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
        )
        .exclude(status=GuestMealOrder.Status.CANCELLED)
        .count()
    )


def build_meal_orders_daily_summary(
    now: datetime | None = None,
    *,
    settings_obj: MealOffSettings | None = None,
) -> dict[str, Any]:
    service_date, period, ends_at = resolve_ops_meal_period_for_summary(
        now,
        settings_obj=settings_obj,
    )
    return {
        'date': service_date.isoformat(),
        'current_meal_period': period,
        'test_meal_count': count_test_meals_for_period(service_date, period),
        'guest_meal_count': count_guest_meals_for_period(service_date, period),
        'meal_period_ends_at': ends_at.isoformat(),
        'cancelled_orders_excluded': True,
    }
