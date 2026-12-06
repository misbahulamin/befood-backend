"""Meal demand forecasting, kitchen ingredient requirements, and history snapshots."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from meals.services.slot_pricing import resolve_published_slot_for_delivery
from orders.models import (
    CustomerSubscription,
    MealDemandSnapshot,
    MealOffSettings,
    Order,
    OrderDelivery,
)
from orders.services.customer_lifecycle import to_business_date
from orders.services.meal_off import (
    get_meal_off_settings,
    meal_off_business_now,
    meal_off_deadline,
)
from orders.services.subscription_parent import (
    delivery_customer,
    delivery_meal,
    delivery_meal_name,
    live_delivery_q,
)
from user_management.validators import format_bd_phone_e164

CONFIRMATION_ESTIMATED = 'estimated'
CONFIRMATION_CONFIRMED = 'confirmed'
KG_QUANTITY_PRECISION = Decimal('0.000001')


@dataclass
class PackageDemandRow:
    package_id: int
    package_public_id: str
    package_name: str
    total_customers: int
    expected_meal_count: int
    meal_off_count: int
    low_balance_blocked_count: int
    final_cooking_count: int
    # Additive breakdown: finals stay guest/test-inclusive; these never change cooking math.
    subscription_expected_meal_count: int = 0
    subscription_final_cooking_count: int = 0
    guest_meal_count: int = 0
    test_meal_count: int = 0


@dataclass
class DemandResult:
    service_date: date
    meal_period: str
    confirmation_status: str
    meal_off_deadline_at: datetime
    expected_meal_count: int
    meal_off_count: int
    low_balance_blocked_count: int
    final_cooking_count: int
    total_customers: int
    packages: list[PackageDemandRow] = field(default_factory=list)
    # Additive breakdown (subscription boxes; guest; test; inclusive totals above).
    subscription_expected_meal_count: int = 0
    subscription_final_cooking_count: int = 0
    guest_meal_count: int = 0
    test_meal_count: int = 0


def low_balance_blocked_q() -> Q:
    """Customer meal-stop blocked via subscription or one-shot order parent.

    Shared by kitchen demand, auto-delivery eligibility, and deliveryman board/mark.
    """
    return Q(subscription__customer__meal_service_blocked_low_balance=True) | Q(
        order__customer__meal_service_blocked_low_balance=True
    )


# Backward-compatible alias for older imports.
_low_balance_blocked_q = low_balance_blocked_q


def delivery_customer_is_meal_service_blocked(delivery: OrderDelivery) -> bool:
    """True when this delivery's customer has meal_service_blocked_low_balance."""
    customer = delivery_customer(delivery)
    return bool(customer is not None and customer.meal_service_blocked_low_balance)


@dataclass
class PackageContribution:
    package_public_id: str
    package_name: str
    customer_count: int


@dataclass
class IngredientQty:
    ingredient_id: int
    ingredient_public_id: str
    name: str
    unit: str | None
    quantity: Decimal | None
    kg_per_person: Decimal | None
    quantity_available: bool
    customer_count: int = 0
    package_contributions: list[PackageContribution] = field(default_factory=list)


def confirmation_status(
    service_date: date,
    meal_period: str,
    *,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
) -> str:
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = now or meal_off_business_now(settings_obj)
    if now_local.tzinfo is None:
        now_local = now_local.replace(tzinfo=ZoneInfo(settings_obj.timezone))
    else:
        now_local = now_local.astimezone(ZoneInfo(settings_obj.timezone))
    deadline = meal_off_deadline(service_date, meal_period, settings_obj)
    if now_local > deadline:
        return CONFIRMATION_CONFIRMED
    return CONFIRMATION_ESTIMATED


def resolve_default_kitchen_slot(
    now: datetime | None = None,
    *,
    settings_obj: MealOffSettings | None = None,
) -> tuple[date, str]:
    """Today in meal-off TZ; lunch if local time < dinner_off_time, else dinner."""
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = now or meal_off_business_now(settings_obj)
    if now_local.tzinfo is None:
        now_local = now_local.replace(tzinfo=ZoneInfo(settings_obj.timezone))
    else:
        now_local = now_local.astimezone(ZoneInfo(settings_obj.timezone))
    service_date = now_local.date()
    if now_local.time() < settings_obj.dinner_off_time:
        return service_date, OrderDelivery.MealPeriod.LUNCH
    return service_date, OrderDelivery.MealPeriod.DINNER


