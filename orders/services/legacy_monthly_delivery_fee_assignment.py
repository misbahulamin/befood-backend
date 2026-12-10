"""Ops assignment: set blank active subscriptions to delivery_fee_method=monthly."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from django.db.models import Q, QuerySet

from orders.models import CustomerSubscription

VALID_MEAL_PERIODS = frozenset({'lunch', 'dinner', 'both'})


def blank_delivery_fee_method_q() -> Q:
    """Match null or empty-string delivery_fee_method (legacy unset)."""
    return Q(delivery_fee_method__isnull=True) | Q(delivery_fee_method='')


def eligible_blank_active_queryset() -> QuerySet[CustomerSubscription]:
    """Active subscriptions whose delivery fee method is blank/null/empty."""
    return CustomerSubscription.objects.filter(
        status=CustomerSubscription.Status.ACTIVE,
    ).filter(blank_delivery_fee_method_q())


@dataclass(frozen=True)
class LegacyMonthlyAssignmentResult:
    dry_run: bool
    target_count: int
    updated_count: int
    already_monthly_count: int
    per_meal_skipped_count: int
    non_active_blank_excluded_count: int
    invalid_meal_period_snapshot_count: int

    def as_log_dict(self) -> dict:
        return asdict(self)


def collect_assignment_counts() -> dict[str, int]:
    """Read-only breakdown for dry-run / write reporting."""
    active = CustomerSubscription.objects.filter(
        status=CustomerSubscription.Status.ACTIVE,
    )
    blank_q = blank_delivery_fee_method_q()
    target_qs = active.filter(blank_q)
    invalid_preference = target_qs.exclude(
        meal_period_snapshot__in=VALID_MEAL_PERIODS,
    ).count()
    return {
        'target_count': target_qs.count(),
        'already_monthly_count': active.filter(
            delivery_fee_method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        ).count(),
        'per_meal_skipped_count': active.filter(
            delivery_fee_method=CustomerSubscription.DeliveryFeeMethod.PER_MEAL,
        ).count(),
        'non_active_blank_excluded_count': CustomerSubscription.objects.exclude(
            status=CustomerSubscription.Status.ACTIVE,
        )
        .filter(blank_q)
        .count(),
        'invalid_meal_period_snapshot_count': invalid_preference,
    }


def assign_monthly_to_blank_active_subscriptions(
    *,
    dry_run: bool = True,
) -> LegacyMonthlyAssignmentResult:
    """
    Assign delivery_fee_method=monthly to active blank-method subscriptions.

    Write mode updates only delivery_fee_method via QuerySet.update (no fee
    snapshots, payments, or meal preference changes). Django QuerySet.update
    does not refresh auto_now updated_at.
    """
    counts = collect_assignment_counts()
    target_qs = eligible_blank_active_queryset()
    updated = 0
    if not dry_run and counts['target_count']:
        updated = target_qs.update(
            delivery_fee_method=CustomerSubscription.DeliveryFeeMethod.MONTHLY,
        )
    return LegacyMonthlyAssignmentResult(
        dry_run=dry_run,
        target_count=counts['target_count'],
        updated_count=0 if dry_run else int(updated),
        already_monthly_count=counts['already_monthly_count'],
        per_meal_skipped_count=counts['per_meal_skipped_count'],
        non_active_blank_excluded_count=counts['non_active_blank_excluded_count'],
        invalid_meal_period_snapshot_count=counts[
            'invalid_meal_period_snapshot_count'
        ],
    )
