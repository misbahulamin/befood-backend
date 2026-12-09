"""Batch system-skip for low-balance blocked scheduled meals (cron).

After each meal-off cutoff + 10 minutes, skip still-scheduled live slots whose
customer remains meal_service_blocked_low_balance. Never charges wallet or
delivery fee. Complements auto-delivery (which excludes blocked customers).
"""

from __future__ import annotations

import logging
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from orders.models import AutoMealSkipRun, OrderDelivery
from orders.services.meal_demand import (
    delivery_customer_is_meal_service_blocked,
    low_balance_blocked_q,
)
from orders.services.meal_off import (
    get_meal_off_settings,
    meal_off_business_now,
    meal_off_deadline,
)
from orders.services.subscription_parent import live_delivery_q

logger = logging.getLogger(__name__)

VALID_MEAL_PERIODS = {
    OrderDelivery.MealPeriod.LUNCH,
    OrderDelivery.MealPeriod.DINNER,
}

LOW_BALANCE_SKIP_NOTE = 'Meal skipped due to low balance.'
SKIP_AFTER_CUTOFF_MINUTES = 10


class AutoMealSkipLockError(Exception):
    """Raised when another auto meal-skip process holds the lock."""


@dataclass
class SlotFailure:
    delivery_public_id: str
    code: str | None
    message: str


@dataclass
class AutoMealSkipRunResult:
    service_date: date | None = None
    meal_period: str | None = None
    dry_run: bool = False
    disabled: bool = False
    lock_busy: bool = False
    skipped_before_gate: bool = False
    already_completed: bool = False
    candidate_count: int = 0
    checked: int = 0
    skipped: int = 0
    preserved: int = 0
    failed: int = 0
    failures: list[SlotFailure] = field(default_factory=list)

    def as_log_dict(self) -> dict:
        return {
            'service_date': self.service_date.isoformat() if self.service_date else None,
            'meal_period': self.meal_period,
            'dry_run': self.dry_run,
            'disabled': self.disabled,
            'lock_busy': self.lock_busy,
            'skipped_before_gate': self.skipped_before_gate,
            'already_completed': self.already_completed,
            'candidate_count': self.candidate_count,
            'checked': self.checked,
            'skipped': self.skipped,
            'preserved': self.preserved,
            'failed': self.failed,
            'failure_codes': [f.code or 'UNKNOWN' for f in self.failures],
        }


def business_today() -> date:
    return meal_off_business_now(get_meal_off_settings()).date()


def compute_skip_gate_datetime(
    *,
    service_date: date,
    meal_period: str,
    meal_off_settings=None,
) -> datetime:
    """Meal-off deadline for the period plus SKIP_AFTER_CUTOFF_MINUTES."""
    deadline = meal_off_deadline(service_date, meal_period, meal_off_settings)
    truncated = deadline.replace(second=0, microsecond=0)
    return truncated + timedelta(minutes=SKIP_AFTER_CUTOFF_MINUTES)


def is_at_or_after_skip_gate(
    *,
    meal_period: str,
    service_date: date | None = None,
    now_local: datetime | None = None,
    meal_off_settings=None,
) -> tuple[bool, date, datetime]:
    """
    Return (due, service_date, gate_datetime).

    Gate is meal_off_deadline(service_date, meal_period) + 10 minutes.
    """
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    meal_off = meal_off_settings or get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)
    now = now_local or meal_off_business_now(meal_off)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)

    target_date = service_date or now.date()
    gate = compute_skip_gate_datetime(
        service_date=target_date,
        meal_period=meal_period,
        meal_off_settings=meal_off,
    )
    return now >= gate, target_date, gate


def eligible_skip_queryset(service_date: date, meal_period: str):
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    return (
        OrderDelivery.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
            status=OrderDelivery.DeliveryStatus.SCHEDULED,
        )
        .filter(live_delivery_q(service_date))
        .filter(low_balance_blocked_q())
        .select_related(
            'order',
            'order__customer',
            'order__customer__user',
            'subscription',
            'subscription__customer',
            'subscription__customer__user',
        )
        .order_by('id')
    )


