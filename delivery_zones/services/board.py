from datetime import date, datetime

from django.db.models import Prefetch, Q, QuerySet

from delivery_zones.models import DeliveryLocation, DeliverySubLocation, DeliveryZone
from delivery_zones.services.assignment import resolve_operational_sub_location
from delivery_zones.services.errors import DeliveryZoneError
from delivery_zones.services.zones import zone_for_rider
from orders.models import OrderDelivery, OrderItem
from orders.services.meal_demand import (
    _slot_ingredient_names_for_meal,
    low_balance_blocked_q,
)
from orders.services.meal_off import get_current_delivery_period, get_meal_off_settings
from orders.services.subscription_parent import (
    delivery_customer,
    delivery_meal,
    live_delivery_q,
)
from orders.services.wallet_balance_thresholds import customer_display_name
from user_management.models import RiderProfile

BOARD_STATUS_SCHEDULED = 'scheduled'
BOARD_STATUS_DELIVERED = 'delivered'
BOARD_STATUS_ALL = 'all'


def resolve_board_statuses(
    *,
    status: str | None = None,
    include_delivered: bool = False,
) -> list[str]:
    """
    Resolve meal-stop statuses for the deliveryman board.

    Precedence:
    - explicit ``status`` query (scheduled | delivered | all)
    - else ``include_delivered=true`` → scheduled + delivered (legacy)
    - else scheduled only (default / To Deliver tab)
    """
    if status == BOARD_STATUS_DELIVERED:
        return [OrderDelivery.DeliveryStatus.DELIVERED]
    if status == BOARD_STATUS_ALL:
        return [
            OrderDelivery.DeliveryStatus.SCHEDULED,
            OrderDelivery.DeliveryStatus.DELIVERED,
        ]
    if status == BOARD_STATUS_SCHEDULED:
        return [OrderDelivery.DeliveryStatus.SCHEDULED]
    if include_delivered:
        return [
            OrderDelivery.DeliveryStatus.SCHEDULED,
            OrderDelivery.DeliveryStatus.DELIVERED,
        ]
    return [OrderDelivery.DeliveryStatus.SCHEDULED]


def _zone_customer_q(zone: DeliveryZone) -> Q:
    # Prefer sub-location derived zone; Bridge fallback when sub is null.
    return (
        Q(subscription__customer__delivery_sub_location__location__zone=zone)
        | Q(order__customer__delivery_sub_location__location__zone=zone)
        | Q(test_meal_order__customer__delivery_sub_location__location__zone=zone)
        | (
            Q(subscription__customer__delivery_sub_location__isnull=True)
            & Q(subscription__customer__delivery_location__zone=zone)
        )
        | (
            Q(order__customer__delivery_sub_location__isnull=True)
            & Q(order__customer__delivery_location__zone=zone)
        )
        | (
            Q(test_meal_order__customer__delivery_sub_location__isnull=True)
            & Q(test_meal_order__customer__delivery_location__zone=zone)
        )
    )


def _active_hierarchy_q() -> Q:
    active_sub = DeliverySubLocation.Status.ACTIVE
    active_loc = DeliveryLocation.Status.ACTIVE
    via_sub = (
        Q(subscription__customer__delivery_sub_location__status=active_sub)
        & Q(subscription__customer__delivery_sub_location__location__status=active_loc)
    ) | (
        Q(order__customer__delivery_sub_location__status=active_sub)
        & Q(order__customer__delivery_sub_location__location__status=active_loc)
    ) | (
        Q(test_meal_order__customer__delivery_sub_location__status=active_sub)
        & Q(
            test_meal_order__customer__delivery_sub_location__location__status=active_loc
        )
    )
    # Bridge fallback only when sub is still null.
    via_loc = (
        Q(subscription__customer__delivery_sub_location__isnull=True)
        & Q(subscription__customer__delivery_location__status=active_loc)
    ) | (
        Q(order__customer__delivery_sub_location__isnull=True)
        & Q(order__customer__delivery_location__status=active_loc)
    ) | (
        Q(test_meal_order__customer__delivery_sub_location__isnull=True)
        & Q(test_meal_order__customer__delivery_location__status=active_loc)
    )
    return via_sub | via_loc


