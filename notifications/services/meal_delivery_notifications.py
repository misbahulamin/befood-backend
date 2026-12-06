"""Meal-delivered customer notify hook (currently a documented no-op)."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def notify_meal_delivered(delivery) -> None:
    """
    Intentional no-op: product disabled meal-delivered customer push and inbox.

    Kept as the single discoverable choke point so mark-delivered callers
    (admin, deliveryman, auto-delivery) still funnel through one helper.
    Never raises — delivery status and wallet charge must stay committed.
    """
    logger.debug(
        'meal_delivered customer notify disabled; skipped delivery_id=%s',
        getattr(delivery, 'pk', None),
    )
