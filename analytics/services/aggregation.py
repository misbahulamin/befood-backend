"""Daily engagement / retention aggregate builders (Asia/Dhaka calendar)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from analytics.catalog import FUNNEL_STAGES
from analytics.models import (
    DailyEngagementAggregate,
    InstallationStatus,
    RegistrationSource,
    RetentionCohortAggregate,
    UserActivityEvent,
    UserDeviceInstallation,
    UserRegistrationAttribution,
)

BUSINESS_TZ = ZoneInfo('Asia/Dhaka')


def business_today(now: datetime | None = None) -> date:
    now = now or timezone.now()
    return timezone.localtime(now, BUSINESS_TZ).date()


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=BUSINESS_TZ)
    end = start + timedelta(days=1)
    return start, end


def aggregate_day(day: date | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    day = day or (business_today() - timedelta(days=1))
    start, end = day_bounds(day)

    active_events = UserActivityEvent.objects.filter(
        counts_as_active=True,
        occurred_at__gte=start,
        occurred_at__lt=end,
        customer_id__isnull=False,
    )
    dau_ids = set(active_events.values_list('customer_id', flat=True).distinct())
    dau = len(dau_ids)

    # New vs returning: new = first ever meaningful activity on this day.
    new_active = 0
    returning_active = 0
    for customer_id in dau_ids:
        first = (
            UserActivityEvent.objects.filter(
                customer_id=customer_id, counts_as_active=True
            )
            .order_by('occurred_at')
            .values_list('occurred_at', flat=True)
            .first()
        )
        if first is None:
            continue
        first_local = timezone.localtime(first, BUSINESS_TZ).date()
        if first_local == day:
            new_active += 1
        else:
            returning_active += 1

    sessions = (
        UserActivityEvent.objects.filter(
            occurred_at__gte=start,
            occurred_at__lt=end,
            session_id__isnull=False,
        )
        .values('session_id')
        .distinct()
        .count()
    )

    from analytics.models import AnalyticsSession

    session_qs = AnalyticsSession.objects.filter(
        started_at__gte=start, started_at__lt=end
    )
    session_count = session_qs.count()
    durations = [
        s.duration_seconds
        for s in session_qs.exclude(duration_seconds__isnull=True)
        if s.duration_seconds is not None
    ]
    # Also approximate open sessions by last-start delta.
    avg_session = (sum(durations) / len(durations)) if durations else 0.0
    if session_count == 0:
        session_count = sessions

    regs = UserRegistrationAttribution.objects.filter(
        registered_at__gte=start, registered_at__lt=end
    )
    registrations_mobile = regs.filter(
        registration_source=RegistrationSource.MOBILE_APP
    ).count()
    registrations_web = regs.filter(
        registration_source=RegistrationSource.WEB_APP
    ).count()
    registrations_unknown = regs.filter(
        registration_source=RegistrationSource.UNKNOWN
    ).count()

    install_counts = {
        row['status']: row['c']
        for row in UserDeviceInstallation.objects.values('status').annotate(c=Count('id'))
    }

    feature_counts: dict[str, int] = {}
    for row in (
        active_events.values('event_name')
        .annotate(c=Count('id'))
        .order_by('-c')
    ):
        feature_counts[row['event_name']] = row['c']

    funnel_counts: dict[str, int] = {}
    for stage in FUNNEL_STAGES:
        funnel_counts[stage] = (
            UserActivityEvent.objects.filter(
                event_name=stage,
                occurred_at__gte=start,
                occurred_at__lt=end,
            )
            .values('customer_id')
            .distinct()
            .count()
        )

    platform_counts: dict[str, int] = {}
    for row in active_events.values('platform').annotate(c=Count('id')):
        platform_counts[row['platform'] or 'unknown'] = row['c']

    payload = {
        'date': day,
        'dau': dau,
        'new_active_users': new_active,
        'returning_active_users': returning_active,
        'sessions': session_count,
        'avg_session_seconds': float(avg_session),
        'registrations_mobile': registrations_mobile,
        'registrations_web': registrations_web,
        'registrations_unknown': registrations_unknown,
        'active_installations': install_counts.get(InstallationStatus.ACTIVE, 0),
        'inactive_installations': install_counts.get(InstallationStatus.INACTIVE, 0),
        'possibly_uninstalled': install_counts.get(
            InstallationStatus.POSSIBLY_UNINSTALLED, 0
        ),
        'confirmed_removals': install_counts.get(InstallationStatus.CONFIRMED_REMOVAL, 0),
        'feature_counts': feature_counts,
        'funnel_counts': funnel_counts,
        'platform_counts': platform_counts,
    }

    if dry_run:
        return payload

    DailyEngagementAggregate.objects.update_or_create(
        date=day,
        defaults={k: v for k, v in payload.items() if k != 'date'},
    )
    _aggregate_retention_for_day(day)
    return payload


def _aggregate_retention_for_day(as_of: date) -> None:
    """Update Day-1/7/30 retention for cohorts that matured on as_of."""
    for offset, field in ((1, 'day_1'), (7, 'day_7'), (30, 'day_30')):
        cohort_date = as_of - timedelta(days=offset)
        for source in RegistrationSource.values:
            cohort_customers = list(
                UserRegistrationAttribution.objects.filter(
                    registration_source=source,
                    registered_at__gte=day_bounds(cohort_date)[0],
                    registered_at__lt=day_bounds(cohort_date)[1],
                ).values_list('customer_id', flat=True)
            )
            cohort_size = len(cohort_customers)
            if cohort_size == 0:
                continue
            start, end = day_bounds(as_of)
            returned = (
                UserActivityEvent.objects.filter(
                    customer_id__in=cohort_customers,
                    counts_as_active=True,
                    occurred_at__gte=start,
                    occurred_at__lt=end,
                )
                .values('customer_id')
                .distinct()
                .count()
            )
            obj, _ = RetentionCohortAggregate.objects.get_or_create(
                cohort_date=cohort_date,
                registration_source=source,
                defaults={'cohort_size': cohort_size},
            )
            obj.cohort_size = cohort_size
            setattr(obj, field, returned)
            obj.save()


def aggregate_range(
    start_day: date,
    end_day: date,
    *,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    results = []
    day = start_day
    while day <= end_day:
        results.append(aggregate_day(day, dry_run=dry_run))
        day += timedelta(days=1)
    return results
