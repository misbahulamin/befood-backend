from django.db import migrations


def seed_forward(apps, schema_editor):
    # Import runtime seed so HTML content stays in one place.
    from policies.services.seed import seed_policy_catalog

    seed_policy_catalog()


def seed_reverse(apps, schema_editor):
    PolicyType = apps.get_model('policies', 'PolicyType')
    PolicyItem = apps.get_model('policies', 'PolicyItem')
    types = PolicyType.objects.filter(
        slug__in=['privacy-policy', 'terms-and-conditions']
    )
    PolicyItem.objects.filter(type__in=types).delete()
    types.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_forward, seed_reverse),
    ]