def zone_scoped_deliveries(
    *,
    zone: DeliveryZone,
    service_date: date,
    meal_period: str | None = None,
    statuses: list[str] | None = None,
    include_low_balance_blocked: bool = False,
) -> QuerySet[OrderDelivery]:
    """
    Zone-scoped live deliveries for a service date.

    By default omits *scheduled* rows for customers with
    meal_service_blocked_low_balance (same cooking-eligibility rule as kitchen /
    auto-delivery). Completed ``delivered`` rows stay visible so Delivered
    History is not erased after post-charge meal-stop. Pass
    ``include_low_balance_blocked=True`` to bypass the exclude entirely.
    """
    qs = (
        OrderDelivery.objects.select_related(
            'order',
            'order__customer__user',
            'order__customer__delivery_location',
            'order__customer__delivery_location__zone',
            'order__customer__delivery_sub_location',
            'order__customer__delivery_sub_location__location',
            'order__customer__delivery_sub_location__location__zone',
            'order__meal',
            'subscription',
            'subscription__customer__user',
            'subscription__customer__delivery_location',
            'subscription__customer__delivery_location__zone',
            'subscription__customer__delivery_sub_location',
            'subscription__customer__delivery_sub_location__location',
            'subscription__customer__delivery_sub_location__location__zone',
            'subscription__meal',
            'test_meal_order',
            'test_meal_order__customer__user',
            'test_meal_order__customer__delivery_location',
            'test_meal_order__customer__delivery_location__zone',
            'test_meal_order__customer__delivery_sub_location',
            'test_meal_order__customer__delivery_sub_location__location',
            'test_meal_order__customer__delivery_sub_location__location__zone',
            'test_meal_order__package',
            'delivery_place',
            'delivered_by_rider',
            'delivered_by_rider__user',
        )
        .prefetch_related(
            Prefetch(
                'order__items',
                queryset=OrderItem.objects.order_by('id'),
            )
        )
        .filter(live_delivery_q(service_date), service_date=service_date)
        .filter(_zone_customer_q(zone))
        .filter(_active_hierarchy_q())
    )
    if meal_period:
        qs = qs.filter(meal_period=meal_period)
    if statuses:
        qs = qs.filter(status__in=statuses)
    if not include_low_balance_blocked:
        # Status-aware: hide blocked pending/To Deliver only; keep delivered history.
        qs = qs.exclude(
            low_balance_blocked_q()
            & Q(status=OrderDelivery.DeliveryStatus.SCHEDULED)
        )
    return qs


def _delivery_sub_location(delivery: OrderDelivery) -> DeliverySubLocation | None:
    customer = delivery_customer(delivery)
    if customer is None:
        return None
    return resolve_operational_sub_location(customer)


def _delivery_location(delivery: OrderDelivery) -> DeliveryLocation | None:
    sub = _delivery_sub_location(delivery)
    if sub is not None:
        return sub.location
    customer = delivery_customer(delivery)
    if customer is None:
        return None
    return customer.delivery_location


def _meal_quantity(delivery: OrderDelivery) -> int:
    """Regular meal boxes for this stop (excludes Guest / Test Meals).

    Subscription stops are one board row / cooking slot = 1 regular box.
    ``CustomerSubscription.quantity`` is the person/serving count used for
    subscription fee display, not rider food-box count; extra boxes are
    GuestMealOrder rows aggregated into ``guest_quantity``.
    Test Meal stops expose quantity via ``test_meal_quantity`` instead.
    Historical order-item stops may carry ``OrderItem.quantity``.
    """
    if delivery.test_meal_order_id:
        return 0
    if delivery.order_id:
        items = list(delivery.order.items.all())
        if items and items[0].quantity:
            return int(items[0].quantity)
    return 1


def _special_notes(delivery: OrderDelivery) -> str:
    if delivery.note:
        return delivery.note
    if delivery.test_meal_order_id and delivery.test_meal_order.special_instructions:
        return delivery.test_meal_order.special_instructions
    if delivery.subscription_id and delivery.subscription.customer_note:
        return delivery.subscription.customer_note
    if delivery.order_id and delivery.order.customer_note:
        return delivery.order.customer_note
    return ''


def _address_part(
    *,
    snapshot: str | None,
    place_value: str | None,
) -> str:
    """Prefer non-empty snapshot, else live place value, else empty string."""
    snap = (snapshot or '').strip()
    if snap:
        return snap
    return (place_value or '').strip()


def _building_floor_flat(delivery: OrderDelivery) -> dict[str, str]:
    place = delivery.delivery_place
    return {
        'building_name': _address_part(
            snapshot=delivery.delivery_building_name_snapshot,
            place_value=place.building_name if place is not None else None,
        ),
        'floor': _address_part(
            snapshot=delivery.delivery_floor_snapshot,
            place_value=place.floor if place is not None else None,
        ),
        'flat_number': _address_part(
            snapshot=delivery.delivery_flat_number_snapshot,
            place_value=place.flat_number if place is not None else None,
        ),
    }


