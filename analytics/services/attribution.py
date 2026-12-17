"""Registration attribution capture and freeze helpers."""

from __future__ import annotations

import logging
from typing import Any

from django.utils import timezone

from analytics.catalog import REGISTRATION_SOURCES
from analytics.models import RegistrationSource, UserRegistrationAttribution
from user_management.models import CustomerProfile, PendingCustomerRegistration

logger = logging.getLogger(__name__)

CLIENT_TYPE_TO_SOURCE = {
    'mobile': RegistrationSource.MOBILE_APP,
    'mobile_app': RegistrationSource.MOBILE_APP,
    'android': RegistrationSource.MOBILE_APP,
    'ios': RegistrationSource.MOBILE_APP,
    'web': RegistrationSource.WEB_APP,
    'web_app': RegistrationSource.WEB_APP,
}


def normalize_registration_source(value: str | None) -> str:
    raw = (value or '').strip().lower()
    if not raw:
        return RegistrationSource.UNKNOWN
    mapped = CLIENT_TYPE_TO_SOURCE.get(raw, raw)
    if mapped not in REGISTRATION_SOURCES:
        return RegistrationSource.UNKNOWN
    return mapped


def resolve_registration_source_from_request(request, body_source: str | None = None) -> str:
    """
    Resolve registration source for a signup request.

    Prefer explicit body/header values; fall back to X-Client-Type mapping;
    otherwise `unknown` (never invent mobile_app/web_app for ambiguous clients).
    """
    if body_source:
        resolved = normalize_registration_source(body_source)
        if resolved != RegistrationSource.UNKNOWN:
            return resolved
    if request is not None:
        header_source = request.headers.get('X-Registration-Source')
        if header_source:
            resolved = normalize_registration_source(header_source)
            if resolved != RegistrationSource.UNKNOWN:
                return resolved
        client_type = (request.headers.get('X-Client-Type') or '').strip().lower()
        if client_type:
            resolved = normalize_registration_source(client_type)
            if resolved != RegistrationSource.UNKNOWN:
                return resolved
    return RegistrationSource.UNKNOWN


def extract_attribution_fields(validated_data: dict[str, Any], request=None) -> dict[str, Any]:
    body_source = validated_data.get('registration_source')
    source = resolve_registration_source_from_request(request, body_source)
    return {
        'registration_source': source,
        'utm_source': (validated_data.get('utm_source') or '')[:128],
        'utm_medium': (validated_data.get('utm_medium') or '')[:128],
        'utm_campaign': (validated_data.get('utm_campaign') or '')[:128],
        'utm_term': (validated_data.get('utm_term') or '')[:128],
        'utm_content': (validated_data.get('utm_content') or '')[:128],
        'referral_source': (validated_data.get('referral_source') or '')[:128],
        'first_device_os': (validated_data.get('device_os') or validated_data.get('first_device_os') or '')[
            :64
        ],
        'first_app_version': (
            validated_data.get('app_version') or validated_data.get('first_app_version') or ''
        )[:64],
        'first_browser': (validated_data.get('browser') or validated_data.get('first_browser') or '')[
            :128
        ],
        'first_installation_id': validated_data.get('installation_id')
        or validated_data.get('first_installation_id'),
    }


def merge_pending_attribution(
    existing: PendingCustomerRegistration | None,
    incoming: dict[str, Any],
) -> dict[str, Any]:
    """
    Preserve earliest non-unknown registration_source on re-register.

    Other empty optional fields may be filled from newer payloads.
    """
    merged = dict(incoming)
    if existing is None:
        return merged

    existing_source = normalize_registration_source(getattr(existing, 'registration_source', ''))
    incoming_source = normalize_registration_source(incoming.get('registration_source'))
    if existing_source != RegistrationSource.UNKNOWN:
        merged['registration_source'] = existing_source
    elif incoming_source != RegistrationSource.UNKNOWN:
        merged['registration_source'] = incoming_source
    else:
        merged['registration_source'] = RegistrationSource.UNKNOWN

    for field in (
        'utm_source',
        'utm_medium',
        'utm_campaign',
        'utm_term',
        'utm_content',
        'referral_source',
        'first_device_os',
        'first_app_version',
        'first_browser',
    ):
        existing_value = (getattr(existing, field, None) or '').strip()
        incoming_value = (merged.get(field) or '').strip()
        merged[field] = existing_value or incoming_value

    existing_install = getattr(existing, 'first_installation_id', None)
    if existing_install and not merged.get('first_installation_id'):
        merged['first_installation_id'] = existing_install
    return merged


def freeze_attribution_for_customer(
    customer: CustomerProfile,
    *,
    pending: PendingCustomerRegistration | None = None,
    registration_source: str | None = None,
    registered_at=None,
    **extra,
) -> UserRegistrationAttribution | None:
    """
    Create immutable UserRegistrationAttribution from pending (or explicit) data.

    Safe to call multiple times: returns existing row without mutation.
    Never raises to callers that wrap in try/log for commerce isolation.
    """
    existing = UserRegistrationAttribution.objects.filter(customer=customer).first()
    if existing is not None:
        return existing

    source = registration_source
    payload: dict[str, Any] = {}
    if pending is not None:
        source = source or getattr(pending, 'registration_source', None)
        payload = {
            'utm_source': getattr(pending, 'utm_source', '') or '',
            'utm_medium': getattr(pending, 'utm_medium', '') or '',
            'utm_campaign': getattr(pending, 'utm_campaign', '') or '',
            'utm_term': getattr(pending, 'utm_term', '') or '',
            'utm_content': getattr(pending, 'utm_content', '') or '',
            'referral_source': getattr(pending, 'referral_source', '') or '',
            'first_device_os': getattr(pending, 'first_device_os', '') or '',
            'first_app_version': getattr(pending, 'first_app_version', '') or '',
            'first_browser': getattr(pending, 'first_browser', '') or '',
            'first_installation_id': getattr(pending, 'first_installation_id', None),
        }
    payload.update({k: v for k, v in extra.items() if v is not None})
    source = normalize_registration_source(source)

    try:
        return UserRegistrationAttribution.objects.create(
            customer=customer,
            registration_source=source,
            registered_at=registered_at or timezone.now(),
            **payload,
        )
    except Exception:
        logger.exception(
            'Failed to freeze registration attribution for customer_id=%s',
            customer.pk,
        )
        return None