def _demand_queryset(
    service_date: date,
    meal_period: str,
    *,
    package_id: int | None = None,
    package_public_id: UUID | str | None = None,
    exclude_low_balance_blocked: bool = False,
):
    """
    Live deliveries for a slot.

    By default includes low-balance meal-stop blocked customers so kitchen can
    report Expected / Customer Meal Off / Low Balance Blocked separately.
    Pass exclude_low_balance_blocked=True for cooking-only lists (Order Details).
    """
    qs = (
        OrderDelivery.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
            # Test Meal stops are counted additively (like Guest Meals), not as
            # subscription/order baseline rows.
            test_meal_order_id__isnull=True,
        )
        .filter(live_delivery_q(service_date))
        .select_related('order', 'order__meal', 'subscription', 'subscription__meal')
        .annotate(
            demand_meal_id=Coalesce('subscription__meal_id', 'order__meal_id'),
            demand_meal_public_id=Coalesce(
                'subscription__meal__public_id',
                'order__meal__public_id',
            ),
            demand_meal_name=Coalesce(
                'subscription__meal_name_snapshot',
                'order__meal_name_snapshot',
            ),
            demand_customer_id=Coalesce(
                'subscription__customer_id',
                'order__customer_id',
            ),
        )
    )
    if exclude_low_balance_blocked:
        qs = qs.exclude(_low_balance_blocked_q())
    if package_id is not None:
        qs = qs.filter(demand_meal_id=package_id)
    if package_public_id is not None:
        qs = qs.filter(demand_meal_public_id=package_public_id)
    return qs


def get_demand(
    service_date: date,
    meal_period: str,
    *,
    package_id: int | None = None,
    package_public_id: UUID | str | None = None,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
) -> DemandResult:
    """
    Slot demand with disjoint exclusions:

    - expected = all live deliveries
    - meal_off / customer meal-off = skipped AND not low-balance blocked
    - low_balance_blocked = meal-stop blocked (any delivery status)
    - final_cooking = not skipped AND not blocked

    Invariant: expected == final_cooking + meal_off + low_balance_blocked
    """
    settings_obj = settings_obj or get_meal_off_settings()
    qs = _demand_queryset(
        service_date,
        meal_period,
        package_id=package_id,
        package_public_id=package_public_id,
        exclude_low_balance_blocked=False,
    )

    blocked_q = _low_balance_blocked_q()
    skipped_q = Q(status=OrderDelivery.DeliveryStatus.SKIPPED)

    overall = qs.aggregate(
        expected=Count('id'),
        meal_off=Count('id', filter=skipped_q & ~blocked_q),
        low_balance=Count('id', filter=blocked_q),
        cooking=Count('id', filter=~skipped_q & ~blocked_q),
        customers=Count('demand_customer_id', distinct=True),
    )
    expected = int(overall['expected'] or 0)
    meal_off = int(overall['meal_off'] or 0)
    low_balance = int(overall['low_balance'] or 0)
    final = int(overall['cooking'] or 0)
    total_customers = int(overall['customers'] or 0)

    from orders.services.guest_meal import guest_cooking_quantities_by_package
    from orders.services.test_meal import test_cooking_quantities_by_package

    guest_by_package = guest_cooking_quantities_by_package(
        service_date=service_date,
        meal_period=meal_period,
    )
    test_by_package = test_cooking_quantities_by_package(
        service_date=service_date,
        meal_period=meal_period,
    )
    if package_id is not None:
        guest_by_package = {
            pid: qty for pid, qty in guest_by_package.items() if pid == package_id
        }
        test_by_package = {
            pid: qty for pid, qty in test_by_package.items() if pid == package_id
        }
    elif package_public_id is not None:
        # Filter already applied on delivery qs; keep only packages present in rows
        # plus any guest/test-only packages for the filtered public id via qs packages.
        allowed_ids = {
            row['demand_meal_id']
            for row in qs.values('demand_meal_id').distinct()
            if row['demand_meal_id'] is not None
        }
        guest_by_package = {
            pid: qty for pid, qty in guest_by_package.items() if pid in allowed_ids
        }
        test_by_package = {
            pid: qty for pid, qty in test_by_package.items() if pid in allowed_ids
        }

    guest_total = int(sum(guest_by_package.values()))
    test_total = int(sum(test_by_package.values()))
    subscription_expected = expected
    subscription_final = final
    expected += guest_total + test_total
    final += guest_total + test_total

    package_rows: list[PackageDemandRow] = []
    package_agg = (
        qs.values(
            'demand_meal_id',
            'demand_meal_public_id',
            'demand_meal_name',
        )
        .annotate(
            expected=Count('id'),
            meal_off=Count('id', filter=skipped_q & ~blocked_q),
            low_balance=Count('id', filter=blocked_q),
            cooking=Count('id', filter=~skipped_q & ~blocked_q),
            customers=Count('demand_customer_id', distinct=True),
        )
        .order_by('demand_meal_name', 'demand_meal_id')
    )
    seen_package_ids: set[int] = set()
    for row in package_agg:
        pkg_id = row['demand_meal_id']
        guest_qty = int(guest_by_package.get(pkg_id, 0)) if pkg_id is not None else 0
        test_qty = int(test_by_package.get(pkg_id, 0)) if pkg_id is not None else 0
        if pkg_id is not None:
            seen_package_ids.add(pkg_id)
        sub_expected = int(row['expected'] or 0)
        sub_cooking = int(row['cooking'] or 0)
        package_rows.append(
            PackageDemandRow(
                package_id=pkg_id,
                package_public_id=str(row['demand_meal_public_id']),
                package_name=row['demand_meal_name'],
                total_customers=int(row['customers'] or 0),
                expected_meal_count=sub_expected + guest_qty + test_qty,
                meal_off_count=int(row['meal_off'] or 0),
                low_balance_blocked_count=int(row['low_balance'] or 0),
                final_cooking_count=sub_cooking + guest_qty + test_qty,
                subscription_expected_meal_count=sub_expected,
                subscription_final_cooking_count=sub_cooking,
                guest_meal_count=guest_qty,
                test_meal_count=test_qty,
            )
        )

    # Guest/Test-only packages (no live subscription/order delivery row in this qs).
    orphan_ids = (set(guest_by_package.keys()) | set(test_by_package.keys())) - seen_package_ids
    if orphan_ids:
        from meals.models import MealCategory

        for meal in MealCategory.objects.filter(pk__in=orphan_ids).order_by(
            'meal_name', 'id'
        ):
            guest_qty = int(guest_by_package.get(meal.pk, 0))
            test_qty = int(test_by_package.get(meal.pk, 0))
            additive = guest_qty + test_qty
            if additive <= 0:
                continue
            package_rows.append(
                PackageDemandRow(
                    package_id=meal.pk,
                    package_public_id=str(meal.public_id),
                    package_name=meal.meal_name,
                    total_customers=0,
                    expected_meal_count=additive,
                    meal_off_count=0,
                    low_balance_blocked_count=0,
                    final_cooking_count=additive,
                    subscription_expected_meal_count=0,
                    subscription_final_cooking_count=0,
                    guest_meal_count=guest_qty,
                    test_meal_count=test_qty,
                )
            )
        package_rows.sort(key=lambda r: (r.package_name or '', r.package_id or 0))

    deadline = meal_off_deadline(service_date, meal_period, settings_obj)
    return DemandResult(
        service_date=service_date,
        meal_period=meal_period,
        confirmation_status=confirmation_status(
            service_date, meal_period, now=now, settings_obj=settings_obj
        ),
        meal_off_deadline_at=deadline,
        expected_meal_count=expected,
        meal_off_count=meal_off,
        low_balance_blocked_count=low_balance,
        final_cooking_count=final,
        total_customers=total_customers,
        packages=package_rows,
        subscription_expected_meal_count=subscription_expected,
        subscription_final_cooking_count=subscription_final,
        guest_meal_count=guest_total,
        test_meal_count=test_total,
    )


