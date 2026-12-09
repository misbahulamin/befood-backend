"""Cron entry: cancel subscriptions after over-long low-balance meal blocks."""

from django.core.management.base import BaseCommand

from orders.services.long_meal_block_cancel import run_long_meal_block_cancel_pass


class Command(BaseCommand):
    help = (
        'Cancel active subscriptions whose low-balance meal block exceeded the '
        'configured maximum, after delivery-fee checks. Self-gates to dinner '
        'off time minus one hour (MealOffSettings timezone). Idempotent per '
        'business date.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Ignore the dinner-off schedule gate (ops / tests).',
        )

    def handle(self, *args, **options):
        result = run_long_meal_block_cancel_pass(force=options['force'])
        payload = result.as_log_dict()
        line = (
            'cancel_long_meal_block_subscriptions '
            f"target_date={payload['target_date']} "
            f"skipped_before_gate={payload['skipped_before_gate']} "
            f"already_completed={payload['already_completed']} "
            f"cancelled={payload['cancelled_count']} "
            f"due={payload['due_count']} "
            f"manual_review={payload['manual_review_count']} "
            f"email_sent={payload['email_sent']} "
            f"email_state={payload['email_state']} "
            f"errors={payload['errors']}"
        )
        self.stdout.write(line)
