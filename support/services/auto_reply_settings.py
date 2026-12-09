"""Support Auto Reply settings singleton + versioned templates."""

from __future__ import annotations

from datetime import time

from django.core.exceptions import ValidationError
from django.db import transaction

from support.constants import (
    DEFAULT_AUTO_REPLY_CLOSE_TIME,
    DEFAULT_AUTO_REPLY_DELAY_MINUTES,
    DEFAULT_AUTO_REPLY_ENABLED,
    DEFAULT_AUTO_REPLY_OPEN_TIME,
    DEFAULT_DURING_HOURS_TEMPLATE,
    DEFAULT_OUTSIDE_HOURS_TEMPLATE,
    MAX_AUTO_REPLY_DELAY_MINUTES,
)
from support.models import SupportAutoReplySettings, SupportAutoReplyTemplateVersion


def _next_version(slot: str) -> int:
    latest = (
        SupportAutoReplyTemplateVersion.objects.filter(slot=slot)
        .order_by('-version')
        .values_list('version', flat=True)
        .first()
    )
    return int(latest or 0) + 1


def _create_template_version(*, slot: str, body: str) -> SupportAutoReplyTemplateVersion:
    text = (body or '').strip()
    if not text:
        raise ValidationError({'body': 'Template body is required.'})
    return SupportAutoReplyTemplateVersion.objects.create(
        slot=slot,
        version=_next_version(slot),
        body=text,
    )


@transaction.atomic
def ensure_auto_reply_defaults() -> SupportAutoReplySettings:
    """Idempotently seed singleton settings and initial template versions."""
    settings_obj, _ = SupportAutoReplySettings.objects.get_or_create(
        pk=1,
        defaults={
            'is_enabled': DEFAULT_AUTO_REPLY_ENABLED,
            'open_time': DEFAULT_AUTO_REPLY_OPEN_TIME,
            'close_time': DEFAULT_AUTO_REPLY_CLOSE_TIME,
            'delay_minutes': DEFAULT_AUTO_REPLY_DELAY_MINUTES,
        },
    )

    if settings_obj.during_hours_template_id is None:
        during = (
            SupportAutoReplyTemplateVersion.objects.filter(
                slot=SupportAutoReplyTemplateVersion.Slot.DURING_HOURS,
            )
            .order_by('-version')
            .first()
        )
        if during is None:
            during = _create_template_version(
                slot=SupportAutoReplyTemplateVersion.Slot.DURING_HOURS,
                body=DEFAULT_DURING_HOURS_TEMPLATE,
            )
        settings_obj.during_hours_template = during

    if settings_obj.outside_hours_template_id is None:
        outside = (
            SupportAutoReplyTemplateVersion.objects.filter(
                slot=SupportAutoReplyTemplateVersion.Slot.OUTSIDE_HOURS,
            )
            .order_by('-version')
            .first()
        )
        if outside is None:
            outside = _create_template_version(
                slot=SupportAutoReplyTemplateVersion.Slot.OUTSIDE_HOURS,
                body=DEFAULT_OUTSIDE_HOURS_TEMPLATE,
            )
        settings_obj.outside_hours_template = outside

    settings_obj.save()
    return (
        SupportAutoReplySettings.objects.select_related(
            'during_hours_template',
            'outside_hours_template',
        ).get(pk=1)
    )


def get_auto_reply_settings() -> SupportAutoReplySettings:
    return SupportAutoReplySettings.load()


def _parse_time(value, *, field: str) -> time:
    if isinstance(value, time):
        return value
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({field: 'Time is required (HH:MM or HH:MM:SS).'})
    raw = value.strip()
    for fmt in ('%H:%M:%S', '%H:%M'):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    raise ValidationError({field: 'Invalid time; use HH:MM or HH:MM:SS.'})


@transaction.atomic
def update_auto_reply_settings(
    *,
    is_enabled: bool | None = None,
    open_time=None,
    close_time=None,
    delay_minutes: int | None = None,
    during_hours_template: str | None = None,
    outside_hours_template: str | None = None,
) -> SupportAutoReplySettings:
    settings_obj = ensure_auto_reply_defaults()

    if is_enabled is not None:
        settings_obj.is_enabled = bool(is_enabled)

    if open_time is not None:
        settings_obj.open_time = _parse_time(open_time, field='open_time')
    if close_time is not None:
        settings_obj.close_time = _parse_time(close_time, field='close_time')

    if delay_minutes is not None:
        try:
            delay = int(delay_minutes)
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                {'delay_minutes': 'Delay must be a positive integer.'}
            ) from exc
        if delay < 1 or delay > MAX_AUTO_REPLY_DELAY_MINUTES:
            raise ValidationError(
                {
                    'delay_minutes': (
                        f'Delay must be between 1 and {MAX_AUTO_REPLY_DELAY_MINUTES}.'
                    )
                }
            )
        settings_obj.delay_minutes = delay

    if during_hours_template is not None:
        text = during_hours_template.strip()
        if not text:
            raise ValidationError(
                {'during_hours_template': 'Template body must not be empty.'}
            )
        current = settings_obj.during_hours_template
        if current is None or current.body != text:
            settings_obj.during_hours_template = _create_template_version(
                slot=SupportAutoReplyTemplateVersion.Slot.DURING_HOURS,
                body=text,
            )

    if outside_hours_template is not None:
        text = outside_hours_template.strip()
        if not text:
            raise ValidationError(
                {'outside_hours_template': 'Template body must not be empty.'}
            )
        current = settings_obj.outside_hours_template
        if current is None or current.body != text:
            settings_obj.outside_hours_template = _create_template_version(
                slot=SupportAutoReplyTemplateVersion.Slot.OUTSIDE_HOURS,
                body=text,
            )

    settings_obj.save()
    return (
        SupportAutoReplySettings.objects.select_related(
            'during_hours_template',
            'outside_hours_template',
        ).get(pk=1)
    )


def serialize_auto_reply_settings(settings_obj: SupportAutoReplySettings) -> dict:
    during = settings_obj.during_hours_template
    outside = settings_obj.outside_hours_template
    return {
        'is_enabled': settings_obj.is_enabled,
        'open_time': settings_obj.open_time.strftime('%H:%M:%S'),
        'close_time': settings_obj.close_time.strftime('%H:%M:%S'),
        'delay_minutes': settings_obj.delay_minutes,
        'during_hours_template': during.body if during else '',
        'during_hours_template_version': during.version if during else None,
        'outside_hours_template': outside.body if outside else '',
        'outside_hours_template_version': outside.version if outside else None,
        'timezone': 'Asia/Dhaka',
        'updated_at': settings_obj.updated_at.isoformat() if settings_obj.updated_at else None,
    }
