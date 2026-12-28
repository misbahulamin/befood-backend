from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError

from analytics.services.aggregation import aggregate_day, aggregate_range, business_today

BUSINESS_TZ = ZoneInfo('Asia/Dhaka')


class Command(BaseCommand):
    help = (
        'Aggregate product analytics daily KPIs (DAU, registrations, funnel, retention). '
        'Defaults to previous Asia/Dhaka calendar day.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--date',
            type=str,
            default='',
            help='YYYY-MM-DD (Asia/Dhaka). Defaults to yesterday.',
        )
        parser.add_argument(
            '--from-date',
            type=str,
            default='',
            help='Inclusive start YYYY-MM-DD for range backfill.',
        )
        parser.add_argument(
            '--to-date',
            type=str,
            default='',
            help='Inclusive end YYYY-MM-DD for range backfill.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Compute aggregates without writing.',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        from_date = (options.get('from_date') or '').strip()
        to_date = (options.get('to_date') or '').strip()
        single = (options.get('date') or '').strip()

        try:
            if from_date or to_date:
                if not from_date or not to_date:
                    raise CommandError('Provide both --from-date and --to-date.')
                start = datetime.strptime(from_date, '%Y-%m-%d').date()
                end = datetime.strptime(to_date, '%Y-%m-%d').date()
                if end < start:
                    raise CommandError('--to-date must be >= --from-date.')
                results = aggregate_range(start, end, dry_run=dry_run)
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Aggregated {len(results)} day(s) dry_run={dry_run}'
                    )
                )
                return

            if single:
                day = datetime.strptime(single, '%Y-%m-%d').date()
            else:
                day = business_today() - timedelta(days=1)
            payload = aggregate_day(day, dry_run=dry_run)
            self.stdout.write(
                self.style.SUCCESS(
                    f"date={payload['date']} dau={payload['dau']} "
                    f"sessions={payload['sessions']} dry_run={dry_run}"
                )
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
