"""Server-authoritative analytics emitters (never raise to callers)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from django.db import transaction
from django.utils import timezone

from analytics.models import EventSource, Platform
from analytics.services.ingest import ingest_event

logger = logging.getLogger(__name__)


def _safe_emit(
    *,
    event_name: str,
    business_key: str,
    user=None,
    platform: str = Platform.UNKNOWN,
    properties: dict[str, Any] | None = None,
    occurred_at=None,
    installation_id=None,
    anonymous_id: str = '',
) -> None:
    try:
        # The savepoint keeps a failed event from breaking the caller's transaction.
        with transaction.atomic():
            ingest_event(
                {
                    'event_id': uuid.uuid4(),
                    'event_name': event_name,
                    'platform': platform or Platform.UNKNOWN,
                    'occurred_at': occurred_at or timezone.now(),
                    'properties': properties or {},
                    'business_key': business_key,
                    'event_source': EventSource.SERVER,
                    'installation_id': installation_id,
                    'anonymous_id': anonymous_id or '',
                },
                user=user,
                default_event_source=EventSource.SERVER,
            )
    except Exception:
        logger.exception(
            'Failed to emit analytics event_name=%s business_key=%s',
            event_name,
            business_key,
        )


def emit_registration_completed(*, user, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='registration_completed',
        business_key=f'registration:{user.pk}:completed',
        user=user,
        platform=platform,
        properties=props,
    )


def emit_login_success(*, user, platform: str = Platform.UNKNOWN, **props) -> None:
    # Each login is a distinct engagement event; do not minute-bucket dedupe.
    _safe_emit(
        event_name='login_success',
        business_key=f'login:{user.pk}:{uuid.uuid4()}',
        user=user,
        platform=platform,
        properties=props,
    )


def emit_subscription_completed(*, user, subscription_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='subscription_completed',
        business_key=f'subscription:{subscription_id}:completed',
        user=user,
        platform=platform,
        properties={'subscription_id': subscription_id, **props},
    )


def emit_subscription_cancelled(*, user, subscription_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='subscription_cancelled',
        business_key=f'subscription:{subscription_id}:cancelled',
        user=user,
        platform=platform,
        properties={'subscription_id': subscription_id, **props},
    )


def emit_wallet_recharge_success(*, user, transaction_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='wallet_recharge_success',
        business_key=f'wallet_recharge:{transaction_id}:success',
        user=user,
        platform=platform,
        properties={'transaction_id': transaction_id, **props},
    )


def emit_wallet_recharge_failed(*, user, transaction_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='wallet_recharge_failed',
        business_key=f'wallet_recharge:{transaction_id}:failed',
        user=user,
        platform=platform,
        properties={'transaction_id': transaction_id, **props},
    )


def emit_payment_success(*, user, payment_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='payment_success',
        business_key=f'payment:{payment_id}:success',
        user=user,
        platform=platform,
        properties={'payment_id': payment_id, **props},
    )


def emit_payment_failed(*, user, payment_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='payment_failed',
        business_key=f'payment:{payment_id}:failed',
        user=user,
        platform=platform,
        properties={'payment_id': payment_id, **props},
    )


def emit_meal_delivered(*, user, delivery_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='meal_delivered',
        business_key=f'meal_delivered:{delivery_id}',
        user=user,
        platform=platform,
        properties={'delivery_id': delivery_id, **props},
    )


def emit_first_meal_payment(*, user, payment_id, platform: str = Platform.UNKNOWN, **props) -> None:
    _safe_emit(
        event_name='first_meal_payment',
        business_key=f'first_meal_payment:{user.pk}',
        user=user,
        platform=platform,
        properties={'payment_id': payment_id, **props},
    )


def emit_test_meal_order_confirmed(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='test_meal_order_confirmed',
        business_key=f'test_meal:{order_public_id}:confirmed',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )


def emit_test_meal_address_pending(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='test_meal_address_pending',
        business_key=f'test_meal:{order_public_id}:address_pending',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )


def emit_test_meal_address_completed(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='test_meal_address_completed',
        business_key=f'test_meal:{order_public_id}:address_completed',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )


def emit_test_meal_order_cancelled(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='test_meal_order_cancelled',
        business_key=f'test_meal:{order_public_id}:cancelled',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )


def emit_guest_meal_order_cancelled(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='guest_meal_order_cancelled',
        business_key=f'guest_meal:{order_public_id}:cancelled',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )


def emit_guest_meal_refunded(
    *, user, order_public_id, platform: str = Platform.UNKNOWN, **props
) -> None:
    _safe_emit(
        event_name='guest_meal_refunded',
        business_key=f'guest_meal:{order_public_id}:refunded',
        user=user,
        platform=platform,
        properties={'order_public_id': str(order_public_id), **props},
    )
