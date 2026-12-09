"""Schedule, cancel, and dispatch delayed Support auto-replies."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from support.constants import (
    AUTO_REPLY_BUSINESS_TZ,
    AUTO_REPLY_COOLDOWN_HOURS,
)
from support.models import (
    SupportAutoReplyPending,
    SupportAutoReplySettings,
    SupportAutoReplyTemplateVersion,
    SupportConversation,
    SupportMessage,
)
from support.services.auto_reply_settings import ensure_auto_reply_defaults
from support.services.messages import post_auto_reply_message
from support.services.notifications import schedule_offline_notifications

logger = logging.getLogger(__name__)

BUSINESS_TZ = ZoneInfo(AUTO_REPLY_BUSINESS_TZ)


@dataclass
class ProcessResult:
    claimed: int = 0
    sent: int = 0
    skipped: int = 0
    cancelled: int = 0

    def as_log_dict(self) -> dict:
        return {
            'claimed': self.claimed,
            'sent': self.sent,
            'skipped': self.skipped,
            'cancelled': self.cancelled,
        }


def is_within_support_hours(
    *,
    local_now: datetime,
    open_time: time,
    close_time: time,
) -> bool:
    """Return True when local wall-clock is in [open, close) (midnight-spanning OK)."""
    if local_now.tzinfo is None:
        current = local_now.time().replace(microsecond=0)
    else:
        current = local_now.astimezone(BUSINESS_TZ).time().replace(microsecond=0)

    if open_time == close_time:
        # Degenerate: treat as always outside hours.
        return False
    if open_time < close_time:
        return open_time <= current < close_time
    # Spans midnight: e.g. 22:00–10:00 → during if >= open OR < close
    return current >= open_time or current < close_time


def _cooldown_active(conversation: SupportConversation, *, now=None) -> bool:
    now = now or timezone.now()
    if not conversation.last_auto_reply_at:
        return False
    return conversation.last_auto_reply_at > now - timedelta(hours=AUTO_REPLY_COOLDOWN_HOURS)


def schedule_auto_reply_if_needed(
    *,
    conversation_id: int,
    trigger_message_id: int | None = None,
) -> SupportAutoReplyPending | None:
    """Create a pending auto-reply when enabled and no pending/cooldown blocks it."""
    settings_obj = ensure_auto_reply_defaults()
    if not settings_obj.is_enabled:
        return None

    try:
        conversation = SupportConversation.objects.get(pk=conversation_id)
    except SupportConversation.DoesNotExist:
        return None

    if _cooldown_active(conversation):
        return None

    if SupportAutoReplyPending.objects.filter(
        conversation_id=conversation_id,
        status=SupportAutoReplyPending.Status.PENDING,
    ).exists():
        return None

    now = timezone.now()
    pending = SupportAutoReplyPending(
        conversation_id=conversation_id,
        trigger_message_id=trigger_message_id,
        scheduled_for=now + timedelta(minutes=settings_obj.delay_minutes),
        status=SupportAutoReplyPending.Status.PENDING,
    )
    try:
        pending.save()
    except IntegrityError:
        # Concurrent schedule for same conversation — keep original pending.
        return (
            SupportAutoReplyPending.objects.filter(
                conversation_id=conversation_id,
                status=SupportAutoReplyPending.Status.PENDING,
            ).first()
        )
    return pending


def cancel_pending_auto_reply(*, conversation_id: int) -> int:
    """Cancel any pending auto-reply for the conversation. Returns rows updated."""
    return SupportAutoReplyPending.objects.filter(
        conversation_id=conversation_id,
        status=SupportAutoReplyPending.Status.PENDING,
    ).update(
        status=SupportAutoReplyPending.Status.CANCELLED,
        updated_at=timezone.now(),
        skip_reason='admin_reply',
    )


def _select_template(
    settings_obj: SupportAutoReplySettings,
    *,
    now=None,
) -> SupportAutoReplyTemplateVersion:
    now = now or timezone.now()
    local_now = now.astimezone(BUSINESS_TZ) if now.tzinfo else now.replace(tzinfo=BUSINESS_TZ)
    during = is_within_support_hours(
        local_now=local_now,
        open_time=settings_obj.open_time,
        close_time=settings_obj.close_time,
    )
    template = (
        settings_obj.during_hours_template
        if during
        else settings_obj.outside_hours_template
    )
    if template is None:
        ensure_auto_reply_defaults()
        settings_obj = SupportAutoReplySettings.load()
        template = (
            settings_obj.during_hours_template
            if during
            else settings_obj.outside_hours_template
        )
    if template is None:
        raise RuntimeError('Auto-reply template is not configured.')
    return template


def _mark_skipped(pending: SupportAutoReplyPending, reason: str) -> None:
    SupportAutoReplyPending.objects.filter(
        pk=pending.pk,
        status=SupportAutoReplyPending.Status.PENDING,
    ).update(
        status=SupportAutoReplyPending.Status.SKIPPED,
        skip_reason=reason,
        claimed_at=timezone.now(),
        updated_at=timezone.now(),
    )


def process_due_auto_replies(*, now=None, dry_run: bool = False) -> ProcessResult:
    """Process due pending auto-replies (cron entrypoint)."""
    now = now or timezone.now()
    result = ProcessResult()
    settings_obj = ensure_auto_reply_defaults()

    due_ids = list(
        SupportAutoReplyPending.objects.filter(
            status=SupportAutoReplyPending.Status.PENDING,
            scheduled_for__lte=now,
            claimed_at__isnull=True,
        )
        .order_by('scheduled_for', 'id')
        .values_list('id', flat=True)[:200]
    )

    for pending_id in due_ids:
        outcome = _process_one(
            pending_id=pending_id,
            settings_obj=settings_obj,
            now=now,
            dry_run=dry_run,
        )
        if outcome == 'sent':
            result.sent += 1
            result.claimed += 1
        elif outcome == 'skipped':
            result.skipped += 1
            result.claimed += 1
        elif outcome == 'cancelled':
            result.cancelled += 1
        # 'lost_race' / None: ignore

    return result


def _process_one(
    *,
    pending_id: int,
    settings_obj: SupportAutoReplySettings,
    now,
    dry_run: bool,
) -> str | None:
    claim_token = uuid.uuid4().hex
    claimed = SupportAutoReplyPending.objects.filter(
        pk=pending_id,
        status=SupportAutoReplyPending.Status.PENDING,
        claimed_at__isnull=True,
    ).update(claimed_at=now, claim_token=claim_token, updated_at=now)
    if claimed != 1:
        return 'lost_race'

    try:
        pending = SupportAutoReplyPending.objects.select_related(
            'conversation',
            'trigger_message',
        ).get(pk=pending_id, claim_token=claim_token)
    except SupportAutoReplyPending.DoesNotExist:
        return 'lost_race'

    if dry_run:
        # Release claim so a real run can process later.
        SupportAutoReplyPending.objects.filter(pk=pending_id, claim_token=claim_token).update(
            claimed_at=None,
            claim_token='',
            updated_at=timezone.now(),
        )
        return 'skipped'

    # Refresh settings in case toggled since loop start.
    settings_obj = SupportAutoReplySettings.load()
    conversation = pending.conversation

    if not settings_obj.is_enabled:
        SupportAutoReplyPending.objects.filter(pk=pending.pk, claim_token=claim_token).update(
            status=SupportAutoReplyPending.Status.SKIPPED,
            skip_reason='disabled',
            updated_at=timezone.now(),
        )
        return 'skipped'

    if _cooldown_active(conversation, now=now):
        SupportAutoReplyPending.objects.filter(pk=pending.pk, claim_token=claim_token).update(
            status=SupportAutoReplyPending.Status.SKIPPED,
            skip_reason='cooldown',
            updated_at=timezone.now(),
        )
        return 'skipped'

    # Admin reply after schedule (pending should already be cancelled; belt-and-suspenders).
    if pending.trigger_message_id:
        admin_after = SupportMessage.objects.filter(
            conversation_id=conversation.pk,
            sender_type=SupportMessage.SenderType.ADMIN,
            created_at__gte=pending.trigger_message.created_at,
        ).exists()
        if admin_after:
            SupportAutoReplyPending.objects.filter(pk=pending.pk, claim_token=claim_token).update(
                status=SupportAutoReplyPending.Status.CANCELLED,
                skip_reason='admin_reply',
                updated_at=timezone.now(),
            )
            return 'cancelled'

    try:
        template = _select_template(settings_obj, now=now)
    except RuntimeError:
        logger.exception('Auto-reply template missing pending_id=%s', pending_id)
        SupportAutoReplyPending.objects.filter(pk=pending.pk, claim_token=claim_token).update(
            status=SupportAutoReplyPending.Status.SKIPPED,
            skip_reason='missing_template',
            updated_at=timezone.now(),
        )
        return 'skipped'

    try:
        with transaction.atomic():
            message = post_auto_reply_message(
                conversation=conversation,
                body=template.body,
                template_version=template,
            )
            SupportAutoReplyPending.objects.filter(
                pk=pending.pk,
                claim_token=claim_token,
            ).update(
                status=SupportAutoReplyPending.Status.SENT,
                sent_message_id=message.pk,
                updated_at=timezone.now(),
            )
            SupportConversation.objects.filter(pk=conversation.pk).update(
                last_auto_reply_at=message.created_at,
                updated_at=timezone.now(),
            )
    except Exception:
        logger.exception('Auto-reply dispatch failed pending_id=%s', pending_id)
        # Release claim so a later cron can retry.
        SupportAutoReplyPending.objects.filter(pk=pending.pk, claim_token=claim_token).update(
            claimed_at=None,
            claim_token='',
            status=SupportAutoReplyPending.Status.PENDING,
            updated_at=timezone.now(),
        )
        return None

    schedule_offline_notifications(message)
    return 'sent'
