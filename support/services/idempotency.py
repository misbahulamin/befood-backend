"""Short-lived cache mapping for optional support send idempotency keys."""

from __future__ import annotations

from django.conf import settings
from django.core.cache import cache

from support.models import SupportMessage


class IdempotencyConflictError(ValueError):
    """Same idempotency key reused with a different message body."""

    def __init__(self, message: str = 'Idempotency key was already used with a different body.'):
        super().__init__(message)


def _ttl() -> int:
    return int(getattr(settings, 'SUPPORT_IDEMPOTENCY_TTL_SECONDS', 86400) or 86400)


def _cache_key(*, user_id: int, conversation_public_id: str, key: str) -> str:
    return f'support:idempotency:{user_id}:{conversation_public_id}:{key}'


def normalize_idempotency_key(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = str(raw).strip()
    if not key:
        return None
    return key[:128]


def lookup_idempotent_message(
    *,
    user_id: int,
    conversation_public_id: str,
    key: str,
    body: str,
) -> SupportMessage | None:
    cached = cache.get(
        _cache_key(
            user_id=user_id,
            conversation_public_id=conversation_public_id,
            key=key,
        )
    )
    if not cached:
        return None
    message_public_id = cached.get('message_public_id')
    stored_body = cached.get('body')
    if stored_body is not None and stored_body != body:
        raise IdempotencyConflictError()
    if not message_public_id:
        return None
    message = (
        SupportMessage.objects.select_related('conversation')
        .filter(public_id=message_public_id)
        .first()
    )
    if message is None:
        return None
    if message.body != body:
        raise IdempotencyConflictError()
    return message


def store_idempotent_message(
    *,
    user_id: int,
    conversation_public_id: str,
    key: str,
    message: SupportMessage,
) -> None:
    cache.set(
        _cache_key(
            user_id=user_id,
            conversation_public_id=conversation_public_id,
            key=key,
        ),
        {
            'message_public_id': str(message.public_id),
            'body': message.body,
        },
        timeout=_ttl(),
    )
