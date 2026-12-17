"""Analytics session create/extend (distinct from AuthSession)."""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from analytics.models import AnalyticsSession, Platform


def session_timeout() -> timedelta:
    minutes = int(getattr(settings, 'ANALYTICS_SESSION_TIMEOUT_MINUTES', 30))
    return timedelta(minutes=max(1, minutes))


def _new_session_key() -> str:
    return secrets.token_hex(16)


def touch_analytics_session(
    *,
    occurred_at,
    user=None,
    customer=None,
    anonymous_id: str = '',
    installation=None,
    platform: str = Platform.UNKNOWN,
    counts_as_active: bool = True,
) -> AnalyticsSession | None:
    """
    Extend an open session within timeout, otherwise close it and start a new one.

    Background-only events (counts_as_active=False) still update last_activity when a
    session is open, but do not start a new session by themselves.
    """
    if occurred_at is None:
        occurred_at = timezone.now()
    anonymous_id = (anonymous_id or '')[:64]
    timeout = session_timeout()

    with transaction.atomic():
        qs = AnalyticsSession.objects.select_for_update().filter(is_open=True)
        if user is not None:
            qs = qs.filter(user=user)
        elif customer is not None:
            qs = qs.filter(customer=customer)
        elif anonymous_id:
            qs = qs.filter(anonymous_id=anonymous_id)
        elif installation is not None:
            qs = qs.filter(installation=installation)
        else:
            if not counts_as_active:
                return None
            session = AnalyticsSession.objects.create(
                session_key=_new_session_key(),
                user=user,
                customer=customer,
                anonymous_id=anonymous_id,
                installation=installation,
                platform=platform or Platform.UNKNOWN,
                started_at=occurred_at,
                last_activity_at=occurred_at,
                is_open=True,
                event_count=1 if counts_as_active else 0,
            )
            return session

        session = qs.order_by('-last_activity_at').first()
        if session is None:
            if not counts_as_active:
                return None
            return AnalyticsSession.objects.create(
                session_key=_new_session_key(),
                user=user,
                customer=customer,
                anonymous_id=anonymous_id,
                installation=installation,
                platform=platform or Platform.UNKNOWN,
                started_at=occurred_at,
                last_activity_at=occurred_at,
                is_open=True,
                event_count=1,
            )

        idle = occurred_at - session.last_activity_at
        if idle > timeout:
            session.is_open = False
            session.ended_at = session.last_activity_at
            session.duration_seconds = max(
                0, int((session.last_activity_at - session.started_at).total_seconds())
            )
            session.save(
                update_fields=['is_open', 'ended_at', 'duration_seconds', 'updated_at']
            )
            if not counts_as_active:
                return session
            return AnalyticsSession.objects.create(
                session_key=_new_session_key(),
                user=user,
                customer=customer,
                anonymous_id=anonymous_id,
                installation=installation,
                platform=platform or Platform.UNKNOWN,
                started_at=occurred_at,
                last_activity_at=occurred_at,
                is_open=True,
                event_count=1,
            )

        update_fields = ['last_activity_at', 'updated_at', 'event_count']
        if occurred_at > session.last_activity_at:
            session.last_activity_at = occurred_at
        session.event_count = (session.event_count or 0) + 1
        if user is not None and session.user_id is None:
            session.user = user
            update_fields.append('user')
        if customer is not None and session.customer_id is None:
            session.customer = customer
            update_fields.append('customer')
        if installation is not None and session.installation_id is None:
            session.installation = installation
            update_fields.append('installation')
        if anonymous_id and not session.anonymous_id:
            session.anonymous_id = anonymous_id
            update_fields.append('anonymous_id')
        session.save(update_fields=list(dict.fromkeys(update_fields)))
        return session
