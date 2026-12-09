from django.core.management.base import BaseCommand

from support.services.auto_reply import process_due_auto_replies


class Command(BaseCommand):
    help = (
        'Process due Support Auto Reply pending jobs (Messenger-style delayed replies). '
        'Intended for managed cron about once per minute.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Claim and release due jobs without sending; report counts only.',
        )

    def handle(self, *args, **options):
        result = process_due_auto_replies(dry_run=options['dry_run'])
        payload = result.as_log_dict()
        self.stdout.write(
            'process_support_auto_replies '
            f"dry_run={options['dry_run']} "
            f"claimed={payload['claimed']} sent={payload['sent']} "
            f"skipped={payload['skipped']} cancelled={payload['cancelled']}"
        )