def _quantize_kg(value: Decimal) -> Decimal:
    return value.quantize(KG_QUANTITY_PRECISION, rounding=ROUND_HALF_UP)


def get_ingredient_requirements(
    demand: DemandResult,
) -> tuple[list[IngredientQty], bool]:
    """
    Build aggregated ingredient quantities for the demand slot.

    Returns (ingredients, ingredients_incomplete).
    Incomplete when any package with final_cooking_count > 0 lacks a published slot menu.
    """
    aggregates: dict[int, dict[str, Any]] = {}
    incomplete = False

    for pkg in demand.packages:
        if pkg.final_cooking_count <= 0:
            continue
        slot = resolve_published_slot_for_delivery(
            meal_id=pkg.package_id,
            service_date=demand.service_date,
            meal_period=demand.meal_period,
        )
        if slot is None:
            incomplete = True
            continue

        items = slot.items.select_related('ingredient').all()
        if not items:
            incomplete = True
            continue

        for item in items:
            ingredient = item.ingredient
            entry = aggregates.setdefault(
                ingredient.pk,
                {
                    'ingredient': ingredient,
                    'total_kg': Decimal('0'),
                    'kg_per_person': None,
                    'quantity_available': False,
                    'seen_without_qty': False,
                    'contributions': [],
                    'contribution_package_ids': set(),
                },
            )
            if pkg.package_id not in entry['contribution_package_ids']:
                entry['contribution_package_ids'].add(pkg.package_id)
                entry['contributions'].append(
                    PackageContribution(
                        package_public_id=pkg.package_public_id,
                        package_name=pkg.package_name,
                        customer_count=pkg.final_cooking_count,
                    )
                )
            if ingredient.has_kg_pricing and ingredient.customers_per_kg:
                kg_per_person = _quantize_kg(
                    Decimal('1') / Decimal(ingredient.customers_per_kg)
                )
                entry['kg_per_person'] = kg_per_person
                entry['quantity_available'] = True
                entry['total_kg'] += _quantize_kg(
                    kg_per_person * Decimal(pkg.final_cooking_count)
                )
            else:
                entry['seen_without_qty'] = True

    results: list[IngredientQty] = []
    for entry in aggregates.values():
        ingredient = entry['ingredient']
        available = bool(entry['quantity_available'])
        quantity = _quantize_kg(entry['total_kg']) if available else None
        contributions: list[PackageContribution] = entry['contributions']
        results.append(
            IngredientQty(
                ingredient_id=ingredient.pk,
                ingredient_public_id=str(ingredient.public_id),
                name=ingredient.name,
                unit='kg' if available else None,
                quantity=quantity,
                kg_per_person=entry['kg_per_person'],
                quantity_available=available,
                customer_count=sum(c.customer_count for c in contributions),
                package_contributions=contributions,
            )
        )

    results.sort(key=lambda row: row.name.lower())
    return results, incomplete


