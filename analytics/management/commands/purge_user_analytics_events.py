"""Delete raw UserActivityEvent rows older than retention; keep aggregates."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from analytics.models import UserActivityEvent


class Command(BaseCommand):
    help = (
        'Purge raw UserActivityEvent rows older than ANALYTICS_RAW_EVENT_RETENTION_DAYS. '
        'Does not delete DailyEngagementAggregate, RetentionCohortAggregate, or '
        'non-analytics domain history.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Count eligible rows without deleting.',
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            default=1000,
            help='Delete batch size (default 1000).',
        )
        parser.add_argument(
            '--retention-days',
            type=int,
            default=0,
            help='Override retention days (0 = use settings).',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        batch_size = max(1, int(options['batch_size'] or 1000))
        retention = int(options['retention_days'] or 0)
        if retention <= 0:
            retention = int(getattr(settings, 'ANALYTICS_RAW_EVENT_RETENTION_DAYS', 90))
        cutoff = timezone.now() - timedelta(days=retention)

        base_qs = UserActivityEvent.objects.filter(received_at__lt=cutoff)
        eligible = base_qs.count()
        self.stdout.write(
            f'retention_days={retention} cutoff={cutoff.isoformat()} '
            f'eligible={eligible} dry_run={dry_run}'
        )
        if dry_run or eligible == 0:
            self.stdout.write(self.style.SUCCESS(f'deleted=0 eligible={eligible}'))
            return

        deleted_total = 0
        while True:
            batch_ids = list(base_qs.values_list('pk', flat=True)[:batch_size])
            if not batch_ids:
                break
            with transaction.atomic():
                deleted, _ = UserActivityEvent.objects.filter(pk__in=batch_ids).delete()
            deleted_total += deleted
            self.stdout.write(f'batch_deleted={deleted} running_total={deleted_total}')

        self.stdout.write(
            self.style.SUCCESS(
                f'deleted={deleted_total} eligible={eligible} retention_days={retention}'
            )
        )