def _lock_path(meal_period: str) -> Path:
    base = Path(getattr(settings, 'BASE_DIR', Path.cwd()))
    return base / 'tmp' / 'locks' / f'auto_meal_skip_{meal_period}.lock'


@contextmanager
def auto_meal_skip_process_lock(meal_period: str):
    """Non-blocking exclusive lock so overlapping cron runs exit cleanly."""
    path = _lock_path(meal_period)
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, 'a+b')
    locked = False
    try:
        if sys.platform == 'win32':
            import msvcrt

            fh.seek(0)
            if fh.read(1) == b'':
                fh.write(b'0')
                fh.flush()
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError as exc:
                raise AutoMealSkipLockError(
                    f'Auto meal-skip lock busy for meal_period={meal_period}'
                ) from exc
        else:
            import fcntl

            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except BlockingIOError as exc:
                raise AutoMealSkipLockError(
                    f'Auto meal-skip lock busy for meal_period={meal_period}'
                ) from exc
        yield
    finally:
        if locked:
            try:
                if sys.platform == 'win32':
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                logger.exception('Failed to release auto meal-skip lock path=%s', path)
        fh.close()


def _claim_or_resume_run(service_date: date, meal_period: str) -> AutoMealSkipRun | None:
    """Return a run row to process, or None when this pass already completed."""
    existing = AutoMealSkipRun.objects.filter(
        service_date=service_date,
        meal_period=meal_period,
    ).first()
    if existing is not None:
        if existing.status == AutoMealSkipRun.Status.COMPLETED:
            return None
        existing.status = AutoMealSkipRun.Status.RUNNING
        existing.error_text = ''
        existing.save(update_fields=['status', 'error_text', 'updated_at'])
        return existing

    try:
        return AutoMealSkipRun.objects.create(
            service_date=service_date,
            meal_period=meal_period,
            status=AutoMealSkipRun.Status.RUNNING,
        )
    except IntegrityError:
        existing = AutoMealSkipRun.objects.filter(
            service_date=service_date,
            meal_period=meal_period,
        ).first()
        if existing is None or existing.status == AutoMealSkipRun.Status.COMPLETED:
            return None
        return existing


def _system_skip_delivery(delivery_id: int) -> str:
    """
    Lock one delivery and system-skip if still scheduled + still blocked.

    Returns: 'skipped' | 'preserved' | 'already_terminal'
    """
    with transaction.atomic():
        locked = (
            OrderDelivery.objects.select_for_update(of=('self',))
            .select_related(
                'order',
                'order__customer',
                'subscription',
                'subscription__customer',
            )
            .get(pk=delivery_id)
        )
        if locked.status != OrderDelivery.DeliveryStatus.SCHEDULED:
            return 'already_terminal'
        if not delivery_customer_is_meal_service_blocked(locked):
            return 'preserved'

        locked.status = OrderDelivery.DeliveryStatus.SKIPPED
        locked.skip_source = OrderDelivery.SkipSource.SYSTEM
        locked.note = LOW_BALANCE_SKIP_NOTE
        locked.marked_at = timezone.now()
        locked.marked_by = None
        locked.save(
            update_fields=[
                'status',
                'skip_source',
                'note',
                'marked_at',
                'marked_by',
                'updated_at',
            ]
        )
        return 'skipped'


