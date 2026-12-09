from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from faqs.models import FaqQuestion
from support.models import SupportConversation, SupportMessage
from support.services.conversations import reopen_if_terminal
from support.services.idempotency import (
    IdempotencyConflictError,
    lookup_idempotent_message,
    normalize_idempotency_key,
    store_idempotent_message,
)
from support.services.realtime import (
    broadcast_admin_inbox,
    broadcast_to_conversation,
    serialize_conversation_summary,
    serialize_message,
)

# Re-export for callers that catch conflicts next to EmptyMessageError.
__all__ = (
    'EmptyMessageError',
    'FaqQuestionUnavailableError',
    'IdempotencyConflictError',
    'post_message',
    'post_auto_reply_message',
    'post_faq_selection',
    'mark_read_by_customer',
    'mark_read_by_admin',
)


class EmptyMessageError(ValueError):
    pass


class FaqQuestionUnavailableError(LookupError):
    """FAQ question missing, unpublished, or belongs to an inactive type."""


def _max_length() -> int:
    return int(getattr(settings, 'SUPPORT_MESSAGE_MAX_LENGTH', 5000) or 5000)


def _normalize_body(body: str) -> str:
    text = (body or '').strip()
    if not text:
        raise EmptyMessageError('Message body is required.')
    max_len = _max_length()
    if len(text) > max_len:
        raise EmptyMessageError(f'Message body must be at most {max_len} characters.')
    return text


def _preview(body: str) -> str:
    return body if len(body) <= 255 else f'{body[:252]}...'


def _broadcast_message(message: SupportMessage) -> None:
    payload = serialize_message(message)
    broadcast_to_conversation(message.conversation.public_id, 'message.receive', payload)
    broadcast_admin_inbox(
        'conversation.updated',
        serialize_conversation_summary(message.conversation),
    )


@transaction.atomic
def post_message(
    *,
    conversation: SupportConversation,
    sender_type: str,
    sender_user,
    body: str,
    broadcast: bool = True,
    idempotency_key: str | None = None,
) -> SupportMessage:
    text = _normalize_body(body)
    key = normalize_idempotency_key(idempotency_key)
    if key and sender_user is not None:
        existing = lookup_idempotent_message(
            user_id=sender_user.id,
            conversation_public_id=str(conversation.public_id),
            key=key,
            body=text,
        )
        if existing is not None:
            existing.idempotent_replay = True
            return existing

    now = timezone.now()

    if sender_type in (
        SupportMessage.SenderType.CUSTOMER,
        SupportMessage.SenderType.ADMIN,
    ):
        reopen_if_terminal(conversation)

    if sender_type == SupportMessage.SenderType.CUSTOMER:
        is_read_by_customer = True
        is_read_by_admin = False
    elif sender_type == SupportMessage.SenderType.ADMIN:
        is_read_by_customer = False
        is_read_by_admin = True
    else:
        is_read_by_customer = False
        is_read_by_admin = False

    message = SupportMessage.objects.create(
        conversation=conversation,
        sender_type=sender_type,
        sender_user=sender_user,
        body=text,
        is_read_by_customer=is_read_by_customer,
        is_read_by_admin=is_read_by_admin,
        created_at=now,
    )

    if sender_type == SupportMessage.SenderType.CUSTOMER:
        last_sender = SupportConversation.LastMessageSender.CUSTOMER
    elif sender_type == SupportMessage.SenderType.ADMIN:
        last_sender = SupportConversation.LastMessageSender.ADMIN
    else:
        last_sender = None

    updates = {
        'last_message': _preview(text),
        'last_message_at': now,
        'last_message_sender': last_sender,
        'updated_at': now,
    }
    conversation.last_message = updates['last_message']
    conversation.last_message_at = now
    conversation.last_message_sender = last_sender

    if sender_type == SupportMessage.SenderType.CUSTOMER:
        SupportConversation.objects.filter(pk=conversation.pk).update(
            last_message=updates['last_message'],
            last_message_at=now,
            last_message_sender=last_sender,
            updated_at=now,
            admin_unread_count=F('admin_unread_count') + 1,
        )
        conversation.refresh_from_db(
            fields=[
                'admin_unread_count',
                'last_message',
                'last_message_at',
                'last_message_sender',
                'updated_at',
            ]
        )
    elif sender_type == SupportMessage.SenderType.ADMIN:
        SupportConversation.objects.filter(pk=conversation.pk).update(
            last_message=updates['last_message'],
            last_message_at=now,
            last_message_sender=last_sender,
            updated_at=now,
            customer_unread_count=F('customer_unread_count') + 1,
        )
        conversation.refresh_from_db(
            fields=[
                'customer_unread_count',
                'last_message',
                'last_message_at',
                'last_message_sender',
                'updated_at',
            ]
        )
    else:
        SupportConversation.objects.filter(pk=conversation.pk).update(**updates)
        conversation.refresh_from_db(
            fields=['last_message', 'last_message_at', 'last_message_sender', 'updated_at']
        )

    if key and sender_user is not None:
        store_idempotent_message(
            user_id=sender_user.id,
            conversation_public_id=str(conversation.public_id),
            key=key,
            message=message,
        )

    if broadcast:
        _broadcast_message(message)

    conversation_id = conversation.pk
    message_id = message.pk
    if sender_type == SupportMessage.SenderType.CUSTOMER:
        def _schedule():
            from support.services.auto_reply import schedule_auto_reply_if_needed

            schedule_auto_reply_if_needed(
                conversation_id=conversation_id,
                trigger_message_id=message_id,
            )

        transaction.on_commit(_schedule)
    elif sender_type == SupportMessage.SenderType.ADMIN:
        def _cancel():
            from support.services.auto_reply import cancel_pending_auto_reply

            cancel_pending_auto_reply(conversation_id=conversation_id)

        transaction.on_commit(_cancel)

    return message


