import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

ADMIN_INBOX_GROUP = 'support.admin.inbox'


def conversation_group_name(conversation_public_id) -> str:
    return f'support.conversation.{conversation_public_id}'


def serialize_message(message) -> dict:
    faq_question = getattr(message, 'faq_question', None)
    faq_public_id = None
    if faq_question is not None:
        faq_public_id = str(faq_question.public_id)
    elif getattr(message, 'faq_question_id', None):
        # FK id present but related object not loaded / soft-deleted row cleared.
        faq_public_id = None

    return {
        'public_id': str(message.public_id),
        'conversation_public_id': str(message.conversation.public_id),
        'sender_type': message.sender_type,
        'sender_user_id': message.sender_user_id,
        'body': message.body,
        'is_read_by_customer': message.is_read_by_customer,
        'is_read_by_admin': message.is_read_by_admin,
        'is_auto_reply': bool(getattr(message, 'is_auto_reply', False)),
        'message_origin': getattr(message, 'message_origin', 'human') or 'human',
        'faq_question_public_id': faq_public_id,
        'created_at': message.created_at.isoformat(),
    }


def serialize_conversation_summary(conversation) -> dict:
    from user_management.services.profile_picture import get_profile_picture_url

    customer = conversation.customer
    user = customer.user
    return {
        'public_id': str(conversation.public_id),
        'status': conversation.status,
        'last_message': conversation.last_message,
        'last_message_at': (
            conversation.last_message_at.isoformat() if conversation.last_message_at else None
        ),
        'last_message_sender': conversation.last_message_sender,
        'customer_unread_count': conversation.customer_unread_count,
        'admin_unread_count': conversation.admin_unread_count,
        'customer': {
            'public_id': str(customer.public_id),
            'name': (user.get_full_name() or user.username or '').strip(),
            'phone': customer.phone or '',
            'email': user.email or '',
            'profile_picture_url': get_profile_picture_url(customer, request=None),
        },
    }


def _safe_group_send(group: str, message: dict) -> None:
    """Best-effort channel fan-out; never raise into persistence success paths."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    try:
        async_to_sync(channel_layer.group_send)(group, message)
    except Exception:
        logger.warning(
            'Support channel broadcast failed group=%s event_type=%s',
            group,
            message.get('event_type'),
            exc_info=True,
        )


def broadcast_to_conversation(conversation_public_id, event_type: str, payload: dict) -> None:
    _safe_group_send(
        conversation_group_name(conversation_public_id),
        {
            'type': 'support.event',
            'event_type': event_type,
            'payload': payload,
        },
    )


def broadcast_admin_inbox(event_type: str, payload: dict) -> None:
    _safe_group_send(
        ADMIN_INBOX_GROUP,
        {
            'type': 'support.event',
            'event_type': event_type,
            'payload': payload,
        },
    )
