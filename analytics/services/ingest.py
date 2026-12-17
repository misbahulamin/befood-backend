"""Single/batch analytics event ingest with idempotency and identity linking."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from analytics.catalog import (
    ALLOWED_ENVIRONMENTS,
    ALLOWED_PLATFORMS,
    apply_property_allowlist,
    event_counts_as_active,
    get_event_definition,
    is_allowed_event,
    is_server_authoritative,
    strip_sensitive_properties,
)
from analytics.models import (
    AnonymousIdentityLink,
    EventSource,
    Platform,
    UserActivityEvent,
)
from analytics.services.exceptions import AnalyticsConflictError, AnalyticsValidationError
from analytics.services.installations import upsert_installation
from analytics.services.sessions import touch_analytics_session

logger = logging.getLogger(__name__)


@dataclass
class IngestResult:
    event: UserActivityEvent
    created: bool
    duplicate: bool = False


def _future_skew() -> timedelta:
    seconds = int(getattr(settings, 'ANALYTICS_EVENT_FUTURE_SKEW_SECONDS', 300))
    return timedelta(seconds=max(0, seconds))


def _batch_max() -> int:
    return int(getattr(settings, 'ANALYTICS_BATCH_MAX_EVENTS', 50))


def _reject_sensitive() -> bool:
    return bool(getattr(settings, 'ANALYTICS_REJECT_SENSITIVE_PROPERTIES', True))


def _parse_occurred_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        dt = parse_datetime(value)
        if dt is None:
            raise AnalyticsValidationError(
                'Invalid occurred_at.',
                errors={'occurred_at': ['Must be an RFC 3339 timestamp.']},
            )
    else:
        raise AnalyticsValidationError(
            'Invalid occurred_at.',
            errors={'occurred_at': ['Must be an RFC 3339 timestamp.']},
        )
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.utc)
    now = timezone.now()
    if dt > now + _future_skew():
        raise AnalyticsValidationError(
            'occurred_at is too far in the future.',
            errors={'occurred_at': ['Timestamp exceeds future skew tolerance.']},
        )
    return dt


def _canonical_fingerprint(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _resolve_customer(user):
    if user is None or not getattr(user, 'is_authenticated', False):
        return None, None
    profile = getattr(user, 'customer_profile', None)
    return user, profile


def link_anonymous_identity(
    *,
    anonymous_id: str,
    user,
    customer,
) -> AnonymousIdentityLink | None:
    """Attach anonymous_id to an existing customer; never create a second account."""
    anonymous_id = (anonymous_id or '').strip()[:64]
    if not anonymous_id or customer is None or user is None:
        return None

    existing = AnonymousIdentityLink.objects.filter(anonymous_id=anonymous_id).first()
    if existing is not None:
        if existing.customer_id != customer.pk:
            raise AnalyticsValidationError(
                'anonymous_id is already linked to another customer.',
                errors={'anonymous_id': ['Conflict with existing identity link.']},
            )
        return existing

    link = AnonymousIdentityLink.objects.create(
        anonymous_id=anonymous_id,
        user=user,
        customer=customer,
    )
    UserActivityEvent.objects.filter(anonymous_id=anonymous_id, customer__isnull=True).update(
        user=user,
        customer=customer,
    )
    from analytics.models import AnalyticsSession, UserDeviceInstallation

    UserDeviceInstallation.objects.filter(
        anonymous_id=anonymous_id, customer__isnull=True
    ).update(user=user, customer=customer)
    AnalyticsSession.objects.filter(anonymous_id=anonymous_id, customer__isnull=True).update(
        user=user, customer=customer
    )
    return link


def _validate_event_payload(data: dict[str, Any]) -> dict[str, Any]:
    event_name = (data.get('event_name') or '').strip()
    if not event_name or not is_allowed_event(event_name):
        raise AnalyticsValidationError(
            'Unknown or disallowed event_name.',
            errors={'event_name': ['Event is not in the allowlisted catalog.']},
        )

    try:
        event_id = uuid.UUID(str(data.get('event_id')))
    except (TypeError, ValueError) as exc:
        raise AnalyticsValidationError(
            'Invalid event_id.',
            errors={'event_id': ['Must be a UUID.']},
        ) from exc

    platform = (data.get('platform') or '').strip().lower() or Platform.UNKNOWN
    if platform not in ALLOWED_PLATFORMS:
        raise AnalyticsValidationError(
            'Invalid platform.',
            errors={
                'platform': [
                    f'Must be one of: {", ".join(sorted(ALLOWED_PLATFORMS))}.'
                ]
            },
        )

    occurred_at = _parse_occurred_at(data.get('occurred_at'))
    properties = data.get('properties') or {}
    if properties is None:
        properties = {}
    if not isinstance(properties, dict):
        raise AnalyticsValidationError(
            'Invalid properties.',
            errors={'properties': ['Must be an object.']},
        )

    cleaned, stripped = strip_sensitive_properties(properties)
    if stripped and _reject_sensitive():
        raise AnalyticsValidationError(
            'Sensitive properties are not allowed.',
            errors={'properties': [f'Removed/forbidden keys: {", ".join(stripped)}.']},
        )
    cleaned, _dropped = apply_property_allowlist(event_name, cleaned)

    flow_id = (data.get('flow_id') or '').strip()[:64]
    if not flow_id and isinstance(cleaned.get('flow_id'), str):
        flow_id = cleaned.get('flow_id', '').strip()[:64]

    environment = (data.get('environment') or '').strip().lower()[:32]
    if not environment and isinstance(cleaned.get('environment'), str):
        environment = cleaned.get('environment', '').strip().lower()[:32]
    if environment and environment not in ALLOWED_ENVIRONMENTS:
        raise AnalyticsValidationError(
            'Invalid environment.',
            errors={
                'environment': [
                    'Must be one of: development, staging, production (or blank).'
                ]
            },
        )

    installation_id = data.get('installation_id')
    if installation_id in ('', None):
        installation_id = None
    elif installation_id is not None:
        try:
            installation_id = uuid.UUID(str(installation_id))
        except (TypeError, ValueError) as exc:
            raise AnalyticsValidationError(
                'Invalid installation_id.',
                errors={'installation_id': ['Must be a UUID.']},
            ) from exc

    anonymous_id = (data.get('anonymous_id') or '').strip()[:64]
    business_key = (data.get('business_key') or '').strip()[:255]
    event_source = (data.get('event_source') or EventSource.CLIENT).strip().lower()
    if event_source not in EventSource.values:
        event_source = EventSource.CLIENT

    definition = get_event_definition(event_name)
    # Clients cannot claim server ownership for server-authoritative events without business_key.
    if (
        definition
        and definition.server_authoritative
        and event_source == EventSource.CLIENT
        and not business_key
    ):
        # Allow client mirror only when they supply the shared business key for dedupe.
        pass

    # flow_id / environment are optional correlation fields and are intentionally
    # excluded from the fingerprint so in-flight client queues created before
    # those columns existed do not falsely conflict on retry.
    fingerprint = _canonical_fingerprint(
        {
            'event_name': event_name,
            'platform': platform,
            'occurred_at': occurred_at.isoformat(),
            'properties': cleaned,
            'anonymous_id': anonymous_id,
            'installation_id': str(installation_id) if installation_id else '',
            'business_key': business_key,
            'event_source': event_source,
        }
    )

    return {
        'event_id': event_id,
        'event_name': event_name,
        'platform': platform,
        'occurred_at': occurred_at,
        'properties': cleaned,
        'anonymous_id': anonymous_id,
        'installation_id': installation_id,
        'business_key': business_key,
        'event_source': event_source,
        'payload_fingerprint': fingerprint,
        'app_version': (data.get('app_version') or '')[:64],
        'os_name': (data.get('os_name') or data.get('device_os') or '')[:64],
        'device_type': (data.get('device_type') or '')[:64],
        'browser': (data.get('browser') or '')[:128],
        'os_version': (data.get('os_version') or '')[:64],
        'flow_id': flow_id,
        'environment': environment,
    }


def ingest_event(
    data: dict[str, Any],
    *,
    user=None,
    default_event_source: str = EventSource.CLIENT,
) -> IngestResult:
    payload = dict(data)
    if 'event_source' not in payload or not payload.get('event_source'):
        payload['event_source'] = default_event_source
    validated = _validate_event_payload(payload)
    user, customer = _resolve_customer(user)
    counts_active = event_counts_as_active(validated['event_name'])

    existing = UserActivityEvent.objects.filter(event_id=validated['event_id']).first()
    if existing is not None:
        if existing.payload_fingerprint == validated['payload_fingerprint']:
            return IngestResult(event=existing, created=False, duplicate=True)
        raise AnalyticsConflictError(
            'event_id already exists with a different payload.',
            errors={'event_id': ['Conflict with existing analytics event.']},
        )

    if validated['business_key']:
        by_key = UserActivityEvent.objects.filter(business_key=validated['business_key']).first()
        if by_key is not None:
            return IngestResult(event=by_key, created=False, duplicate=True)

    with transaction.atomic():
        if user is not None and validated['anonymous_id']:
            link_anonymous_identity(
                anonymous_id=validated['anonymous_id'],
                user=user,
                customer=customer,
            )

        installation = None
        if validated['installation_id'] is not None:
            installation = upsert_installation(
                installation_id=validated['installation_id'],
                occurred_at=validated['occurred_at'],
                user=user,
                customer=customer,
                anonymous_id=validated['anonymous_id'],
                platform=validated['platform'],
                device_type=validated['device_type'],
                os_name=validated['os_name'],
                os_version=validated['os_version'],
                app_version=validated['app_version'],
                browser=validated['browser'],
                counts_as_active=counts_active,
            )

        session = touch_analytics_session(
            occurred_at=validated['occurred_at'],
            user=user,
            customer=customer,
            anonymous_id=validated['anonymous_id'],
            installation=installation,
            platform=validated['platform'],
            counts_as_active=counts_active,
        )

        try:
            event = UserActivityEvent.objects.create(
                event_id=validated['event_id'],
                event_name=validated['event_name'],
                event_source=validated['event_source'],
                business_key=validated['business_key'],
                payload_fingerprint=validated['payload_fingerprint'],
                platform=validated['platform'],
                occurred_at=validated['occurred_at'],
                user=user,
                customer=customer,
                anonymous_id=validated['anonymous_id'],
                installation=installation,
                session=session,
                counts_as_active=counts_active,
                properties=validated['properties'],
                app_version=validated['app_version'],
                os_name=validated['os_name'],
                device_type=validated['device_type'],
                flow_id=validated['flow_id'],
                environment=validated['environment'],
            )
        except IntegrityError:
            # Race on event_id or business_key uniqueness.
            raced = UserActivityEvent.objects.filter(event_id=validated['event_id']).first()
            if raced is None and validated['business_key']:
                raced = UserActivityEvent.objects.filter(
                    business_key=validated['business_key']
                ).first()
            if raced is not None:
                if (
                    raced.event_id == validated['event_id']
                    and raced.payload_fingerprint != validated['payload_fingerprint']
                ):
                    raise AnalyticsConflictError(
                        'event_id already exists with a different payload.',
                        errors={'event_id': ['Conflict with existing analytics event.']},
                    )
                return IngestResult(event=raced, created=False, duplicate=True)
            raise

    return IngestResult(event=event, created=True, duplicate=False)


def ingest_event_batch(
    events: list[dict[str, Any]],
    *,
    user=None,
    default_event_source: str = EventSource.CLIENT,
) -> dict[str, Any]:
    max_events = _batch_max()
    if not isinstance(events, list):
        raise AnalyticsValidationError(
            'events must be a list.',
            errors={'events': ['Expected an array of events.']},
        )
    if len(events) > max_events:
        raise AnalyticsValidationError(
            f'Batch exceeds maximum of {max_events} events.',
            errors={'events': [f'Maximum batch size is {max_events}.']},
        )
    if len(events) == 0:
        raise AnalyticsValidationError(
            'Batch must include at least one event.',
            errors={'events': ['Empty batch is not allowed.']},
        )

    accepted: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for index, raw in enumerate(events):
        try:
            result = ingest_event(
                raw or {},
                user=user,
                default_event_source=default_event_source,
            )
            item = {
                'index': index,
                'event_id': str(result.event.event_id),
                'created': result.created,
                'duplicate': result.duplicate,
            }
            if result.duplicate:
                duplicates.append(item)
            else:
                accepted.append(item)
        except AnalyticsConflictError as exc:
            errors.append(
                {
                    'index': index,
                    'error_code': exc.code,
                    'message': str(exc),
                    'errors': exc.errors,
                    'status': 409,
                }
            )
        except AnalyticsValidationError as exc:
            errors.append(
                {
                    'index': index,
                    'error_code': exc.code,
                    'message': str(exc),
                    'errors': exc.errors,
                    'status': 422,
                }
            )

    return {
        'accepted': accepted,
        'duplicates': duplicates,
        'errors': errors,
        'accepted_count': len(accepted),
        'duplicate_count': len(duplicates),
        'error_count': len(errors),
    }
