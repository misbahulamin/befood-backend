from django.core.management.base import BaseCommand

from policies.services import seed_policy_catalog


class Command(BaseCommand):
    help = (
        'Idempotently seed Privacy Policy (published) and Terms & Conditions '
        '(unpublished stub) Policy Types/Items.'
    )

    def handle(self, *args, **options):
        result = seed_policy_catalog()
        self.stdout.write(self.style.SUCCESS(f'Seeded policies: {result}'))
