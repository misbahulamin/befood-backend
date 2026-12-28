from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from delivery_zones.services.unassigned_digest import (
    VALID_MEAL_PERIODS,
    VALID_SLOTS,
    UnassignedDigestRunResult,
    business_today,
    run_unassigned_delivery_digest,
    run_unassigned_delivery_digest_all_periods,
)
from orders.models import OrderDelivery


class Command(BaseCommand):
    help = (
        'Email verified admins a digest of customers who still lack an operational '
        'delivery_sub_location (active subscribers + Test Meal users). Self-gates on '
        'MealOffSettings meal-off deadline + 5 minutes per lunch/dinner period; '
        'intended for every-minute managed cron.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Report candidate count only; do not send email or complete ledger.',
        )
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
            '--force',
            action='store_true',
            help='Bypass the meal-off+5m schedule gate (ops / tests).',
        )
        parser.add_argument(
            '--slot',
            type=str,
            default=None,
            choices=sorted(VALID_SLOTS),
            help=(
                'Deprecated. Optional log label only (evening|night). '
                'Does not select meal period; prefer --meal-period.'
            ),
        )

    def handle(self, *args, **options):
        meal_period = options.get('meal_period')
        if meal_period is not None and meal_period not in VALID_MEAL_PERIODS:
            raise CommandError('Invalid --meal-period; use lunch or dinner.')

        slot = options.get('slot')
        if slot is not None and slot not in VALID_SLOTS:
            raise CommandError('Invalid --slot; use evening or night.')

        service_date = None
        if options['date']:
            try:
                service_date = datetime.strptime(options['date'], '%Y-%m-%d').date()
            except ValueError as exc:
                raise CommandError('Invalid --date; use YYYY-MM-DD.') from exc
        else:
            service_date = business_today()

        common = {
            'service_date': service_date,
            'dry_run': options['dry_run'],
            'force': options['force'],
            'slot': slot,
        }

        if meal_period:
            results = [run_unassigned_delivery_digest(meal_period=meal_period, **common)]
        else:
            results = run_unassigned_delivery_digest_all_periods(**common)

        any_errors = False
        for result in results:
            self._print_summary(result)
            if result.errors:
                any_errors = True

        if any_errors:
            raise CommandError(
                'send_unassigned_delivery_digest completed with errors'
            )

    def _print_summary(self, result: UnassignedDigestRunResult) -> None:
        payload = result.as_log_dict()
        line = (
            f"send_unassigned_delivery_digest "
            f"service_date={payload['service_date']} "
            f"meal_period={payload['meal_period']} "
            f"dry_run={payload['dry_run']} "
            f"slot={payload['slot']} "
            f"skipped_before_gate={payload['skipped_before_gate']} "
            f"already_completed={payload['already_completed']} "
            f"candidate_count={payload['candidate_count']} "
            f"email_sent={payload['email_sent']} "
            f"errors={payload['errors']}"
        )
        self.stdout.write(line)
        for row in result.rows:
            self.stdout.write(
                f"  customer_id={row.customer_id} name={row.name} "
                f"user_type={row.user_type} phone={row.phone} "
                f"email={row.email} deep_link={row.deep_link}"
            )
