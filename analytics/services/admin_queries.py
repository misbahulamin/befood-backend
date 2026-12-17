"""Verified-admin product analytics query builders."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Avg, Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from analytics.catalog import (
    EVENT_DEFINITIONS,
    FUNNEL_CONVERSION_WINDOW_HOURS,
    FUNNEL_STAGES,
    NAMED_FUNNELS,
    SENSITIVE_PROPERTY_KEYS,
    event_category,
)
from analytics.models import (
    AnalyticsSession,
    DailyEngagementAggregate,
    EventSource,
    InstallationStatus,
    RegistrationSource,
    RetentionCohortAggregate,
    UserActivityEvent,
    UserDeviceInstallation,
    UserRegistrationAttribution,
)
from analytics.services.aggregation import business_today, day_bounds
from user_management.models import CustomerProfile
from user_management.services.admin_customer import reject_unknown_query_params

BUSINESS_TZ = ZoneInfo('Asia/Dhaka')

DATE_PRESETS = {
    'today': lambda: (business_today(), business_today()),
    'last_7_days': lambda: (business_today() - timedelta(days=6), business_today()),
    'last_30_days': lambda: (business_today() - timedelta(days=29), business_today()),
    'this_month': lambda: (
        business_today().replace(day=1),
        business_today(),
    ),
    'previous_month': lambda: _previous_month_range(),
}

# Documented segment definitions (filter values → business meaning):
# - new: first meaningful activity within the selected period
# - returning: had meaningful activity before the period start and again in-range
# - active_app_user: meaningful analytics activity in-range
# - inactive_app_user: has installation/customer history but no meaningful activity in-range
# - subscriber / non_subscriber: live subscription state (orders)
# - paying / non_paying: wallet recharge success or payment_success in lifetime
SEGMENT_VALUES = frozenset(
    {
        'new',
        'returning',
        'active_app_user',
        'inactive_app_user',
        'subscriber',
        'non_subscriber',
        'paying',
        'non_paying',
    }
)

COMMON_FILTER_ALLOWLIST = frozenset(
    {
        'preset',
        'from',
        'to',
        'platform',
        'registration_source',
        'format',
        'page',
        'page_size',
        'segment',
        'environment',
        'app_version',
        'os_name',
        'device_type',
        'package_id',
        'funnel',
    }
)

EXPLORER_FILTER_ALLOWLIST = COMMON_FILTER_ALLOWLIST | frozenset(
    {
        'customer_public_id',
        'event_name',
        'event_category',
        'session_id',
        'session_key',
        'flow_id',
        'event_source',
        'ordering',
    }
)

SECTION_ALLOWLIST = {
    'overview': COMMON_FILTER_ALLOWLIST,
    'registration': COMMON_FILTER_ALLOWLIST,
    'platform': COMMON_FILTER_ALLOWLIST,
    'installations': COMMON_FILTER_ALLOWLIST,
    'engagement': COMMON_FILTER_ALLOWLIST,
    'features': COMMON_FILTER_ALLOWLIST | frozenset({'event_name'}),
    'funnel': COMMON_FILTER_ALLOWLIST,
    'retention': COMMON_FILTER_ALLOWLIST,
    'explorer': EXPLORER_FILTER_ALLOWLIST,
    'packages': COMMON_FILTER_ALLOWLIST,
    'screens': COMMON_FILTER_ALLOWLIST,
}


def _previous_month_range() -> tuple[date, date]:
    today = business_today()
    first_this = today.replace(day=1)
    last_prev = first_this - timedelta(days=1)
    first_prev = last_prev.replace(day=1)
    return first_prev, last_prev


def _parse_day(value: str, field: str) -> date:
    try:
        return datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except (TypeError, ValueError) as exc:
        raise ValidationError({field: ['Use YYYY-MM-DD.']}) from exc


def resolve_date_range(params) -> tuple[date, date]:
    preset = (params.get('preset') or '').strip().lower()
    date_from = (params.get('from') or '').strip()
    date_to = (params.get('to') or '').strip()

    if preset:
        if preset not in DATE_PRESETS:
            raise ValidationError(
                {
                    'preset': [
                        f'Unsupported preset. Allowed: {", ".join(sorted(DATE_PRESETS))}.'
                    ]
                }
            )
        return DATE_PRESETS[preset]()

    if date_from or date_to:
        if not date_from or not date_to:
            raise ValidationError(
                {'from': ['Both from and to are required for a custom range.']}
            )
        start = _parse_day(date_from, 'from')
        end = _parse_day(date_to, 'to')
        if end < start:
            raise ValidationError({'to': ['Must be on or after from.']})
        return start, end

    return DATE_PRESETS['last_7_days']()


def previous_comparable_range(start: date, end: date) -> tuple[date, date]:
    length = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    return prev_start, prev_end


def _pct_change(current: float | int, previous: float | int) -> float | None:
    if previous in (0, 0.0, None):
        return None if current in (0, 0.0) else 100.0
    return round(((float(current) - float(previous)) / float(previous)) * 100.0, 2)


def _kpi(value, previous) -> dict[str, Any]:
    return {
        'value': value,
        'previous': previous,
        'change_pct': _pct_change(value, previous),
    }


def _sum_field(qs, field: str) -> int:
    return int(qs.aggregate(total=Sum(field)).get('total') or 0)


def _filter_platform(qs, params, field='platform'):
    platform = (params.get('platform') or '').strip().lower()
    if platform:
        qs = qs.filter(**{field: platform})
    return qs


def _filter_environment(qs, params, field='environment'):
    environment = (params.get('environment') or '').strip().lower()
    if environment:
        qs = qs.filter(**{field: environment})
    return qs


def _filter_app_version(qs, params, field='app_version'):
    app_version = (params.get('app_version') or '').strip()
    if app_version:
        qs = qs.filter(**{field: app_version})
    return qs


def _apply_event_common_filters(qs, params):
    qs = _filter_platform(qs, params)
    qs = _filter_environment(qs, params)
    qs = _filter_app_version(qs, params)
    os_name = (params.get('os_name') or '').strip()
    if os_name:
        qs = qs.filter(os_name__iexact=os_name)
    device_type = (params.get('device_type') or '').strip()
    if device_type:
        qs = qs.filter(device_type__iexact=device_type)
    return qs


def _validate_segment(params) -> str:
    segment = (params.get('segment') or '').strip().lower()
    if segment and segment not in SEGMENT_VALUES:
        raise ValidationError(
            {
                'segment': [
                    f'Unsupported segment. Allowed: {", ".join(sorted(SEGMENT_VALUES))}.'
                ]
            }
        )
    return segment


def _aggregates_between(start: date, end: date):
    return DailyEngagementAggregate.objects.filter(date__gte=start, date__lte=end)


def _last_aggregated_at() -> str | None:
    latest = (
        DailyEngagementAggregate.objects.order_by('-updated_at')
        .values_list('updated_at', flat=True)
        .first()
    )
    return latest.isoformat() if latest else None


def registration_source_display(attr: UserRegistrationAttribution | None) -> str:
    """
    Human-facing registration source label.

    - Missing attribution row → Legacy (pre-analytics customers)
    - attribution.unknown → Unknown (explicit missing evidence)
    - otherwise the stored source value
    """
    if attr is None:
        return 'legacy'
    if attr.registration_source == RegistrationSource.UNKNOWN:
        return 'unknown'
    return attr.registration_source


def build_overview(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['overview'])
    start, end = resolve_date_range(params)
    prev_start, prev_end = previous_comparable_range(start, end)
    cur = _aggregates_between(start, end)
    prev = _aggregates_between(prev_start, prev_end)

    total_registered = CustomerProfile.objects.filter(
        is_email_verified=True,
        created_at__lt=day_bounds(end)[1],
    ).count()
    prev_registered = CustomerProfile.objects.filter(
        is_email_verified=True,
        created_at__lt=day_bounds(prev_end)[1],
    ).count()

    mobile_regs = UserRegistrationAttribution.objects.filter(
        registration_source=RegistrationSource.MOBILE_APP,
        registered_at__gte=day_bounds(start)[0],
        registered_at__lt=day_bounds(end)[1],
    ).count()
    web_regs = UserRegistrationAttribution.objects.filter(
        registration_source=RegistrationSource.WEB_APP,
        registered_at__gte=day_bounds(start)[0],
        registered_at__lt=day_bounds(end)[1],
    ).count()
    prev_mobile = UserRegistrationAttribution.objects.filter(
        registration_source=RegistrationSource.MOBILE_APP,
        registered_at__gte=day_bounds(prev_start)[0],
        registered_at__lt=day_bounds(prev_end)[1],
    ).count()
    prev_web = UserRegistrationAttribution.objects.filter(
        registration_source=RegistrationSource.WEB_APP,
        registered_at__gte=day_bounds(prev_start)[0],
        registered_at__lt=day_bounds(prev_end)[1],
    ).count()

    installations = UserDeviceInstallation.objects.count()
    active_today_start, active_today_end = day_bounds(business_today())
    active_users_today = (
        UserActivityEvent.objects.filter(
            counts_as_active=True,
            occurred_at__gte=active_today_start,
            occurred_at__lt=active_today_end,
            customer_id__isnull=False,
        )
        .values('customer_id')
        .distinct()
        .count()
    )

    dau = _sum_field(cur, 'dau')
    prev_dau = _sum_field(prev, 'dau')
    # WAU/MAU approximated from distinct active customers in rolling windows ending at end.
    wau_start = end - timedelta(days=6)
    mau_start = end - timedelta(days=29)
    wau = (
        UserActivityEvent.objects.filter(
            counts_as_active=True,
            occurred_at__gte=day_bounds(wau_start)[0],
            occurred_at__lt=day_bounds(end)[1],
            customer_id__isnull=False,
        )
        .values('customer_id')
        .distinct()
        .count()
    )
    mau = (
        UserActivityEvent.objects.filter(
            counts_as_active=True,
            occurred_at__gte=day_bounds(mau_start)[0],
            occurred_at__lt=day_bounds(end)[1],
            customer_id__isnull=False,
        )
        .values('customer_id')
        .distinct()
        .count()
    )
    prev_wau = (
        UserActivityEvent.objects.filter(
            counts_as_active=True,
            occurred_at__gte=day_bounds(prev_end - timedelta(days=6))[0],
            occurred_at__lt=day_bounds(prev_end)[1],
            customer_id__isnull=False,
        )
        .values('customer_id')
        .distinct()
        .count()
    )
    prev_mau = (
        UserActivityEvent.objects.filter(
            counts_as_active=True,
            occurred_at__gte=day_bounds(prev_end - timedelta(days=29))[0],
            occurred_at__lt=day_bounds(prev_end)[1],
            customer_id__isnull=False,
        )
        .values('customer_id')
        .distinct()
        .count()
    )

    returning = _sum_field(cur, 'returning_active_users')
    prev_returning = _sum_field(prev, 'returning_active_users')
    inactive = UserDeviceInstallation.objects.filter(
        status=InstallationStatus.INACTIVE
    ).count()
    possibly = UserDeviceInstallation.objects.filter(
        status=InstallationStatus.POSSIBLY_UNINSTALLED
    ).count()

    # Sum of daily DAU is user-days; WAU/MAU above are unique users in window.
    user_days = dau
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'previous_period': {
            'from': prev_start.isoformat(),
            'to': prev_end.isoformat(),
        },
        'last_aggregated_at': _last_aggregated_at(),
        'kpis': {
            'total_registered_users': _kpi(total_registered, prev_registered),
            'registrations_mobile': _kpi(mobile_regs, prev_mobile),
            'registrations_web': _kpi(web_regs, prev_web),
            'installations': _kpi(installations, installations),
            'active_users_today': _kpi(active_users_today, active_users_today),
            'dau': _kpi(dau, prev_dau),
            'wau': _kpi(wau, prev_wau),
            'mau': _kpi(mau, prev_mau),
            'user_days': _kpi(user_days, prev_dau),
            'returning_users': _kpi(returning, prev_returning),
            'inactive_installations': _kpi(inactive, inactive),
            'possibly_uninstalled': _kpi(possibly, possibly),
        },
        'semantics': {
            'dau': 'Sum of daily unique active customers (user-days) from aggregates.',
            'wau': 'Unique active customers in the 7-day window ending at period end.',
            'mau': 'Unique active customers in the 30-day window ending at period end.',
            'user_days': 'Same numeric basis as period DAU sum; distinct from WAU/MAU uniqueness.',
        },
    }


def build_registration_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['registration'])
    start, end = resolve_date_range(params)
    qs = UserRegistrationAttribution.objects.filter(
        registered_at__gte=day_bounds(start)[0],
        registered_at__lt=day_bounds(end)[1],
    )
    source = (params.get('registration_source') or '').strip().lower()
    if source:
        qs = qs.filter(registration_source=source)

    by_source = {
        row['registration_source']: row['c']
        for row in qs.values('registration_source').annotate(c=Count('id'))
    }
    series = []
    day = start
    while day <= end:
        day_qs = qs.filter(
            registered_at__gte=day_bounds(day)[0],
            registered_at__lt=day_bounds(day)[1],
        )
        series.append(
            {
                'date': day.isoformat(),
                'mobile_app': day_qs.filter(
                    registration_source=RegistrationSource.MOBILE_APP
                ).count(),
                'web_app': day_qs.filter(
                    registration_source=RegistrationSource.WEB_APP
                ).count(),
                'unknown': day_qs.filter(
                    registration_source=RegistrationSource.UNKNOWN
                ).count(),
            }
        )
        day += timedelta(days=1)
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'by_source': by_source,
        'series': series,
    }


def build_platform_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['platform'])
    start, end = resolve_date_range(params)
    events = UserActivityEvent.objects.filter(
        counts_as_active=True,
        occurred_at__gte=day_bounds(start)[0],
        occurred_at__lt=day_bounds(end)[1],
    )
    events = _filter_platform(events, params)
    platform_counts = {
        row['platform']: row['c']
        for row in events.values('platform').annotate(c=Count('id'))
    }
    sessions = AnalyticsSession.objects.filter(
        started_at__gte=day_bounds(start)[0],
        started_at__lt=day_bounds(end)[1],
    )
    sessions = _filter_platform(sessions, params)
    avg_duration = sessions.exclude(duration_seconds__isnull=True).aggregate(
        avg=Avg('duration_seconds')
    )['avg']
    versions = {
        row['app_version'] or 'unknown': row['c']
        for row in events.exclude(app_version='')
        .values('app_version')
        .annotate(c=Count('id'))
        .order_by('-c')[:20]
    }
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'platform_counts': platform_counts,
        'session_count': sessions.count(),
        'avg_session_seconds': float(avg_duration or 0),
        'app_version_counts': versions,
    }


def build_installation_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['installations'])
    start, end = resolve_date_range(params)
    qs = UserDeviceInstallation.objects.all()
    qs = _filter_platform(qs, params)
    by_status = {
        row['status']: row['c'] for row in qs.values('status').annotate(c=Count('id'))
    }
    first_opens = qs.filter(
        first_seen_at__gte=day_bounds(start)[0],
        first_seen_at__lt=day_bounds(end)[1],
    ).count()
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'first_opens': first_opens,
        'by_status': {
            'active': by_status.get(InstallationStatus.ACTIVE, 0),
            'inactive': by_status.get(InstallationStatus.INACTIVE, 0),
            'possibly_uninstalled': by_status.get(
                InstallationStatus.POSSIBLY_UNINSTALLED, 0
            ),
            'confirmed_removal': by_status.get(InstallationStatus.CONFIRMED_REMOVAL, 0),
            'unknown': by_status.get(InstallationStatus.UNKNOWN, 0),
        },
    }


def build_engagement_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['engagement'])
    start, end = resolve_date_range(params)
    rows = list(
        _aggregates_between(start, end)
        .order_by('date')
        .values(
            'date',
            'dau',
            'new_active_users',
            'returning_active_users',
            'sessions',
            'avg_session_seconds',
        )
    )
    for row in rows:
        row['date'] = row['date'].isoformat()
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'series': rows,
    }


def build_feature_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['features'])
    start, end = resolve_date_range(params)
    qs = UserActivityEvent.objects.filter(
        counts_as_active=True,
        occurred_at__gte=day_bounds(start)[0],
        occurred_at__lt=day_bounds(end)[1],
    )
    qs = _filter_platform(qs, params)
    event_name = (params.get('event_name') or '').strip()
    if event_name:
        qs = qs.filter(event_name=event_name)
    features = [
        {
            'event_name': row['event_name'],
            'events': row['events'],
            'users': row['users'],
        }
        for row in qs.values('event_name')
        .annotate(events=Count('id'), users=Count('customer_id', distinct=True))
        .order_by('-events')[:50]
    ]
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'features': features,
    }


def build_funnel_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['funnel'])
    _validate_segment(params)
    start, end = resolve_date_range(params)
    funnel_name = (params.get('funnel') or 'acquisition').strip().lower()
    if funnel_name not in NAMED_FUNNELS and funnel_name != 'legacy':
        raise ValidationError(
            {
                'funnel': [
                    'Unsupported funnel. Allowed: '
                    + ', '.join(sorted([*NAMED_FUNNELS.keys(), 'legacy']))
                    + '.'
                ]
            }
        )

    if funnel_name == 'legacy':
        stage_names = FUNNEL_STAGES
        optional: tuple[str, ...] = ()
        attempt_starts: tuple[str, ...] = ('subscribe_started',)
        completion_event = 'subscription_completed'
        label = 'Legacy acquisition funnel'
    else:
        definition = NAMED_FUNNELS[funnel_name]
        stage_names = definition['required']
        optional = definition.get('optional') or ()
        attempt_starts = definition.get('attempt_start_events') or ()
        completion_event = definition.get('completion_event') or stage_names[-1]
        label = definition.get('label') or funnel_name

    range_start, range_end = day_bounds(start)[0], day_bounds(end)[1]
    stages = []
    previous_count = None
    for stage in stage_names:
        qs = UserActivityEvent.objects.filter(
            event_name=stage,
            occurred_at__gte=range_start,
            occurred_at__lt=range_end,
            customer_id__isnull=False,
        )
        qs = _apply_event_common_filters(qs, params)
        count = qs.values('customer_id').distinct().count()
        drop_off = None
        if previous_count is not None and previous_count > 0:
            drop_off = round(((previous_count - count) / previous_count) * 100.0, 2)
        if not stages:
            conversion_display = 100.0 if count else None
        else:
            first = stages[0]['users']
            conversion_display = (
                round((count / first) * 100.0, 2) if first else None
            )
        stages.append(
            {
                'stage': stage,
                'required': True,
                'users': count,
                'drop_off_pct_from_previous': drop_off,
                'conversion_pct_from_first': conversion_display,
            }
        )
        previous_count = count

    optional_stages = []
    for stage in optional:
        qs = UserActivityEvent.objects.filter(
            event_name=stage,
            occurred_at__gte=range_start,
            occurred_at__lt=range_end,
            customer_id__isnull=False,
        )
        qs = _apply_event_common_filters(qs, params)
        optional_stages.append(
            {
                'stage': stage,
                'required': False,
                'users': qs.values('customer_id').distinct().count(),
            }
        )

    # Attempts via non-empty flow_id on attempt-start events.
    attempt_qs = UserActivityEvent.objects.filter(
        event_name__in=attempt_starts,
        occurred_at__gte=range_start,
        occurred_at__lt=range_end,
    ).exclude(flow_id='')
    attempt_qs = _apply_event_common_filters(attempt_qs, params)
    attempt_flow_ids = set(attempt_qs.values_list('flow_id', flat=True).distinct())
    completed_flows = set(
        UserActivityEvent.objects.filter(
            event_name=completion_event,
            flow_id__in=attempt_flow_ids,
            occurred_at__gte=range_start,
            occurred_at__lt=range_end + timedelta(hours=FUNNEL_CONVERSION_WINDOW_HOURS),
        )
        .exclude(flow_id='')
        .values_list('flow_id', flat=True)
        .distinct()
    )
    abandoned_flows = attempt_flow_ids - completed_flows

    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'funnel': funnel_name,
        'label': label,
        'conversion_window_hours': FUNNEL_CONVERSION_WINDOW_HOURS,
        'stages': stages,
        'optional_stages': optional_stages,
        'attempts': {
            'unique_users': attempt_qs.values('customer_id').distinct().count(),
            'flow_count': len(attempt_flow_ids),
            'completed_flows': len(completed_flows),
            'abandoned_flows': len(abandoned_flows),
        },
        'available_funnels': sorted([*NAMED_FUNNELS.keys(), 'legacy']),
    }


def build_retention_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['retention'])
    start, end = resolve_date_range(params)
    qs = RetentionCohortAggregate.objects.filter(
        cohort_date__gte=start, cohort_date__lte=end
    )
    source = (params.get('registration_source') or '').strip().lower()
    if source:
        qs = qs.filter(registration_source=source)
    cohorts = [
        {
            'cohort_date': row.cohort_date.isoformat(),
            'registration_source': row.registration_source,
            'cohort_size': row.cohort_size,
            'day_1': row.day_1,
            'day_7': row.day_7,
            'day_30': row.day_30,
            'day_1_rate': round((row.day_1 / row.cohort_size) * 100, 2)
            if row.cohort_size
            else None,
            'day_7_rate': round((row.day_7 / row.cohort_size) * 100, 2)
            if row.cohort_size
            else None,
            'day_30_rate': round((row.day_30 / row.cohort_size) * 100, 2)
            if row.cohort_size
            else None,
        }
        for row in qs.order_by('cohort_date')
    ]
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'cohorts': cohorts,
    }


def build_event_explorer(params) -> dict[str, Any]:
    """Paginated raw-event explorer (caller applies DRF pagination on queryset)."""
    reject_unknown_query_params(params, SECTION_ALLOWLIST['explorer'])
    _validate_segment(params)
    start, end = resolve_date_range(params)
    qs = UserActivityEvent.objects.filter(
        occurred_at__gte=day_bounds(start)[0],
        occurred_at__lt=day_bounds(end)[1],
    ).select_related('customer', 'session')
    qs = _apply_event_common_filters(qs, params)

    customer_public_id = (params.get('customer_public_id') or '').strip()
    if customer_public_id:
        qs = qs.filter(customer__public_id=customer_public_id)

    event_name = (params.get('event_name') or '').strip()
    if event_name:
        qs = qs.filter(event_name=event_name)

    category = (params.get('event_category') or '').strip().lower()
    if category:
        names = [
            name
            for name, definition in EVENT_DEFINITIONS.items()
            if definition.category == category
        ]
        qs = qs.filter(event_name__in=names)

    session_key = (params.get('session_key') or params.get('session_id') or '').strip()
    if session_key:
        qs = qs.filter(session__session_key=session_key)

    flow_id = (params.get('flow_id') or '').strip()
    if flow_id:
        qs = qs.filter(flow_id=flow_id)

    event_source = (params.get('event_source') or '').strip().lower()
    if event_source:
        if event_source not in EventSource.values:
            raise ValidationError(
                {'event_source': ['Must be client or server.']}
            )
        qs = qs.filter(event_source=event_source)

    ordering = (params.get('ordering') or '-occurred_at').strip()
    if ordering not in {'occurred_at', '-occurred_at', 'received_at', '-received_at'}:
        raise ValidationError(
            {'ordering': ['Allowed: occurred_at, -occurred_at, received_at, -received_at.']}
        )
    qs = qs.order_by(ordering, '-id')
    return qs


def serialize_explorer_item(event: UserActivityEvent) -> dict[str, Any]:
    safe_props = _safe_properties(event.properties)
    return {
        'event_id': str(event.event_id),
        'event_name': event.event_name,
        'event_category': event_category(event.event_name),
        'event_source': event.event_source,
        'platform': event.platform,
        'environment': event.environment or '',
        'flow_id': event.flow_id or '',
        'occurred_at': event.occurred_at.isoformat(),
        'received_at': event.received_at.isoformat() if event.received_at else None,
        'counts_as_active': event.counts_as_active,
        'app_version': event.app_version,
        'os_name': event.os_name,
        'device_type': event.device_type,
        'customer_public_id': str(event.customer.public_id) if event.customer_id else None,
        'session_key': event.session.session_key if event.session_id else None,
        'anonymous_id': event.anonymous_id or '',
        'properties': safe_props,
    }


def build_package_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['packages'])
    _validate_segment(params)
    start, end = resolve_date_range(params)
    range_start, range_end = day_bounds(start)[0], day_bounds(end)[1]
    package_events = (
        'package_card_impression',
        'package_view',
        'package_menu_viewed',
        'subscribe_clicked',
        'subscribe_started',
        'subscription_completed',
    )
    qs = UserActivityEvent.objects.filter(
        event_name__in=package_events,
        occurred_at__gte=range_start,
        occurred_at__lt=range_end,
    )
    qs = _apply_event_common_filters(qs, params)
    package_filter = (params.get('package_id') or '').strip()

    # Group by properties.package_id / package_public_id when present.
    rows: dict[str, dict[str, Any]] = {}
    for event in qs.only('event_name', 'customer_id', 'flow_id', 'properties').iterator(
        chunk_size=1000
    ):
        props = event.properties or {}
        package_id = str(
            props.get('package_id')
            or props.get('package_public_id')
            or props.get('package_slug')
            or 'unknown'
        )
        if package_filter and package_id != package_filter:
            continue
        bucket = rows.setdefault(
            package_id,
            {
                'package_id': package_id,
                'impressions': 0,
                'viewers': set(),
                'detail_views': 0,
                'menu_views': 0,
                'subscribe_clicks': 0,
                'subscribe_starts': 0,
                'subscription_successes': 0,
                'attempt_flows': set(),
                'completed_flows': set(),
            },
        )
        if event.event_name == 'package_card_impression':
            bucket['impressions'] += 1
        elif event.event_name == 'package_view':
            bucket['detail_views'] += 1
            if event.customer_id:
                bucket['viewers'].add(event.customer_id)
        elif event.event_name == 'package_menu_viewed':
            bucket['menu_views'] += 1
        elif event.event_name == 'subscribe_clicked':
            bucket['subscribe_clicks'] += 1
            if event.flow_id:
                bucket['attempt_flows'].add(event.flow_id)
        elif event.event_name == 'subscribe_started':
            bucket['subscribe_starts'] += 1
            if event.flow_id:
                bucket['attempt_flows'].add(event.flow_id)
        elif event.event_name == 'subscription_completed':
            bucket['subscription_successes'] += 1
            if event.flow_id:
                bucket['completed_flows'].add(event.flow_id)

    packages = []
    for bucket in rows.values():
        viewers = len(bucket['viewers'])
        attempts = len(bucket['attempt_flows'])
        completed = len(bucket['completed_flows'])
        packages.append(
            {
                'package_id': bucket['package_id'],
                'impressions': bucket['impressions'],
                'unique_viewers': viewers,
                'detail_views': bucket['detail_views'],
                'menu_views': bucket['menu_views'],
                'subscribe_clicks': bucket['subscribe_clicks'],
                'subscribe_starts': bucket['subscribe_starts'],
                'subscription_successes': bucket['subscription_successes'],
                'attempt_flows': attempts,
                'abandoned_flows': max(attempts - completed, 0),
                'view_to_subscribe_rate': round(
                    (bucket['subscribe_clicks'] / bucket['detail_views']) * 100.0, 2
                )
                if bucket['detail_views']
                else None,
                'subscribe_to_success_rate': round(
                    (bucket['subscription_successes'] / bucket['subscribe_starts'])
                    * 100.0,
                    2,
                )
                if bucket['subscribe_starts']
                else None,
            }
        )
    packages.sort(key=lambda row: row['detail_views'], reverse=True)
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'packages': packages[:100],
    }


def build_screen_analytics(params) -> dict[str, Any]:
    reject_unknown_query_params(params, SECTION_ALLOWLIST['screens'])
    _validate_segment(params)
    start, end = resolve_date_range(params)
    range_start, range_end = day_bounds(start)[0], day_bounds(end)[1]
    views = UserActivityEvent.objects.filter(
        event_name__in=('screen_view', 'page_view', 'home_viewed'),
        occurred_at__gte=range_start,
        occurred_at__lt=range_end,
    )
    views = _apply_event_common_filters(views, params)

    screen_rows: dict[str, dict[str, Any]] = {}
    for event in views.only('event_name', 'customer_id', 'properties').iterator(
        chunk_size=1000
    ):
        props = event.properties or {}
        screen = str(
            props.get('screen') or props.get('path') or props.get('route') or 'unknown'
        )
        bucket = screen_rows.setdefault(
            screen,
            {
                'screen': screen,
                'views': 0,
                'visitors': set(),
                'previous': {},
                'scroll_depth_counts': {25: 0, 50: 0, 75: 0, 100: 0},
            },
        )
        bucket['views'] += 1
        if event.customer_id:
            bucket['visitors'].add(event.customer_id)
        prev = props.get('previous_screen')
        if prev:
            bucket['previous'][str(prev)] = bucket['previous'].get(str(prev), 0) + 1

    scroll_qs = UserActivityEvent.objects.filter(
        event_name='scroll_depth',
        occurred_at__gte=range_start,
        occurred_at__lt=range_end,
    )
    scroll_qs = _apply_event_common_filters(scroll_qs, params)
    for event in scroll_qs.only('properties').iterator(chunk_size=1000):
        props = event.properties or {}
        screen = str(props.get('screen') or 'unknown')
        depth = props.get('scroll_pct') or props.get('depth_pct')
        try:
            depth_int = int(depth)
        except (TypeError, ValueError):
            continue
        if screen not in screen_rows:
            screen_rows[screen] = {
                'screen': screen,
                'views': 0,
                'visitors': set(),
                'previous': {},
                'scroll_depth_counts': {25: 0, 50: 0, 75: 0, 100: 0},
            }
        if depth_int in screen_rows[screen]['scroll_depth_counts']:
            screen_rows[screen]['scroll_depth_counts'][depth_int] += 1

    screens = []
    for bucket in screen_rows.values():
        top_previous = sorted(
            bucket['previous'].items(), key=lambda item: item[1], reverse=True
        )[:5]
        screens.append(
            {
                'screen': bucket['screen'],
                'views': bucket['views'],
                'unique_visitors': len(bucket['visitors']),
                'scroll_depth': bucket['scroll_depth_counts'],
                'top_previous_screens': [
                    {'screen': name, 'count': count} for name, count in top_previous
                ],
            }
        )
    screens.sort(key=lambda row: row['views'], reverse=True)
    return {
        'period': {'from': start.isoformat(), 'to': end.isoformat()},
        'screens': screens[:100],
    }


def _safe_properties(properties: dict | None) -> dict[str, Any]:
    return {
        k: v
        for k, v in (properties or {}).items()
        if str(k).lower() not in SENSITIVE_PROPERTY_KEYS
    }


CSV_BUILDERS = {
    'registration': build_registration_analytics,
    'platform': build_platform_analytics,
    'installations': build_installation_analytics,
    'engagement': build_engagement_analytics,
    'features': build_feature_analytics,
    'funnel': build_funnel_analytics,
    'retention': build_retention_analytics,
    'packages': build_package_analytics,
    'screens': build_screen_analytics,
}


def csv_export(dataset: str, params) -> HttpResponse:
    if dataset not in CSV_BUILDERS:
        raise ValidationError(
            {
                'dataset': [
                    f'Unsupported dataset. Allowed: {", ".join(sorted(CSV_BUILDERS))}.'
                ]
            }
        )
    # Builders use allowlisted filters; drop export-only keys first.
    filtered = {
        key: value
        for key, value in params.items()
        if key != 'dataset'
    }
    payload = CSV_BUILDERS[dataset](filtered)
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    if dataset == 'registration':
        writer.writerow(['date', 'mobile_app', 'web_app', 'unknown'])
        for row in payload['series']:
            writer.writerow(
                [row['date'], row['mobile_app'], row['web_app'], row['unknown']]
            )
    elif dataset == 'funnel':
        writer.writerow(
            ['stage', 'users', 'drop_off_pct_from_previous', 'conversion_pct_from_first']
        )
        for row in payload['stages']:
            writer.writerow(
                [
                    row['stage'],
                    row['users'],
                    row['drop_off_pct_from_previous'],
                    row['conversion_pct_from_first'],
                ]
            )
    elif dataset == 'features':
        writer.writerow(['event_name', 'events', 'users'])
        for row in payload['features']:
            writer.writerow([row['event_name'], row['events'], row['users']])
    elif dataset == 'engagement':
        writer.writerow(
            [
                'date',
                'dau',
                'new_active_users',
                'returning_active_users',
                'sessions',
                'avg_session_seconds',
            ]
        )
        for row in payload['series']:
            writer.writerow(
                [
                    row['date'],
                    row['dau'],
                    row['new_active_users'],
                    row['returning_active_users'],
                    row['sessions'],
                    row['avg_session_seconds'],
                ]
            )
    elif dataset == 'retention':
        writer.writerow(
            [
                'cohort_date',
                'registration_source',
                'cohort_size',
                'day_1',
                'day_7',
                'day_30',
            ]
        )
        for row in payload['cohorts']:
            writer.writerow(
                [
                    row['cohort_date'],
                    row['registration_source'],
                    row['cohort_size'],
                    row['day_1'],
                    row['day_7'],
                    row['day_30'],
                ]
            )
    elif dataset == 'packages':
        writer.writerow(
            [
                'package_id',
                'impressions',
                'unique_viewers',
                'detail_views',
                'menu_views',
                'subscribe_clicks',
                'subscribe_starts',
                'subscription_successes',
                'attempt_flows',
                'abandoned_flows',
                'view_to_subscribe_rate',
                'subscribe_to_success_rate',
            ]
        )
        for row in payload['packages']:
            writer.writerow(
                [
                    row['package_id'],
                    row['impressions'],
                    row['unique_viewers'],
                    row['detail_views'],
                    row['menu_views'],
                    row['subscribe_clicks'],
                    row['subscribe_starts'],
                    row['subscription_successes'],
                    row['attempt_flows'],
                    row['abandoned_flows'],
                    row['view_to_subscribe_rate'],
                    row['subscribe_to_success_rate'],
                ]
            )
    elif dataset == 'screens':
        writer.writerow(
            ['screen', 'views', 'unique_visitors', 'scroll_25', 'scroll_50', 'scroll_75', 'scroll_100']
        )
        for row in payload['screens']:
            depth = row.get('scroll_depth') or {}
            writer.writerow(
                [
                    row['screen'],
                    row['views'],
                    row['unique_visitors'],
                    depth.get(25, 0),
                    depth.get(50, 0),
                    depth.get(75, 0),
                    depth.get(100, 0),
                ]
            )
    else:
        # platform / installations — flatten top-level counts
        writer.writerow(['key', 'value'])
        for key, value in payload.items():
            if key == 'period':
                continue
            if isinstance(value, dict):
                for nested_key, nested_value in value.items():
                    writer.writerow([f'{key}.{nested_key}', nested_value])
            else:
                writer.writerow([key, value])

    response = HttpResponse(buffer.getvalue(), content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="analytics-{dataset}.csv"'
    return response


def _get_customer(public_id) -> CustomerProfile:
    customer = (
        CustomerProfile.objects.select_related('user', 'registration_attribution')
        .filter(public_id=public_id)
        .first()
    )
    if customer is None:
        raise NotFound('Customer not found.')
    return customer


def build_customer_product_summary(public_id) -> dict[str, Any]:
    customer = _get_customer(public_id)
    attr = getattr(customer, 'registration_attribution', None)
    events = UserActivityEvent.objects.filter(customer=customer, counts_as_active=True)
    sessions = AnalyticsSession.objects.filter(customer=customer)
    first_activity = events.order_by('occurred_at').values_list('occurred_at', flat=True).first()
    last_activity = events.order_by('-occurred_at').values_list('occurred_at', flat=True).first()
    active_days = (
        events.annotate()
        .dates('occurred_at', 'day', order='ASC')
    )
    # dates() returns list-like QuerySet of dates
    active_day_count = len(list(active_days))
    avg_duration = sessions.exclude(duration_seconds__isnull=True).aggregate(
        avg=Avg('duration_seconds')
    )['avg']
    platform_rows = list(
        events.values('platform').annotate(c=Count('id')).order_by('-c')
    )
    most_used = platform_rows[0]['platform'] if platform_rows else None
    last_platform = (
        events.order_by('-occurred_at').values_list('platform', flat=True).first()
    )
    installations = UserDeviceInstallation.objects.filter(customer=customer)
    source_display = registration_source_display(attr)
    return {
        'customer_public_id': str(customer.public_id),
        # Raw stored value (or unknown when no row). Display uses Legacy vs Unknown.
        'registration_source': attr.registration_source if attr else 'unknown',
        'registration_source_display': source_display,
        'registered_at': attr.registered_at.isoformat() if attr else None,
        'first_activity_at': first_activity.isoformat() if first_activity else None,
        'last_active_at': last_activity.isoformat() if last_activity else None,
        'total_active_days': active_day_count,
        'total_sessions': sessions.count(),
        'avg_session_seconds': float(avg_duration or 0),
        'most_used_platform': most_used,
        'last_used_platform': last_platform,
        'installation_count': installations.count(),
        'installation_status_counts': {
            row['status']: row['c']
            for row in installations.values('status').annotate(c=Count('id'))
        },
    }


def build_customer_installations(public_id) -> dict[str, Any]:
    customer = _get_customer(public_id)
    rows = []
    for inst in UserDeviceInstallation.objects.filter(customer=customer).order_by(
        '-last_seen_at'
    ):
        rows.append(
            {
                'installation_id': str(inst.installation_id),
                'platform': inst.platform,
                'device_type': inst.device_type,
                'os_name': inst.os_name,
                'os_version': inst.os_version,
                'app_version': inst.app_version,
                'status': inst.status,
                'first_seen_at': inst.first_seen_at.isoformat(),
                'last_seen_at': inst.last_seen_at.isoformat(),
                'confirmed_removal_at': inst.confirmed_removal_at.isoformat()
                if inst.confirmed_removal_at
                else None,
                'removal_signal_source': inst.removal_signal_source or None,
            }
        )
    return {
        'customer_public_id': str(customer.public_id),
        'installations': rows,
    }


def customer_activity_timeline_queryset(public_id):
    customer = _get_customer(public_id)
    return (
        UserActivityEvent.objects.filter(customer=customer)
        .order_by('occurred_at', 'id')
        .only(
            'event_id',
            'event_name',
            'event_source',
            'platform',
            'occurred_at',
            'properties',
            'counts_as_active',
            'app_version',
        )
    )


def serialize_timeline_item(event: UserActivityEvent) -> dict[str, Any]:
    return {
        'event_id': str(event.event_id),
        'event_name': event.event_name,
        'event_source': event.event_source,
        'platform': event.platform,
        'occurred_at': event.occurred_at.isoformat(),
        'counts_as_active': event.counts_as_active,
        'app_version': event.app_version,
        'flow_id': getattr(event, 'flow_id', '') or '',
        'environment': getattr(event, 'environment', '') or '',
        'properties': _safe_properties(event.properties),
    }