def _menu_items_label(
    delivery: OrderDelivery,
    *,
    service_date: date,
    meal_period: str,
    menu_cache: dict[int, list[str]],
) -> str:
    meal = delivery_meal(delivery)
    meal_id = meal.pk if meal is not None else None
    names = _slot_ingredient_names_for_meal(
        meal_id,
        service_date,
        meal_period,
        menu_cache,
    )
    return ' + '.join(names) if names else ''


def _package_fields(delivery: OrderDelivery) -> tuple[str, str | None]:
    """Return (package_name, package_public_id) from subscription/order/test-meal snapshots."""
    meal_name = ''
    meal = None
    if delivery.subscription_id:
        meal_name = delivery.subscription.meal_name_snapshot or ''
        meal = delivery.subscription.meal
    elif delivery.order_id:
        meal_name = delivery.order.meal_name_snapshot or ''
        meal = delivery.order.meal
    elif delivery.test_meal_order_id:
        test_meal = delivery.test_meal_order
        meal_name = test_meal.package_name_snapshot or ''
        meal = test_meal.package
    package_public_id = str(meal.public_id) if meal is not None else None
    return meal_name, package_public_id


def _rider_display_name(rider: RiderProfile | None) -> str | None:
    if rider is None:
        return None
    user = rider.user
    name = f'{user.first_name} {user.last_name}'.strip()
    return name or user.email or None


def _completion_fields(delivery: OrderDelivery) -> dict:
    """Additive delivered-at / rider attribution (null when not delivered)."""
    if delivery.status != OrderDelivery.DeliveryStatus.DELIVERED:
        return {
            'delivered_at': None,
            'delivered_by_rider_public_id': None,
            'delivered_by_name': None,
        }
    completed_at = delivery.delivered_at or delivery.marked_at
    rider = delivery.delivered_by_rider
    return {
        'delivered_at': completed_at.isoformat() if completed_at else None,
        'delivered_by_rider_public_id': str(rider.public_id) if rider is not None else None,
        'delivered_by_name': _rider_display_name(rider),
    }


def _empty_board(
    *,
    service_date: date,
    timezone_name: str,
    active_meal_period: str | None,
    zone: dict | None = None,
    message: str | None = None,
) -> dict:
    payload = {
        'service_date': service_date.isoformat(),
        'active_meal_period': active_meal_period,
        'timezone': timezone_name,
        'total_count': 0,
        'zone': zone,
        'periods': {},
    }
    if message:
        payload['message'] = message
    return payload


