from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal
from math import ceil, floor

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from meals.models import (
    Ingredient,
    MealCyclePlan,
    MonthlyMenuSchedule,
    MonthlyMenuSlot,
    MonthlyMenuSlotItem,
)
from meals.services.instant_meals import get_instant_meal_settings
from meals.services.plan_roles import MAIN_ROLE, plan_ingredient_role_map
from meals.services.pricing import (
    calculate_meal_price,
    periods_for_meal_period,
    _quantize_money,
)
from meals.services.slot_pricing import (
    clear_price_snapshots_for_schedule,
    snapshot_prices_for_schedule,
)


MEAL_PERIODS = (
    MonthlyMenuSlot.MealPeriod.LUNCH,
    MonthlyMenuSlot.MealPeriod.DINNER,
)


def resolve_package_meal_period(meal_period: str | None) -> str:
    """Treat missing/legacy package period as both (lunch + dinner)."""
    if not meal_period:
        return 'both'
    return meal_period


def expected_slot_keys(
    year: int,
    month: int,
    meal_period: str | None = 'both',
) -> list[tuple[date, str]]:
    """
    Required (service_date, meal_period) keys for a cycle month.

    ``meal_period`` follows ``MealCategory.meal_period`` (lunch / dinner / both).
    Missing or empty values default to both for legacy callers.
    """
    periods = periods_for_meal_period(resolve_package_meal_period(meal_period))
    days = calendar.monthrange(year, month)[1]
    keys: list[tuple[date, str]] = []
    for day in range(1, days + 1):
        service_date = date(year, month, day)
        for period in periods:
            keys.append((service_date, period))
    return keys


def package_meal_period_for_plan(plan: MealCyclePlan) -> str:
    return resolve_package_meal_period(
        getattr(getattr(plan, 'meal_category', None), 'meal_period', None)
    )


def _plan_quota_map(plan: MealCyclePlan) -> dict[int, int]:
    return {line.ingredient_id: line.servings_count for line in plan.lines.all()}


def build_quota_summary(schedule: MonthlyMenuSchedule) -> list[dict]:
    plan = schedule.plan
    quotas = _plan_quota_map(plan)
    roles = plan_ingredient_role_map(plan)
    usage_total: dict[int, int] = defaultdict(int)
    usage_lunch: dict[int, int] = defaultdict(int)
    usage_dinner: dict[int, int] = defaultdict(int)

    items = (
        MonthlyMenuSlotItem.objects.filter(slot__schedule=schedule)
        .select_related('slot', 'ingredient')
        .all()
    )
    for item in items:
        iid = item.ingredient_id
        usage_total[iid] += 1
        if item.slot.meal_period == MonthlyMenuSlot.MealPeriod.LUNCH:
            usage_lunch[iid] += 1
        else:
            usage_dinner[iid] += 1

    ingredient_ids = set(quotas.keys()) | set(usage_total.keys())
    ingredients = {
        ing.id: ing
        for ing in Ingredient.objects.filter(id__in=ingredient_ids).only('id', 'name')
    }

    summary = []
    for iid in sorted(ingredient_ids, key=lambda x: ingredients.get(x).name if ingredients.get(x) else str(x)):
        ing = ingredients.get(iid)
        planned = quotas.get(iid, 0)
        used = usage_total.get(iid, 0)
        summary.append(
            {
                'ingredient_id': iid,
                'ingredient_name': ing.name if ing else None,
                'product_role': roles.get(iid),
                'planned': planned,
                'used': used,
                'remaining': max(planned - used, 0),
                'lunch_count': usage_lunch.get(iid, 0),
                'dinner_count': usage_dinner.get(iid, 0),
                'over_quota': used > planned,
            }
        )
    return summary


def _null_dual_pricing_fields() -> dict:
    return {
        'selected_ingredients_cost': None,
        'operational_cost': None,
        'subscriber_pricing': None,
        'instant_pricing': None,
        'subscriber_price': None,
        'instant_price': None,
    }