def demand_to_dict(demand: DemandResult) -> dict[str, Any]:
    return {
        'service_date': demand.service_date.isoformat(),
        'meal_period': demand.meal_period,
        'confirmation_status': demand.confirmation_status,
        'meal_off_deadline_at': demand.meal_off_deadline_at.isoformat(),
        'total_customers': demand.total_customers,
        'expected_meal_count': demand.expected_meal_count,
        'subscription_expected_meal_count': demand.subscription_expected_meal_count,
        'meal_off_count': demand.meal_off_count,
        'customer_meal_off_count': demand.meal_off_count,
        'low_balance_blocked_count': demand.low_balance_blocked_count,
        'final_cooking_count': demand.final_cooking_count,
        'subscription_final_cooking_count': demand.subscription_final_cooking_count,
        'guest_meal_count': demand.guest_meal_count,
        'test_meal_count': demand.test_meal_count,
        'remaining_meal_count': demand.final_cooking_count,
        'packages': [_package_demand_dict(row) for row in demand.packages],
    }


def ingredient_qty_to_dict(
    row: IngredientQty,
    *,
    include_contributions: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        'ingredient_public_id': row.ingredient_public_id,
        'name': row.name,
        'unit': row.unit,
        'quantity': format(row.quantity, 'f') if row.quantity is not None else None,
        'kg_per_person': (
            format(row.kg_per_person, 'f') if row.kg_per_person is not None else None
        ),
        'quantity_available': row.quantity_available,
    }
    if include_contributions:
        payload['customer_count'] = row.customer_count
        payload['package_contributions'] = [
            {
                'package_public_id': c.package_public_id,
                'package_name': c.package_name,
                'customer_count': c.customer_count,
            }
            for c in row.package_contributions
        ]
    return payload


def _package_demand_dict(row: PackageDemandRow) -> dict[str, Any]:
    return {
        'package_public_id': row.package_public_id,
        'package_name': row.package_name,
        'total_customers': row.total_customers,
        'expected_meal_count': row.expected_meal_count,
        'subscription_expected_meal_count': row.subscription_expected_meal_count,
        'meal_off_count': row.meal_off_count,
        'customer_meal_off_count': row.meal_off_count,
        'low_balance_blocked_count': row.low_balance_blocked_count,
        'final_cooking_count': row.final_cooking_count,
        'subscription_final_cooking_count': row.subscription_final_cooking_count,
        'guest_meal_count': row.guest_meal_count,
        'test_meal_count': row.test_meal_count,
    }


def count_excluded_other_period_subscriptions(meal_period: str) -> int:
    """Active subscriptions whose plan snapshot does not include ``meal_period``.

    Diagnostic only: does not change expected/cook demand formulas. A lunch slot
    excludes dinner-only actives; dinner excludes lunch-only; ``both`` is never
    excluded for either slot.
    """
    from orders.models import CustomerSubscription

    if meal_period not in ('lunch', 'dinner'):
        return 0
    return (
        CustomerSubscription.objects.filter(status=CustomerSubscription.Status.ACTIVE)
        .exclude(meal_period_snapshot__in=(meal_period, 'both'))
        .count()
    )


def build_kitchen_requirement(
    service_date: date,
    meal_period: str,
    *,
    package_public_id: UUID | str | None = None,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
) -> dict[str, Any]:
    demand = get_demand(
        service_date,
        meal_period,
        package_public_id=package_public_id,
        now=now,
        settings_obj=settings_obj,
    )
    ingredients, incomplete = get_ingredient_requirements(demand)
    return {
        'service_date': demand.service_date.isoformat(),
        'meal_period': demand.meal_period,
        'confirmation_status': demand.confirmation_status,
        'expected_meal_count': demand.expected_meal_count,
        'subscription_expected_meal_count': demand.subscription_expected_meal_count,
        'meal_off_count': demand.meal_off_count,
        'customer_meal_off_count': demand.meal_off_count,
        'low_balance_blocked_count': demand.low_balance_blocked_count,
        'excluded_other_period_count': count_excluded_other_period_subscriptions(
            demand.meal_period
        ),
        'final_cooking_count': demand.final_cooking_count,
        'subscription_final_cooking_count': demand.subscription_final_cooking_count,
        'guest_meal_count': demand.guest_meal_count,
        'test_meal_count': demand.test_meal_count,
        'total_customers': demand.total_customers,
        'packages': [_package_demand_dict(row) for row in demand.packages],
        'ingredients_incomplete': incomplete,
        'ingredients': [ingredient_qty_to_dict(row) for row in ingredients],
    }


def _customer_display_name(customer) -> str:
    if customer is None:
        return ''
    user = getattr(customer, 'user', None)
    if user is not None:
        full = (user.get_full_name() or '').strip()
        if full:
            return full
        username = (user.username or '').strip()
        if username:
            return username
    return ''