@transaction.atomic
def post_auto_reply_message(
    *,
    conversation: SupportConversation,
    body: str,
    template_version=None,
    broadcast: bool = True,
) -> SupportMessage:
    """Persist a delayed auto-reply as system with customer unread + preview updates."""
    text = _normalize_body(body)
    now = timezone.now()
    message = SupportMessage.objects.create(
        conversation=conversation,
        sender_type=SupportMessage.SenderType.SYSTEM,
        sender_user=None,
        body=text,
        is_read_by_customer=False,
        is_read_by_admin=False,
        is_auto_reply=True,
        message_origin=SupportMessage.MessageOrigin.HOURS_AUTO,
        auto_reply_template_version=template_version,
        created_at=now,
    )

    preview = _preview(text)
    last_sender = SupportConversation.LastMessageSender.ADMIN
    SupportConversation.objects.filter(pk=conversation.pk).update(
        last_message=preview,
        last_message_at=now,
        last_message_sender=last_sender,
        updated_at=now,
        customer_unread_count=F('customer_unread_count') + 1,
    )
    conversation.refresh_from_db(
        fields=[
            'customer_unread_count',
            'last_message',
            'last_message_at',
            'last_message_sender',
            'updated_at',
        ]
    )

    if broadcast:
        _broadcast_message(message)

    return message


def _load_published_faq_question(faq_question_public_id) -> FaqQuestion:
    try:
        question = FaqQuestion.objects.select_related('type').get(
            public_id=faq_question_public_id,
        )
    except FaqQuestion.DoesNotExist as exc:
        raise FaqQuestionUnavailableError('FAQ question not found.') from exc
    if not question.is_published or not question.type.is_active:
        raise FaqQuestionUnavailableError('FAQ question not found.')
    return question


def _find_faq_reply_for_customer_message(
    customer_message: SupportMessage,
) -> SupportMessage | None:
    return (
        SupportMessage.objects.select_related('faq_question', 'conversation')
        .filter(
            conversation_id=customer_message.conversation_id,
            sender_type=SupportMessage.SenderType.SYSTEM,
            message_origin=SupportMessage.MessageOrigin.FAQ,
            client_request_id=customer_message.client_request_id,
        )
        .order_by('created_at', 'id')
        .first()
    )