def _pricing_ladder(priced: dict) -> dict[str, str]:
    return {
        'profit_percent': priced['profit_percent'],
        'profit_amount': priced['profit_amount'],
        'final_price': priced['final_price'],
    }


def _dual_pricing_for_slot(
    slot: MonthlyMenuSlot,
    *,
    plan_profit_percent: Decimal,
    instant_profit_percent: Decimal,
) -> dict:
    """
    Build additive dual-pricing fields for admin schedule detail.

    Prefers publish snapshots; does not fabricate zero prices when unpriceable.
    """
    ingredient_cost = slot.ingredient_cost_snapshot
    operational_cost = slot.operational_cost_snapshot
    if ingredient_cost is None or operational_cost is None:
        return _null_dual_pricing_fields()

    ingredient_q = _quantize_money(Decimal(ingredient_cost))
    operational_q = _quantize_money(Decimal(operational_cost))

    subscriber = calculate_meal_price(
        ingredient_q,
        operational_q,
        plan_profit_percent,
    )
    # Prefer locked subscriber snapshots when present (authoritative charge).
    if slot.final_meal_price_snapshot is not None:
        subscriber_final = str(_quantize_money(Decimal(slot.final_meal_price_snapshot)))
        if slot.profit_snapshot is not None:
            subscriber_profit = str(_quantize_money(Decimal(slot.profit_snapshot)))
        else:
            subscriber_profit = subscriber['profit_amount']
        subscriber_ladder = {
            'profit_percent': subscriber['profit_percent'],
            'profit_amount': subscriber_profit,
            'final_price': subscriber_final,
        }
    else:
        subscriber_ladder = _pricing_ladder(subscriber)
        subscriber_final = subscriber['final_price']

    instant = calculate_meal_price(
        ingredient_q,
        operational_q,
        instant_profit_percent,
    )
    return {
        'selected_ingredients_cost': str(ingredient_q),
        'operational_cost': str(operational_q),
        'subscriber_pricing': subscriber_ladder,
        'instant_pricing': _pricing_ladder(instant),
        'subscriber_price': subscriber_final,
        'instant_price': instant['final_price'],
    }


def serialize_schedule_assignments(
    schedule: MonthlyMenuSchedule,
    *,
    customer_visible_only: bool = False,
    include_final_price: bool | None = None,
) -> list[dict]:
    """
    Serialize slot assignments.

    ``include_final_price`` defaults to False for customer-visible payloads and
    True for admin (full) payloads — admin-first slot pricing exposure.
    Admin path also attaches dual subscriber/Instant pricing ladders.
    """
    if include_final_price is None:
        include_final_price = not customer_visible_only
    roles = plan_ingredient_role_map(schedule.plan)
    slots = (
        schedule.slots.prefetch_related('items__ingredient')
        .order_by('service_date', 'meal_period')
        .all()
    )
    instant_profit_percent = None
    plan_profit_percent = None
    if include_final_price:
        instant_profit_percent = get_instant_meal_settings().profit_percent
        plan_profit_percent = schedule.plan.profit_percent

    result = []
    for slot in slots:
        ingredients = []
        for item in slot.items.all():
            if customer_visible_only and not item.ingredient.is_customer_visible:
                continue
            ingredients.append(
                {
                    'id': item.ingredient_id,
                    'name': item.ingredient.name,
                    'product_role': roles.get(item.ingredient_id),
                }
            )
        entry = {
            'service_date': slot.service_date.isoformat(),
            'meal_period': slot.meal_period,
            'ingredients': ingredients,
        }
        if include_final_price:
            final_price = slot.final_meal_price_snapshot
            entry['final_meal_price'] = str(final_price) if final_price is not None else None
            entry.update(
                _dual_pricing_for_slot(
                    slot,
                    plan_profit_percent=plan_profit_percent,
                    instant_profit_percent=instant_profit_percent,
                )
            )
        result.append(entry)
    return result


