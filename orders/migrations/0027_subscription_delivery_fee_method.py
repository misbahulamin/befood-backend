# Generated manually for automated delivery-fee management

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0026_test_meal_order_and_settings'),
    ]

    operations = [
        migrations.AddField(
            model_name='customersubscription',
            name='delivery_fee_method',
            field=models.CharField(
                blank=True,
                choices=[('per_meal', 'Per meal'), ('monthly', 'Monthly')],
                db_index=True,
                help_text='Subscription-bound delivery fee method. Blank = legacy/unset (never auto-billed until assigned).',
                max_length=20,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='customersubscription',
            name='delivery_fee_amount_snapshot',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Quoted fee amount snapshotted at subscribe/modify time (BDT).',
                max_digits=12,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='customersubscription',
            name='delivery_fee_rule_code_snapshot',
            field=models.CharField(
                blank=True,
                default='',
                help_text='Pricing rule code snapshotted at subscribe/modify time.',
                max_length=64,
            ),
        ),
        migrations.AddField(
            model_name='customersubscription',
            name='delivery_fee_pricing_snapshot',
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text='Full pricing inputs/outputs snapshotted at subscribe/modify time.',
            ),
        ),
    ]