@transaction.atomic
def post_faq_selection(
    *,
    conversation: SupportConversation,
    sender_user,
    faq_question_public_id,
    client_request_id: str,
    broadcast: bool = True,
) -> tuple[SupportMessage, SupportMessage]:
    """Persist FAQ question + answer snapshots without scheduling hours auto-reply."""
    key = (client_request_id or '').strip()
    if not key:
        raise EmptyMessageError('client_request_id is required.')

    existing = (
        SupportMessage.objects.select_related('faq_question', 'conversation')
        .filter(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.CUSTOMER,
            client_request_id=key,
        )
        .first()
    )
    if existing is not None:
        reply = _find_faq_reply_for_customer_message(existing)
        if reply is None:
            raise IdempotencyConflictError(
                'FAQ selection key reused without a matching reply.'
            )
        faq_id = str(getattr(existing.faq_question, 'public_id', '') or '')
        requested = str(faq_question_public_id)
        if existing.faq_question_id and faq_id and faq_id != requested:
            raise IdempotencyConflictError(
                'FAQ selection key reused with a different question.'
            )
        existing.idempotent_replay = True
        reply.idempotent_replay = True
        return existing, reply

    faq = _load_published_faq_question(faq_question_public_id)
    question_text = (faq.question or '').strip()
    answer_text = (faq.answer or '').strip()
    if not question_text or not answer_text:
        raise FaqQuestionUnavailableError('FAQ question not found.')

    reopen_if_terminal(conversation)
    now = timezone.now()
    reply_at = now + timedelta(milliseconds=1)

    customer_message = SupportMessage.objects.create(
        conversation=conversation,
        sender_type=SupportMessage.SenderType.CUSTOMER,
        sender_user=sender_user,
        body=question_text,
        is_read_by_customer=True,
        is_read_by_admin=False,
        is_auto_reply=False,
        message_origin=SupportMessage.MessageOrigin.FAQ,
        faq_question=faq,
        client_request_id=key,
        created_at=now,
    )
    reply_message = SupportMessage.objects.create(
        conversation=conversation,
        sender_type=SupportMessage.SenderType.SYSTEM,
        sender_user=None,
        body=answer_text,
        is_read_by_customer=False,
        is_read_by_admin=False,
        is_auto_reply=False,
        message_origin=SupportMessage.MessageOrigin.FAQ,
        faq_question=faq,
        client_request_id=key,
        created_at=reply_at,
    )

    preview = _preview(answer_text)
    last_sender = SupportConversation.LastMessageSender.ADMIN
    SupportConversation.objects.filter(pk=conversation.pk).update(
        last_message=preview,
        last_message_at=reply_at,
        last_message_sender=last_sender,
        updated_at=reply_at,
        admin_unread_count=F('admin_unread_count') + 1,
        customer_unread_count=F('customer_unread_count') + 1,
    )
    conversation.refresh_from_db(
        fields=[
            'admin_unread_count',
            'customer_unread_count',
            'last_message',
            'last_message_at',
            'last_message_sender',
            'updated_at',
        ]
    )

    # Intentionally do NOT call schedule_auto_reply_if_needed for FAQ selections.

    if broadcast:

        def _broadcast_pair():
            _broadcast_message(customer_message)
            _broadcast_message(reply_message)

        transaction.on_commit(_broadcast_pair)

    return customer_message, reply_message


@transaction.atomic
def mark_read_by_customer(conversation: SupportConversation) -> SupportConversation:
    SupportMessage.objects.filter(
        conversation=conversation,
        is_read_by_customer=False,
    ).exclude(sender_type=SupportMessage.SenderType.CUSTOMER).update(is_read_by_customer=True)
    conversation.customer_unread_count = 0
    conversation.save(update_fields=['customer_unread_count', 'updated_at'])
    payload = {
        'conversation_public_id': str(conversation.public_id),
        'reader': 'customer',
        'customer_unread_count': 0,
        'admin_unread_count': conversation.admin_unread_count,
    }
    broadcast_to_conversation(conversation.public_id, 'message.read', payload)
    broadcast_admin_inbox('conversation.updated', serialize_conversation_summary(conversation))
    return conversation


@transaction.atomic
def mark_read_by_admin(conversation: SupportConversation) -> SupportConversation:
    SupportMessage.objects.filter(
        conversation=conversation,
        is_read_by_admin=False,
    ).exclude(sender_type=SupportMessage.SenderType.ADMIN).update(is_read_by_admin=True)
    conversation.admin_unread_count = 0
    conversation.save(update_fields=['admin_unread_count', 'updated_at'])
    payload = {
        'conversation_public_id': str(conversation.public_id),
        'reader': 'admin',
        'customer_unread_count': conversation.customer_unread_count,
        'admin_unread_count': 0,
    }
    broadcast_to_conversation(conversation.public_id, 'message.read', payload)
    broadcast_admin_inbox('conversation.updated', serialize_conversation_summary(conversation))
    return conversation