def _validate_assignment_matrix(
    plan: MealCyclePlan,
    assignments: list[dict],
) -> list[dict]:
    """
    Normalize and validate bulk assignments.

    Each assignment: {service_date: date, meal_period: str, ingredient_ids: list[int]}
    """
    cycle = plan.cycle
    allowed_dates = {
        date(cycle.year, cycle.month, day)
        for day in range(1, calendar.monthrange(cycle.year, cycle.month)[1] + 1)
    }
    quotas = _plan_quota_map(plan)
    if not quotas:
        raise ValidationError({'assignments': 'Linked cycle plan has no ingredient lines.'})

    package_period = package_meal_period_for_plan(plan)
    allowed_periods = set(periods_for_meal_period(package_period))

    normalized: dict[tuple[date, str], list[int]] = {}
    for entry in assignments:
        service_date = entry['service_date']
        if isinstance(service_date, str):
            service_date = date.fromisoformat(service_date)
        meal_period = entry['meal_period']
        if meal_period not in MEAL_PERIODS:
            raise ValidationError(
                {'meal_period': f'Invalid meal_period "{meal_period}". Use lunch or dinner.'}
            )
        if meal_period not in allowed_periods:
            raise ValidationError(
                {
                    'meal_period': (
                        f'Meal period "{meal_period}" is not allowed for this package '
                        f'(meal_period={package_period}).'
                    )
                }
            )
        if service_date not in allowed_dates:
            raise ValidationError(
                {
                    'service_date': (
                        f'Date {service_date.isoformat()} is outside cycle '
                        f'{cycle.year}-{cycle.month:02d}.'
                    )
                }
            )
        ingredient_ids = list(entry.get('ingredient_ids') or [])
        if len(ingredient_ids) != len(set(ingredient_ids)):
            raise ValidationError(
                {
                    'ingredient_ids': (
                        f'Duplicate ingredients on {service_date.isoformat()} {meal_period}.'
                    )
                }
            )
        key = (service_date, meal_period)
        if key in normalized:
            raise ValidationError(
                {
                    'assignments': (
                        f'Duplicate slot {service_date.isoformat()} {meal_period} in payload.'
                    )
                }
            )
        normalized[key] = ingredient_ids

    all_ids = {iid for ids in normalized.values() for iid in ids}
    unknown = all_ids - set(quotas.keys())
    if unknown:
        raise ValidationError(
            {
                'ingredient_ids': (
                    f'Ingredients not on the linked cycle plan: {sorted(unknown)}.'
                )
            }
        )

    roles = plan_ingredient_role_map(plan)
    usage: dict[int, int] = defaultdict(int)

    for (service_date, meal_period), ingredient_ids in normalized.items():
        mains = [iid for iid in ingredient_ids if roles.get(iid) == MAIN_ROLE]
        if len(mains) > 1:
            raise ValidationError(
                {
                    'assignments': (
                        f'Slot {service_date.isoformat()} {meal_period} has more than one main '
                        f'ingredient.'
                    )
                }
            )
        for iid in ingredient_ids:
            usage[iid] += 1

    for iid, used in usage.items():
        planned = quotas.get(iid, 0)
        if used > planned:
            raise ValidationError(
                {
                    'quota': (
                        f'Ingredient {iid} used {used} times but plan allows {planned} '
                        f'(remaining would be {planned - used}).'
                    )
                }
            )

    return [
        {
            'service_date': service_date,
            'meal_period': meal_period,
            'ingredient_ids': ingredient_ids,
        }
        for (service_date, meal_period), ingredient_ids in sorted(
            normalized.items(), key=lambda x: (x[0][0], x[0][1])
        )
    ]


@transaction.atomic
def create_schedule_for_plan(plan: MealCyclePlan, notes: str = '') -> MonthlyMenuSchedule:
    plan = MealCyclePlan.objects.select_related('cycle').prefetch_related('lines').get(pk=plan.pk)
    if not plan.is_finalized:
        raise ValidationError(
            {'plan': 'Monthly menu schedule requires a finalized cycle plan.'}
        )
    if MonthlyMenuSchedule.objects.filter(plan_id=plan.pk).exists():
        raise ValidationError({'plan': 'This cycle plan already has a monthly menu schedule.'})
    return MonthlyMenuSchedule.objects.create(
        plan=plan,
        status=MonthlyMenuSchedule.Status.DRAFT,
        notes=notes or '',
    )