def build_deliveryman_board(
    rider: RiderProfile,
    *,
    include_delivered: bool = False,
    status: str | None = None,
    now: datetime | None = None,
) -> dict:
    """
    Zone-scoped today board for the active meal window only.

    Client service_date / meal_period are intentionally not accepted — the board
    always uses get_current_delivery_period() (BREAKING vs dual-period default).

    Deliveryman payloads never include customer wallet_balance.
    """
    settings_obj = get_meal_off_settings()
    service_date, active_meal_period = get_current_delivery_period(
        now,
        settings_obj=settings_obj,
    )
    timezone_name = settings_obj.timezone

    zone = zone_for_rider(rider)
    if zone is None:
        return _empty_board(
            service_date=service_date,
            timezone_name=timezone_name,
            active_meal_period=active_meal_period,
            zone=None,
            message='No delivery zone assigned.',
        )

    zone_payload = {
        'public_id': str(zone.public_id),
        'name': zone.name,
        'code': zone.code,
        'priority': zone.priority,
    }

    if active_meal_period is None:
        return _empty_board(
            service_date=service_date,
            timezone_name=timezone_name,
            active_meal_period=None,
            zone=zone_payload,
            message='No active meal delivery window yet.',
        )

    if active_meal_period not in OrderDelivery.MealPeriod.values:
        raise DeliveryZoneError(
            'meal_period must be lunch or dinner.',
            code='INVALID_MEAL_PERIOD',
        )

    statuses = resolve_board_statuses(
        status=status,
        include_delivered=include_delivered,
    )

    deliveries = list(
        zone_scoped_deliveries(
            zone=zone,
            service_date=service_date,
            meal_period=active_meal_period,
            statuses=statuses,
            include_low_balance_blocked=False,
        )
    )

    def sort_key(d: OrderDelivery):
        loc = _delivery_location(d)
        sub = _delivery_sub_location(d)
        customer = delivery_customer(d)
        name = customer_display_name(customer) if customer else ''
        return (
            loc.priority if loc else 9999,
            loc.name if loc else '',
            sub.priority if sub else 9999,
            sub.name if sub else '',
            name.lower(),
            str(d.public_id),
        )

    deliveries.sort(key=sort_key)

    location_groups: dict[str, dict] = {}
    ordered_locations = []
    menu_cache: dict[int, list[str]] = {}
    listed_count = 0
    from orders.services.guest_meal import guest_quantities_by_delivery_ids
    from orders.services.test_meal import test_meal_quantities_by_delivery_ids

    guest_by_delivery = guest_quantities_by_delivery_ids([d.pk for d in deliveries])
    test_by_delivery = test_meal_quantities_by_delivery_ids([d.pk for d in deliveries])
    for delivery in deliveries:
        loc = _delivery_location(delivery)
        sub = _delivery_sub_location(delivery)
        # Spec: omit customers without an active sub-location.
        if loc is None or sub is None:
            continue
        loc_key = str(loc.public_id)
        if loc_key not in location_groups:
            location_group = {
                'location_public_id': loc_key,
                'location_name': loc.name,
                'location_priority': loc.priority,
                'delivery_count': 0,
                'sub_locations': [],
                '_sub_map': {},
            }
            location_groups[loc_key] = location_group
            ordered_locations.append(location_group)

        location_group = location_groups[loc_key]
        sub_key = str(sub.public_id)
        sub_map = location_group['_sub_map']
        if sub_key not in sub_map:
            sub_group = {
                'sub_location_public_id': sub_key,
                'sub_location_name': sub.name,
                'sub_location_priority': sub.priority,
                'delivery_count': 0,
                'customers': [],
            }
            sub_map[sub_key] = sub_group
            location_group['sub_locations'].append(sub_group)

        customer = delivery_customer(delivery)
        location_group['delivery_count'] += 1
        sub_map[sub_key]['delivery_count'] += 1
        listed_count += 1
        package_name, package_public_id = _package_fields(delivery)
        address_parts = _building_floor_flat(delivery)
        meal_quantity = _meal_quantity(delivery)
        guest_quantity = int(guest_by_delivery.get(delivery.pk, 0))
        test_quantity = int(test_by_delivery.get(delivery.pk, 0))
        if delivery.test_meal_order_id and test_quantity <= 0:
            test_quantity = 1
        row = {
            'delivery_public_id': str(delivery.public_id),
            'customer_public_id': str(customer.public_id) if customer else None,
            'customer_name': customer_display_name(customer) if customer else None,
            'customer_email': customer.user.email if customer else None,
            'customer_phone': customer.phone if customer else None,
            'status': delivery.status,
            'address_label': delivery.delivery_label_snapshot,
            'full_address': delivery.delivery_full_address_snapshot,
            'area': delivery.delivery_area_snapshot,
            'city': delivery.delivery_city_snapshot,
            'building_name': address_parts['building_name'],
            'floor': address_parts['floor'],
            'flat_number': address_parts['flat_number'],
            'location_name': loc.name,
            'location_priority': loc.priority,
            'sub_location_name': sub.name,
            'sub_location_priority': sub.priority,
            'meal_period': delivery.meal_period,
            'meal_name': package_name,
            'package_name': package_name,
            'package_public_id': package_public_id,
            # meal_quantity remains the legacy regular-box field for older clients.
            'meal_quantity': meal_quantity,
            'regular_meal_quantity': meal_quantity,
            'guest_quantity': guest_quantity,
            'test_meal_quantity': test_quantity,
            'total_meal_quantity': meal_quantity + guest_quantity + test_quantity,
            'notes': _special_notes(delivery),
            'menu_items_label': _menu_items_label(
                delivery,
                service_date=service_date,
                meal_period=active_meal_period,
                menu_cache=menu_cache,
            ),
        }
        row.update(_completion_fields(delivery))
        sub_map[sub_key]['customers'].append(row)

    for location_group in ordered_locations:
        location_group.pop('_sub_map', None)

    return {
        'service_date': service_date.isoformat(),
        'active_meal_period': active_meal_period,
        'timezone': timezone_name,
        'total_count': listed_count,
        'zone': zone_payload,
        'periods': {
            active_meal_period: {
                'total_count': listed_count,
                'locations': ordered_locations,
            }
        },
    }


def delivery_in_rider_zone(delivery: OrderDelivery, rider: RiderProfile) -> bool:
    zone = zone_for_rider(rider)
    if zone is None:
        return False
    loc = _delivery_location(delivery)
    if loc is None or loc.zone_id is None:
        return False
    return loc.zone_id == zone.pk