def run_auto_meal_skip(
    *,
    service_date: date | None = None,
    meal_period: str,
    dry_run: bool = False,
    force: bool = False,
    acquire_lock: bool = True,
    now_local: datetime | None = None,
) -> AutoMealSkipRunResult:
    if meal_period not in VALID_MEAL_PERIODS:
        raise ValueError(f'Invalid meal_period: {meal_period}')

    result = AutoMealSkipRunResult(
        meal_period=meal_period,
        dry_run=dry_run,
    )

    if not getattr(settings, 'AUTO_MEAL_SKIP_ENABLED', True):
        result.disabled = True
        result.service_date = service_date or business_today()
        logger.info('Auto meal skip disabled by settings: %s', result.as_log_dict())
        return result

    meal_off = get_meal_off_settings()
    tz = ZoneInfo(meal_off.timezone)

    if force:
        now = now_local or meal_off_business_now(meal_off)
        if now.tzinfo is None:
            now = now.replace(tzinfo=tz)
        else:
            now = now.astimezone(tz)
        target_date = service_date or now.date()
        due = True
    else:
        due, target_date, _gate = is_at_or_after_skip_gate(
            meal_period=meal_period,
            service_date=service_date,
            now_local=now_local,
            meal_off_settings=meal_off,
        )

    result.service_date = target_date
    if not due:
        result.skipped_before_gate = True
        logger.info('Auto meal skip before gate: %s', result.as_log_dict())
        return result

    def _execute() -> AutoMealSkipRunResult:
        run = None
        if not dry_run:
            run = _claim_or_resume_run(target_date, meal_period)
            if run is None:
                result.already_completed = True
                existing = AutoMealSkipRun.objects.filter(
                    service_date=target_date,
                    meal_period=meal_period,
                ).first()
                if existing is not None:
                    result.checked = existing.checked_count
                    result.skipped = existing.skipped_count
                    result.failed = existing.error_count
                    result.candidate_count = existing.checked_count
                logger.info('Auto meal skip already completed: %s', result.as_log_dict())
                return result

        qs = eligible_skip_queryset(target_date, meal_period)
        delivery_ids = list(qs.values_list('id', flat=True))
        result.candidate_count = len(delivery_ids)

        if dry_run:
            logger.info('Auto meal skip dry-run: %s', result.as_log_dict())
            return result

        assert run is not None
        try:
            for delivery_id in delivery_ids:
                result.checked += 1
                try:
                    outcome = _system_skip_delivery(delivery_id)
                except Exception:
                    result.failed += 1
                    result.failures.append(
                        SlotFailure(
                            delivery_public_id=str(delivery_id),
                            code='UNEXPECTED',
                            message='Unexpected error during auto meal-skip',
                        )
                    )
                    logger.exception(
                        'Unexpected auto meal-skip error delivery_id=%s',
                        delivery_id,
                    )
                    continue

                if outcome == 'skipped':
                    result.skipped += 1
                elif outcome == 'preserved':
                    result.preserved += 1
                # already_terminal: counted as checked only

            run.status = AutoMealSkipRun.Status.COMPLETED
            run.checked_count = result.checked
            run.skipped_count = result.skipped
            run.error_count = result.failed
            run.finished_at = timezone.now()
            run.error_text = ''
            run.save(
                update_fields=[
                    'status',
                    'checked_count',
                    'skipped_count',
                    'error_count',
                    'finished_at',
                    'error_text',
                    'updated_at',
                ]
            )
        except Exception as exc:
            run.status = AutoMealSkipRun.Status.FAILED
            run.checked_count = result.checked
            run.skipped_count = result.skipped
            run.error_count = result.failed
            run.error_text = str(exc)
            run.finished_at = timezone.now()
            run.save(
                update_fields=[
                    'status',
                    'checked_count',
                    'skipped_count',
                    'error_count',
                    'error_text',
                    'finished_at',
                    'updated_at',
                ]
            )
            raise

        logger.info('Auto meal skip finished: %s', result.as_log_dict())
        return result

    if not acquire_lock:
        return _execute()

    try:
        with auto_meal_skip_process_lock(meal_period):
            return _execute()
    except AutoMealSkipLockError:
        result.lock_busy = True
        logger.warning('Auto meal skip lock busy: %s', result.as_log_dict())
        return result


def run_auto_meal_skip_all_periods(
    *,
    service_date: date | None = None,
    dry_run: bool = False,
    force: bool = False,
    acquire_lock: bool = True,
    now_local: datetime | None = None,
) -> list[AutoMealSkipRunResult]:
    """Run lunch then dinner passes (independent gates)."""
    results = []
    for period in (
        OrderDelivery.MealPeriod.LUNCH,
        OrderDelivery.MealPeriod.DINNER,
    ):
        results.append(
            run_auto_meal_skip(
                service_date=service_date,
                meal_period=period,
                dry_run=dry_run,
                force=force,
                acquire_lock=acquire_lock,
                now_local=now_local,
            )
        )
    return results