def reconcile_draft_schedule_after_plan_line_change(plan: MealCyclePlan) -> dict:
    """
    Trim draft schedule slot items when plan-line servings shrink or ingredients drop off the plan.
    Preserves the schedule row and all assignments within new quotas.
    """
    from django.db.models import Count

    schedule = (
        MonthlyMenuSchedule.objects.select_for_update()
        .filter(plan_id=plan.pk, status=MonthlyMenuSchedule.Status.DRAFT)
        .first()
    )
    if schedule is None:
        return {
            'schedule_public_id': None,
            'items_removed': 0,
            'ingredients_trimmed': [],
        }

    new_quotas = _plan_quota_map(plan)
    ordered_items = list(
        MonthlyMenuSlotItem.objects.filter(slot__schedule=schedule)
        .select_related('slot')
        .order_by('-slot__service_date', '-slot__meal_period', 'pk')
    )

    usage_by_ingredient: dict[int, list[MonthlyMenuSlotItem]] = defaultdict(list)
    for item in ordered_items:
        usage_by_ingredient[item.ingredient_id].append(item)

    items_removed = 0
    ingredients_trimmed: list[dict] = []
    ingredient_ids = set(usage_by_ingredient.keys()) | set(new_quotas.keys())

    for iid in sorted(ingredient_ids):
        planned = new_quotas.get(iid, 0)
        assigned = usage_by_ingredient.get(iid, [])
        excess = len(assigned) - planned
        if excess <= 0:
            continue
        to_remove = assigned[:excess]
        remove_pks = [item.pk for item in to_remove]
        MonthlyMenuSlotItem.objects.filter(pk__in=remove_pks).delete()
        removed_count = len(remove_pks)
        items_removed += removed_count
        ingredients_trimmed.append({'ingredient_id': iid, 'removed': removed_count})

    MonthlyMenuSlot.objects.filter(schedule=schedule).annotate(
        item_count=Count('items')
    ).filter(item_count=0).delete()

    return {
        'schedule_public_id': str(schedule.public_id),
        'items_removed': items_removed,
        'ingredients_trimmed': ingredients_trimmed,
    }


@transaction.atomic
def replace_schedule_assignments(
    schedule: MonthlyMenuSchedule,
    assignments: list[dict],
) -> MonthlyMenuSchedule:
    schedule = (
        MonthlyMenuSchedule.objects.select_for_update()
        .select_related('plan__cycle')
        .prefetch_related('plan__lines')
        .get(pk=schedule.pk)
    )
    if schedule.is_published:
        raise ValidationError(
            {'status': 'Published schedules cannot be edited. Unpublish first.'}
        )

    normalized = _validate_assignment_matrix(schedule.plan, assignments)
    schedule.slots.all().delete()

    for entry in normalized:
        if not entry['ingredient_ids']:
            continue
        slot = MonthlyMenuSlot.objects.create(
            schedule=schedule,
            service_date=entry['service_date'],
            meal_period=entry['meal_period'],
        )
        MonthlyMenuSlotItem.objects.bulk_create(
            [
                MonthlyMenuSlotItem(slot=slot, ingredient_id=iid)
                for iid in entry['ingredient_ids']
            ]
        )
    return schedule