def _delivery_address_for_sheet(delivery: OrderDelivery) -> str:
    full = (delivery.delivery_full_address_snapshot or '').strip()
    if full:
        return full
    parts = [
        (delivery.delivery_label_snapshot or '').strip(),
        (delivery.delivery_area_snapshot or '').strip(),
        (delivery.delivery_city_snapshot or '').strip(),
    ]
    return ', '.join(part for part in parts if part)


def _slot_ingredient_names_for_meal(
    meal_id: int | None,
    service_date: date,
    meal_period: str,
    cache: dict[int, list[str]],
) -> list[str]:
    """
    Published slot ingredient display names for a package, cached per meal_id.

    Preserves MonthlyMenuSlotItem queryset order (ingredient name by default).
    """
    if meal_id is None:
        return []
    if meal_id in cache:
        return cache[meal_id]

    slot = resolve_published_slot_for_delivery(
        meal_id=meal_id,
        service_date=service_date,
        meal_period=meal_period,
    )
    if slot is None:
        cache[meal_id] = []
        return cache[meal_id]

    names = [
        (item.ingredient.name or '').strip()
        for item in slot.items.select_related('ingredient').all()
    ]
    cache[meal_id] = [name for name in names if name]
    return cache[meal_id]


def build_kitchen_order_details(
    service_date: date,
    meal_period: str,
    *,
    package_public_id: UUID | str | None = None,
) -> dict[str, Any]:
    """
    Per-customer cooking list for Order Details PDF.

    Reuses the kitchen demand queryset (live parents only) and excludes meal-off
    / skipped deliveries. Does not change aggregate kitchen requirement math.
    Each row includes today's published menu ingredient names for the package.
    """
    qs = (
        _demand_queryset(
            service_date,
            meal_period,
            package_public_id=package_public_id,
            exclude_low_balance_blocked=True,
        )
        .exclude(status=OrderDelivery.DeliveryStatus.SKIPPED)
        .select_related(
            'order__customer__user',
            'order__meal',
            'subscription__customer__user',
            'subscription__meal',
        )
    )

    menu_cache: dict[int, list[str]] = {}
    customers: list[dict[str, Any]] = []
    for delivery in qs:
        customer = delivery_customer(delivery)
        meal = delivery_meal(delivery)
        meal_id = meal.pk if meal is not None else None
        ingredient_names = _slot_ingredient_names_for_meal(
            meal_id,
            service_date,
            meal_period,
            menu_cache,
        )
        menu_items_label = ' + '.join(ingredient_names) if ingredient_names else ''
        customers.append(
            {
                'name': _customer_display_name(customer),
                'phone': (
                    (format_bd_phone_e164(customer.phone) or '')
                    if customer is not None
                    else ''
                ),
                'package_name': delivery_meal_name(delivery) or '',
                'address': _delivery_address_for_sheet(delivery),
                'ingredient_names': ingredient_names,
                'menu_items_label': menu_items_label,
            }
        )

    customers.sort(key=lambda row: (row['name'].casefold(), row['phone']))
    return {
        'service_date': service_date.isoformat(),
        'meal_period': meal_period,
        'count': len(customers),
        'customers': customers,
    }


def _meal_off_reason(delivery: OrderDelivery) -> str:
    source = (delivery.skip_source or '').strip()
    note = (delivery.note or '').strip()
    if source == OrderDelivery.SkipSource.CUSTOMER:
        label = 'Customer meal off'
    elif source == OrderDelivery.SkipSource.ADMIN:
        label = 'Admin meal off'
    elif source == OrderDelivery.SkipSource.SYSTEM:
        label = 'System meal off'
    elif source:
        label = source.replace('_', ' ').strip().capitalize()
    else:
        label = 'Meal off'
    if note:
        return f'{label}: {note}'
    return label


def _calendar_month_bounds(service_date: date) -> tuple[date, date]:
    """Inclusive Asia/Dhaka calendar month containing service_date (date-only)."""
    month_start = service_date.replace(day=1)
    last_day = monthrange(service_date.year, service_date.month)[1]
    return month_start, service_date.replace(day=last_day)


def _meal_block_days_for_customer(customer, service_date: date) -> int | None:
    """
    Uncapped inclusive Asia/Dhaka calendar days of the current low-balance block.

    Null when not currently blocked or meal_service_blocked_at is absent.
    """
    if customer is None or not customer.meal_service_blocked_low_balance:
        return None
    blocked_from = to_business_date(customer.meal_service_blocked_at)
    if blocked_from is None:
        return None
    return max((service_date - blocked_from).days + 1, 0)


