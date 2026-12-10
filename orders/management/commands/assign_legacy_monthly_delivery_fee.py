"""Ops: assign delivery_fee_method=monthly to active blank-method subscriptions."""

from django.core.management.base import BaseCommand

from orders.services.legacy_monthly_delivery_fee_assignment import (
    assign_monthly_to_blank_active_subscriptions,
)


class Command(BaseCommand):
    help = (
        'Assign delivery_fee_method=monthly on active subscriptions whose method '
        'is blank/null/empty. Does not overwrite per_meal or already-monthly, '
        'does not charge wallets, and does not rewrite fee snapshots. '
        'Always run with --dry-run first on production.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help=(
                'Report counts only; do not persist delivery_fee_method changes. '
                'Recommended before any write run.'
            ),
        )
        parser.add_argument(
            '--write',
            action='store_true',
            help=(
                'Persist delivery_fee_method=monthly for eligible blank actives. '
                'Without --write the command defaults to dry-run.'
            ),
        )

    def handle(self, *args, **options):
        # Default to dry-run unless --write is explicitly passed.
        # If both flags are set, --dry-run wins (safest).
        dry_run = True
        if options['write'] and not options['dry_run']:
            dry_run = False
        elif not options['write'] and not options['dry_run']:
            self.stdout.write(
                self.style.WARNING(
                    'No --write flag: defaulting to dry-run. '
                    'Pass --write to persist changes after reviewing counts.'
                )
            )

        self.stdout.write(
            'Filter: status=active AND (delivery_fee_method IS NULL OR empty) '
            '→ set monthly. Excludes per_meal and already-monthly.'
        )
        result = assign_monthly_to_blank_active_subscriptions(dry_run=dry_run)
        payload = result.as_log_dict()
        mode = 'dry_run' if result.dry_run else 'write'
        self.stdout.write(
            f'assign_legacy_monthly_delivery_fee mode={mode} '
            f"target={payload['target_count']} "
            f"updated={payload['updated_count']} "
            f"already_monthly={payload['already_monthly_count']} "
            f"per_meal_skipped={payload['per_meal_skipped_count']} "
            f"non_active_blank_excluded={payload['non_active_blank_excluded_count']} "
            f"invalid_meal_period_snapshot="
            f"{payload['invalid_meal_period_snapshot_count']}"
        )
        if result.dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Would update {result.target_count} subscription(s). '
                    'No database method changes were persisted.'
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Updated {result.updated_count} subscription(s) to monthly. '
                    'No billing charge was performed by this command.'
                )
            )