def find_incomplete_main_slots(schedule: MonthlyMenuSchedule) -> list[dict]:
    cycle = schedule.plan.cycle
    expected = expected_slot_keys(
        cycle.year,
        cycle.month,
        package_meal_period_for_plan(schedule.plan),
    )
    roles = plan_ingredient_role_map(schedule.plan)
    slots = {
        (slot.service_date, slot.meal_period): slot
        for slot in schedule.slots.prefetch_related('items__ingredient').all()
    }
    incomplete = []
    for service_date, meal_period in expected:
        slot = slots.get((service_date, meal_period))
        if slot is None:
            incomplete.append(
                {
                    'service_date': service_date.isoformat(),
                    'meal_period': meal_period,
                    'reason': 'missing_slot',
                }
            )
            continue
        mains = [
            item
            for item in slot.items.all()
            if roles.get(item.ingredient_id) == MAIN_ROLE
        ]
        if len(mains) == 0:
            incomplete.append(
                {
                    'service_date': service_date.isoformat(),
                    'meal_period': meal_period,
                    'reason': 'missing_main',
                }
            )
        elif len(mains) > 1:
            incomplete.append(
                {
                    'service_date': service_date.isoformat(),
                    'meal_period': meal_period,
                    'reason': 'multiple_mains',
                }
            )
    return incomplete


@transaction.atomic
def publish_schedule(schedule: MonthlyMenuSchedule) -> MonthlyMenuSchedule:
    schedule = (
        MonthlyMenuSchedule.objects.select_for_update()
        .select_related('plan__cycle', 'plan__meal_category')
        .get(pk=schedule.pk)
    )
    if schedule.is_published:
        raise ValidationError({'status': 'Schedule is already published.'})

    incomplete = find_incomplete_main_slots(schedule)
    if incomplete:
        raise ValidationError(
            {
                'publish': (
                    'Every required date and meal period for this package must have '
                    'exactly one main ingredient.'
                ),
                'incomplete_slots': incomplete,
            }
        )

    # Quota integrity check (defensive)
    summary = build_quota_summary(schedule)
    over = [row for row in summary if row['over_quota']]
    if over:
        raise ValidationError({'quota': 'Schedule exceeds plan quotas.', 'details': over})

    # Lock per-slot final prices for this schedule only (package × month isolation).
    snapshot_prices_for_schedule(schedule)

    schedule.status = MonthlyMenuSchedule.Status.PUBLISHED
    schedule.published_at = timezone.now()
    schedule.save(update_fields=['status', 'published_at', 'updated_at'])

    # Delivery fan-out is async: keep publish HTTP fast and avoid holding the
    # schedule row lock while creating rolling-horizon OrderDelivery rows.
    meal_id = schedule.plan.meal_category_id
    from orders.services.subscription_service import enqueue_ensure_for_meal

    transaction.on_commit(lambda mid=meal_id: enqueue_ensure_for_meal(mid))
    return schedule


@transaction.atomic
def unpublish_schedule(schedule: MonthlyMenuSchedule) -> MonthlyMenuSchedule:
    """
    Return schedule to draft.

    Clears slot price snapshots on this schedule only so draft APIs show null
    until republish recomputes from catalog + plan costs at that later time.
    Sibling package schedules are never touched.
    """
    schedule = MonthlyMenuSchedule.objects.select_for_update().get(pk=schedule.pk)
    if not schedule.is_published:
        raise ValidationError({'status': 'Only published schedules can be unpublished.'})
    clear_price_snapshots_for_schedule(schedule)
    schedule.status = MonthlyMenuSchedule.Status.DRAFT
    schedule.published_at = None
    schedule.save(update_fields=['status', 'published_at', 'updated_at'])
    return schedule


def recommended_period_split(
    remaining: int,
    *,
    meal_period: str | None = 'both',
) -> tuple[int, int]:
    """
    Return (lunch, dinner) placement goals for remaining main servings.

    Single-period packages place all remaining into that period.
    For ``both``, odd remainder prefers lunch.
    """
    if remaining <= 0:
        return 0, 0
    periods = periods_for_meal_period(resolve_package_meal_period(meal_period))
    if periods == ['lunch']:
        return remaining, 0
    if periods == ['dinner']:
        return 0, remaining
    lunch = ceil(remaining / 2)
    dinner = floor(remaining / 2)
    return lunch, dinner