def _batch_delivered_meal_counts(
    customer_ids: list[int],
    *,
    month_start: date,
    month_end: date,
) -> tuple[dict[int, int], dict[int, int]]:
    """Lifetime lifetime and current-month DELIVERED counts keyed by customer id."""
    if not customer_ids:
        return {}, {}

    delivered = OrderDelivery.DeliveryStatus.DELIVERED
    scope = Q(order__customer_id__in=customer_ids) | Q(
        subscription__customer_id__in=customer_ids
    )

    def _counts(*, extra: Q | None = None) -> dict[int, int]:
        qs = OrderDelivery.objects.filter(scope, status=delivered)
        if extra is not None:
            qs = qs.filter(extra)
        rows = (
            qs.annotate(cid=Coalesce('order__customer_id', 'subscription__customer_id'))
            .values('cid')
            .annotate(cnt=Count('pk'))
        )
        return {int(row['cid']): int(row['cnt']) for row in rows if row['cid'] is not None}

    lifetime = _counts()
    this_month = _counts(
        extra=Q(service_date__gte=month_start, service_date__lte=month_end)
    )
    return lifetime, this_month


def _batch_subscribed_at(customer_ids: list[int]) -> dict[int, datetime]:
    """Active subscription created_at, else latest subscription created_at."""
    if not customer_ids:
        return {}

    result: dict[int, datetime] = {}
    active_rows = (
        CustomerSubscription.objects.filter(
            customer_id__in=customer_ids,
            status=CustomerSubscription.Status.ACTIVE,
        )
        .order_by('customer_id', '-created_at', '-id')
        .values_list('customer_id', 'created_at')
    )
    for customer_id, created_at in active_rows:
        if customer_id not in result:
            result[int(customer_id)] = created_at

    missing = [cid for cid in customer_ids if cid not in result]
    if missing:
        fallback_rows = (
            CustomerSubscription.objects.filter(customer_id__in=missing)
            .order_by('customer_id', '-created_at', '-id')
            .values_list('customer_id', 'created_at')
        )
        for customer_id, created_at in fallback_rows:
            if customer_id not in result:
                result[int(customer_id)] = created_at
    return result


# Allowlisted Low Balance Blocked / exclusion sort keys (never interpolate into SQL).
KITCHEN_EXCLUSION_ORDERING_KEYS = frozenset(
    {
        'name',
        'phone',
        'package',
        'balance',
        'meal_block_days',
        'total_meals',
        'this_month',
        'subscribed',
    }
)
KITCHEN_EXCLUSION_DIRECTIONS = frozenset({'asc', 'desc'})


def parse_kitchen_exclusion_sort(
    ordering: str | None,
    direction: str | None,
) -> tuple[str | None, str | None]:
    """
    Validate optional ordering/direction query params.

    Both omitted → (None, None) for default cohort order.
    Either present alone, or any unknown value → ValueError (caller maps to HTTP 400).
    """
    has_ordering = ordering is not None and str(ordering).strip() != ''
    has_direction = direction is not None and str(direction).strip() != ''
    if not has_ordering and not has_direction:
        return None, None
    if not has_ordering or not has_direction:
        raise ValueError('ordering and direction must both be provided together.')
    ordering_key = str(ordering).strip()
    direction_key = str(direction).strip().lower()
    if ordering_key not in KITCHEN_EXCLUSION_ORDERING_KEYS:
        raise ValueError(
            'ordering must be one of: '
            + ', '.join(sorted(KITCHEN_EXCLUSION_ORDERING_KEYS))
            + '.'
        )
    if direction_key not in KITCHEN_EXCLUSION_DIRECTIONS:
        raise ValueError('direction must be asc or desc.')
    return ordering_key, direction_key


def _exclusion_sort_value(row: dict[str, Any], ordering: str) -> Any:
    """Extract a typed comparable value for an allowlisted sort key (None = missing)."""
    if ordering == 'name':
        raw = row.get('name')
        return str(raw).casefold() if raw else None
    if ordering == 'phone':
        raw = row.get('phone')
        return str(raw) if raw else None
    if ordering == 'package':
        raw = row.get('package_name')
        return str(raw).casefold() if raw else None
    if ordering == 'balance':
        raw = row.get('wallet_balance')
        if raw is None or raw == '':
            return None
        try:
            return Decimal(str(raw))
        except Exception:
            return None
    if ordering == 'meal_block_days':
        return row.get('meal_block_days')
    if ordering == 'total_meals':
        return row.get('total_meals_delivered')
    if ordering == 'this_month':
        return row.get('meals_delivered_this_month')
    if ordering == 'subscribed':
        raw = row.get('subscribed_at')
        if not raw:
            return None
        try:
            return datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
        except ValueError:
            return None
    raise ValueError(f'Unsupported ordering key: {ordering}')


