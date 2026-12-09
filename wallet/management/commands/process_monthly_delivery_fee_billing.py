"""Batched monthly delivery-fee billing worker."""

from django.core.management.base import BaseCommand

from wallet.services.monthly_delivery_fee_billing import (
    process_monthly_delivery_fee_billing_batch,
)


class Command(BaseCommand):
    help = (
        'Process eligible monthly delivery-fee billings in batches '
        '(window-gated; skip_locked-safe per customer attempt).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--batch-size',
            type=int,
            default=100,
            help='Page size for subscription/customer iteration (default 100).',
        )
        parser.add_argument('--payment-month', type=int, default=None)
        parser.add_argument('--payment-year', type=int, default=None)
        parser.add_argument(
            '--force-outside-window',
            action='store_true',
            help='Allow new automatic attempts outside the configured billing window.',
        )

    def handle(self, *args, **options):
        stats = process_monthly_delivery_fee_billing_batch(
            batch_size=options['batch_size'],
            payment_month=options['payment_month'],
            payment_year=options['payment_year'],
            force_outside_window=options['force_outside_window'],
        )
        self.stdout.write(self.style.SUCCESS(f'Monthly delivery-fee billing: {stats}'))
