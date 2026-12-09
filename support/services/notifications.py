"""Best-effort offline alerts for support messaging (reuse FCM + admin email)."""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction

from notifications.services.device_service import get_user_device_tokens
from notifications.services.fcm_service import FCMNotConfiguredError, send_to_tokens
from notifications.services.inbox_service import create_inbox_notification
from support.models import SupportMessage
from support.services.presence import (
    is_admin_present_on_conversation,
    is_customer_present,
)
from wallet.services.funding_notifications import resolve_funding_admin_emails

logger = logging.getLogger(__name__)

SUPPORT_SCREEN = 'support_inbox'
SUPPORT_TYPE = 'support_reply'
PREVIEW_MAX = 200


def message_preview(body: str) -> str:
    text = (body or '').strip()
    if len(text) <= PREVIEW_MAX:
        return text
    return f'{text[: PREVIEW_MAX - 3]}...'


def _customer_display(message: SupportMessage) -> tuple[str, str]:
    customer = message.conversation.customer
    user = customer.user
    name = (user.get_full_name() or user.username or '').strip() or 'Customer'
    identifier = (user.email or customer.phone or str(customer.public_id)).strip()
    return name, identifier


def _should_notify_customer(message: SupportMessage) -> bool:
    if message.sender_type == SupportMessage.SenderType.ADMIN:
        return True
    if message.sender_type != SupportMessage.SenderType.SYSTEM:
        return False
    origin = getattr(message, 'message_origin', '') or ''
    if origin == SupportMessage.MessageOrigin.FAQ:
        return True
    if message.is_auto_reply or origin == SupportMessage.MessageOrigin.HOURS_AUTO:
        return True
    return False


def notify_customer_of_admin_reply(message_id: int) -> None:
    """Best-effort offline push for admin replies and auto-reply system messages."""
    try:
        message = SupportMessage.objects.select_related(
            'conversation',
            'conversation__customer',
            'conversation__customer__user',
        ).get(pk=message_id)
    except SupportMessage.DoesNotExist:
        return

    if not _should_notify_customer(message):
        return

    conversation = message.conversation
    if is_customer_present(str(conversation.public_id)):
        logger.info(
            'Skip support FCM: customer online conversation=%s',
            conversation.public_id,
        )
        return

    user = conversation.customer.user
    title = 'BeFood Support'
    body = message_preview(message.body)
    data = {
        'type': SUPPORT_TYPE,
        'screen': SUPPORT_SCREEN,
        'conversation_public_id': str(conversation.public_id),
        'message_public_id': str(message.public_id),
    }
    try:
        create_inbox_notification(
            user,
            title=title,
            body=body,
            notification_type=SUPPORT_TYPE,
            screen=SUPPORT_SCREEN,
            data=data,
        )
        tokens = get_user_device_tokens(user)
        if not tokens:
            logger.info('Skip support FCM: no tokens user_id=%s', user.pk)
            return
        send_to_tokens(tokens, title, body, data)
    except FCMNotConfiguredError:
        logger.warning('FCM not configured; support customer push skipped')
    except Exception:
        logger.exception('Support customer push failed message_id=%s', message_id)


def notify_admins_of_customer_message(message_id: int) -> None:
    try:
        message = SupportMessage.objects.select_related(
            'conversation',
            'conversation__customer',
            'conversation__customer__user',
        ).get(pk=message_id)
    except SupportMessage.DoesNotExist:
        return

    if message.sender_type != SupportMessage.SenderType.CUSTOMER:
        return

    conversation = message.conversation
    if is_admin_present_on_conversation(str(conversation.public_id)):
        logger.info(
            'Skip support admin email: admin online conversation=%s',
            conversation.public_id,
        )
        return

    name, identifier = _customer_display(message)
    preview = message_preview(message.body)
    subject = f'[BeFood Support] New message from {name}'
    body = (
        f'Customer: {name}\n'
        f'Email/Phone: {identifier}\n'
        f'Conversation: {conversation.public_id}\n\n'
        f'Message:\n{preview}\n'
    )
    try:
        recipients = resolve_funding_admin_emails()
        if not recipients:
            logger.warning('No admin emails for support notification')
            return
        email = EmailMultiAlternatives(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
        )
        email.send(fail_silently=True)
    except Exception:
        logger.exception('Support admin email failed message_id=%s', message_id)


def schedule_offline_notifications(message: SupportMessage) -> None:
    message_id = message.pk
    sender_type = message.sender_type
    is_auto_reply = bool(getattr(message, 'is_auto_reply', False))
    origin = getattr(message, 'message_origin', '') or ''

    def _run():
        if sender_type == SupportMessage.SenderType.ADMIN:
            notify_customer_of_admin_reply(message_id)
        elif sender_type == SupportMessage.SenderType.SYSTEM and (
            is_auto_reply
            or origin
            in (
                SupportMessage.MessageOrigin.HOURS_AUTO,
                SupportMessage.MessageOrigin.FAQ,
            )
        ):
            notify_customer_of_admin_reply(message_id)
        elif sender_type == SupportMessage.SenderType.CUSTOMER:
            notify_admins_of_customer_message(message_id)

    transaction.on_commit(_run)