def sort_kitchen_exclusion_customers(
    customers: list[dict[str, Any]],
    *,
    ordering: str | None = None,
    direction: str | None = None,
) -> list[dict[str, Any]]:
    """
    Sort exclusion customer rows.

    Default (no params): name casefold, then phone (existing behavior).
    Allowlisted ordering: typed compares with nulls last in both directions.
    """
    if ordering is None or direction is None:
        return sorted(
            customers,
            key=lambda row: (
                str(row.get('name') or '').casefold(),
                str(row.get('phone') or ''),
            ),
        )

    reverse = direction == 'desc'
    non_null: list[tuple[Any, int, dict[str, Any]]] = []
    nulls: list[tuple[int, dict[str, Any]]] = []
    for index, row in enumerate(customers):
        value = _exclusion_sort_value(row, ordering)
        if value is None:
            nulls.append((index, row))
        else:
            non_null.append((value, index, row))

    non_null.sort(key=lambda item: (item[0], item[1]), reverse=reverse)
    nulls.sort(key=lambda item: item[0])
    return [item[2] for item in non_null] + [item[1] for item in nulls]


def build_kitchen_exclusion_details(
    service_date: date,
    meal_period: str,
    exclusion_type: str,
    *,
    package_public_id: UUID | str | None = None,
    ordering: str | None = None,
    direction: str | None = None,
) -> dict[str, Any]:
    """
    Per-customer exclusion list for kitchen drill-down.

    exclusion_type:
      - customer_meal_off: skipped and not low-balance blocked
      - low_balance: meal-stop blocked customers (any delivery status)

    Optional ordering/direction must already be allowlisted (see parse_kitchen_exclusion_sort).
    """
    from orders.services.order_wallet_settings import get_order_wallet_settings
    from orders.services.wallet_balance_thresholds import spendable_balance

    qs = _demand_queryset(
        service_date,
        meal_period,
        package_public_id=package_public_id,
        exclude_low_balance_blocked=False,
    ).select_related(
        'order__customer__user',
        'order__customer__wallet',
        'order__meal',
        'subscription__customer__user',
        'subscription__customer__wallet',
        'subscription__meal',
    )

    blocked_q = _low_balance_blocked_q()
    if exclusion_type == 'customer_meal_off':
        qs = qs.filter(status=OrderDelivery.DeliveryStatus.SKIPPED).exclude(blocked_q)
    elif exclusion_type == 'low_balance':
        qs = qs.filter(blocked_q)
    else:
        raise ValueError('exclusion_type must be customer_meal_off or low_balance')

    threshold = None
    if exclusion_type == 'low_balance':
        threshold = get_order_wallet_settings().meal_stop_threshold

    deliveries = list(qs)
    lifetime_counts: dict[int, int] = {}
    month_counts: dict[int, int] = {}
    subscribed_at_map: dict[int, datetime] = {}
    if exclusion_type == 'low_balance':
        customer_ids = []
        seen: set[int] = set()
        for delivery in deliveries:
            customer = delivery_customer(delivery)
            if customer is None or customer.id in seen:
                continue
            seen.add(customer.id)
            customer_ids.append(customer.id)
        month_start, month_end = _calendar_month_bounds(service_date)
        lifetime_counts, month_counts = _batch_delivered_meal_counts(
            customer_ids,
            month_start=month_start,
            month_end=month_end,
        )
        subscribed_at_map = _batch_subscribed_at(customer_ids)

    customers: list[dict[str, Any]] = []
    for delivery in deliveries:
        customer = delivery_customer(delivery)
        package_name = delivery_meal_name(delivery) or ''
        base = {
            'name': _customer_display_name(customer),
            'phone': (
                (format_bd_phone_e164(customer.phone) or '')
                if customer is not None
                else ''
            ),
            'package_name': package_name,
            'package_public_id': (
                str(delivery_meal(delivery).public_id)
                if delivery_meal(delivery) is not None
                else None
            ),
            'service_date': service_date.isoformat(),
            'meal_period': meal_period,
            'customer_public_id': str(customer.public_id) if customer is not None else None,
        }
        if exclusion_type == 'customer_meal_off':
            customers.append(
                {
                    **base,
                    'reason': _meal_off_reason(delivery),
                    'skip_source': delivery.skip_source,
                    'note': delivery.note or None,
                }
            )
        else:
            balance = spendable_balance(customer) if customer is not None else None
            blocked = bool(
                customer is not None and customer.meal_service_blocked_low_balance
            )
            shortfall = None
            if balance is not None and threshold is not None:
                shortfall = max(Decimal('0.00'), threshold - balance)
            blocked_at = (
                customer.meal_service_blocked_at
                if customer is not None
                else None
            )
            customer_id = customer.id if customer is not None else None
            subscribed_at = (
                subscribed_at_map.get(customer_id) if customer_id is not None else None
            )
            customers.append(
                {
                    **base,
                    'wallet_balance': f'{balance:.2f}' if balance is not None else None,
                    'meal_stop_threshold': (
                        f'{threshold:.2f}' if threshold is not None else None
                    ),
                    'meal_status': 'Blocked' if blocked else 'Low balance',
                    'meal_service_blocked_low_balance': blocked,
                    'meal_block_days': _meal_block_days_for_customer(
                        customer, service_date
                    ),
                    'total_meals_delivered': (
                        lifetime_counts.get(customer_id, 0)
                        if customer_id is not None
                        else None
                    ),
                    'meals_delivered_this_month': (
                        month_counts.get(customer_id, 0)
                        if customer_id is not None
                        else None
                    ),
                    'subscribed_at': (
                        subscribed_at.isoformat() if subscribed_at is not None else None
                    ),
                    'balance_shortfall': (
                        f'{shortfall:.2f}' if shortfall is not None else None
                    ),
                    'meal_service_blocked_at': (
                        blocked_at.isoformat() if blocked_at is not None else None
                    ),
                }
            )

    customers = sort_kitchen_exclusion_customers(
        customers,
        ordering=ordering,
        direction=direction,
    )
    return {
        'service_date': service_date.isoformat(),
        'meal_period': meal_period,
        'exclusion_type': exclusion_type,
        'count': len(customers),
        'customers': customers,
    }


