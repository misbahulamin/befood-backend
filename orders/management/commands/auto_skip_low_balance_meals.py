"""Cron entry: system-skip still-scheduled meals for low-balance blocked customers."""

from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from orders.models import OrderDelivery
from orders.services.auto_meal_skip import (
    AutoMealSkipRunResult,
    business_today,
    run_auto_meal_skip,
    run_auto_meal_skip_all_periods,
)


class Command(BaseCommand):
    help = (
        'System-skip live scheduled meal deliveries for customers who remain '
        'low-balance meal-blocked after meal-off cutoff + 10 minutes. Self-gates '
        'on MealOffSettings; intended for every-minute managed cron.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--meal-period',
            type=str,
            required=False,
            default=None,
            choices=[
                OrderDelivery.MealPeriod.LUNCH,
                OrderDelivery.MealPeriod.DINNER,
            ],
            help='lunch or dinner (omit to evaluate both periods independently).',
        )
        parser.add_argument(
            '--date',
            type=str,
            default=None,
            help='Service date YYYY-MM-DD (defaults to meal-off timezone business today).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List candidate count only; do not mutate deliveries or ledger.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Bypass the cutoff+10 schedule gate (ops / tests).',
        )
        parser.add_argument(
            '--no-lock',
            action='store_true',
            help='Skip process lock (tests / emergency only).',
        )

    def handle(self, *args, **options):
        service_date = None
        if options['date']:
            try:
                service_date = datetime.strptime(options['date'], '%Y-%m-%d').date()
            except ValueError as exc:
                raise CommandError('Invalid --date; use YYYY-MM-DD.') from exc
        else:
            service_date = business_today()

        meal_period = options['meal_period']
        common = {
            'service_date': service_date,
            'dry_run': options['dry_run'],
            'force': options['force'],
            'acquire_lock': not options['no_lock'],
        }

        if meal_period:
            results = [run_auto_meal_skip(meal_period=meal_period, **common)]
        else:
            results = run_auto_meal_skip_all_periods(**common)

        any_lock_busy = False
        any_disabled = False
        for result in results:
            self._print_summary(result)
            if result.lock_busy:
                any_lock_busy = True
            if result.disabled:
                any_disabled = True

        if any_lock_busy:
            raise CommandError('Another auto meal-skip run holds the process lock.')
        if any_disabled:
            self.stdout.write(
                self.style.WARNING('AUTO_MEAL_SKIP_ENABLED is False; no work done.')
            )

    def _print_summary(self, result: AutoMealSkipRunResult) -> None:
        payload = result.as_log_dict()
        line = (
            f"auto_skip_low_balance_meals service_date={payload['service_date']} "
            f"meal_period={payload['meal_period']} dry_run={payload['dry_run']} "
            f"disabled={payload['disabled']} lock_busy={payload['lock_busy']} "
            f"skipped_before_gate={payload['skipped_before_gate']} "
            f"already_completed={payload['already_completed']} "
            f"checked={payload['checked']} skipped={payload['skipped']} "
            f"preserved={payload['preserved']} failed={payload['failed']}"
        )
        self.stdout.write(line)
        for failure in result.failures:
            self.stderr.write(
                f"  failure public_id={failure.delivery_public_id} "
                f"code={failure.code or 'UNKNOWN'} detail={failure.message}"
            )
