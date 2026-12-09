from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import F, Q

from support.models import SupportConversation
from user_management.models import CustomerProfile
from user_management.services.admin_people_search import build_customer_people_q

_TERMINAL_STATUSES = (
    SupportConversation.Status.CLOSED,
    SupportConversation.Status.ARCHIVED,
)


def get_or_create_conversation(customer: CustomerProfile) -> tuple[SupportConversation, bool]:
    """Return the customer's single conversation, creating it when missing.

    The ``customer`` one-to-one constraint is the duplicate guard. A concurrent
    insert can still raise ``IntegrityError``; that path refetches the winner.
    """
    try:
        with transaction.atomic():
            return SupportConversation.objects.get_or_create(customer=customer)
    except IntegrityError:
        conversation = SupportConversation.objects.get(customer=customer)
        return conversation, False


def get_customer_by_public_id(public_id) -> CustomerProfile | None:
    if not public_id:
        return None
    return (
        CustomerProfile.objects.select_related('user')
        .filter(public_id=public_id)
        .first()
    )


def reopen_if_terminal(conversation: SupportConversation) -> SupportConversation:
    """Set ``status=open`` when the thread is closed or archived."""
    if conversation.status not in _TERMINAL_STATUSES:
        return conversation
    conversation.status = SupportConversation.Status.OPEN
    conversation.save(update_fields=['status', 'updated_at'])
    return conversation


def get_conversation_by_public_id(public_id) -> SupportConversation | None:
    return (
        SupportConversation.objects.select_related(
            'customer',
            'customer__user',
        )
        .filter(public_id=public_id)
        .first()
    )


@transaction.atomic
def update_conversation_status(
    conversation: SupportConversation,
    *,
    status: str,
) -> SupportConversation:
    if status not in SupportConversation.Status.values:
        raise ValueError(f'Invalid status: {status}')
    conversation.status = status
    conversation.save(update_fields=['status', 'updated_at'])
    return conversation


def admin_conversations_queryset():
    return SupportConversation.objects.select_related(
        'customer',
        'customer__user',
    ).all()


def apply_admin_conversation_filters(
    qs,
    *,
    status: str | None = None,
    has_unread=None,
    q: str | None = None,
    include_empty: bool = False,
):
    if status:
        qs = qs.filter(status=status)
    if has_unread is True:
        qs = qs.filter(admin_unread_count__gt=0)
    elif has_unread is False:
        qs = qs.filter(admin_unread_count=0)
    if q:
        q = q.strip()
        if q:
            qs = qs.filter(
                build_customer_people_q(q, customer_prefix='customer__')
                | Q(last_message__icontains=q)
            )
    if not include_empty:
        qs = qs.filter(last_message_at__isnull=False)
    return qs.order_by(F('last_message_at').desc(nulls_last=True), '-id')