def _freeze_ingredients(ingredients: list[IngredientQty]) -> list[dict[str, Any]]:
    # History snapshots keep the lean quantity shape (omit contribution fields in v1).
    return [
        ingredient_qty_to_dict(row, include_contributions=False) for row in ingredients
    ]


@transaction.atomic
def upsert_demand_snapshots_for_slot(
    service_date: date,
    meal_period: str,
    *,
    now: datetime | None = None,
    settings_obj: MealOffSettings | None = None,
    force: bool = False,
) -> list[MealDemandSnapshot]:
    """
    Upsert per-package snapshots for a confirmed (or force) slot.

    Skips write when status is still estimated unless force=True.
    """
    settings_obj = settings_obj or get_meal_off_settings()
    demand = get_demand(
        service_date,
        meal_period,
        now=now,
        settings_obj=settings_obj,
    )
    if demand.confirmation_status != CONFIRMATION_CONFIRMED and not force:
        return []

    captured_at = timezone.now()
    confirmed_at = (
        captured_at if demand.confirmation_status == CONFIRMATION_CONFIRMED else None
    )
    snapshots: list[MealDemandSnapshot] = []

    # Ingredients are computed for the whole slot; freeze the same aggregated list
    # on each package row for analysis, plus package-scoped counts.
    all_ingredients, _incomplete = get_ingredient_requirements(demand)

    for pkg in demand.packages:
        pkg_demand = DemandResult(
            service_date=demand.service_date,
            meal_period=demand.meal_period,
            confirmation_status=demand.confirmation_status,
            meal_off_deadline_at=demand.meal_off_deadline_at,
            expected_meal_count=pkg.expected_meal_count,
            meal_off_count=pkg.meal_off_count,
            low_balance_blocked_count=pkg.low_balance_blocked_count,
            final_cooking_count=pkg.final_cooking_count,
            total_customers=pkg.total_customers,
            packages=[pkg],
        )
        pkg_ingredients, _ = get_ingredient_requirements(pkg_demand)
        frozen = _freeze_ingredients(pkg_ingredients)

        snapshot, _created = MealDemandSnapshot.objects.update_or_create(
            service_date=service_date,
            meal_period=meal_period,
            package_id=pkg.package_id,
            defaults={
                'expected_meal_count': pkg.expected_meal_count,
                'meal_off_count': pkg.meal_off_count,
                'final_cooking_count': pkg.final_cooking_count,
                'total_customers': pkg.total_customers,
                'confirmation_status': demand.confirmation_status,
                'ingredient_requirements': frozen,
                'captured_at': captured_at,
                'confirmed_at': confirmed_at,
            },
        )
        snapshots.append(snapshot)

    # If no packages but we want a trail for empty confirmed days, skip (nothing to store).
    _ = all_ingredients
    return snapshots


def confirm_and_save_due_snapshots(
    *,
    reference_now: datetime | None = None,
    lookback_days: int = 7,
    settings_obj: MealOffSettings | None = None,
) -> dict[str, int]:
    """
    For recent service dates whose meal-off deadline has passed, upsert snapshots.
    """
    settings_obj = settings_obj or get_meal_off_settings()
    now_local = reference_now or meal_off_business_now(settings_obj)
    if now_local.tzinfo is None:
        now_local = now_local.replace(tzinfo=ZoneInfo(settings_obj.timezone))
    else:
        now_local = now_local.astimezone(ZoneInfo(settings_obj.timezone))

    today = now_local.date()
    start = today.fromordinal(today.toordinal() - lookback_days)
    end = today

    delivery_slots = (
        OrderDelivery.objects.filter(service_date__gte=start, service_date__lte=end)
        .filter(live_delivery_q())
        .values_list('service_date', 'meal_period')
        .distinct()
    )

    written = 0
    skipped_estimated = 0
    for service_date, meal_period in delivery_slots:
        status = confirmation_status(
            service_date, meal_period, now=now_local, settings_obj=settings_obj
        )
        if status != CONFIRMATION_CONFIRMED:
            skipped_estimated += 1
            continue
        rows = upsert_demand_snapshots_for_slot(
            service_date,
            meal_period,
            now=now_local,
            settings_obj=settings_obj,
        )
        written += len(rows)

    return {
        'written': written,
        'skipped_estimated': skipped_estimated,
        'lookback_days': lookback_days,
    }
