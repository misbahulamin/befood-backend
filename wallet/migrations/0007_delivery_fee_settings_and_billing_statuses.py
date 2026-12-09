# Generated manually for automated delivery-fee management

import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


def seed_delivery_fee_defaults(apps, schema_editor):
    DeliveryFeeSettings = apps.get_model('wallet', 'DeliveryFeeSettings')
    DeliveryFeePricingTier = apps.get_model('wallet', 'DeliveryFeePricingTier')
    DeliveryFeeSettings.objects.get_or_create(
        pk=1,
        defaults={
            'per_meal_enabled': True,
            'monthly_enabled': True,
            'per_meal_amount': Decimal('20.00'),
            'monthly_lunch_amount': Decimal('200.00'),
            'monthly_dinner_amount': Decimal('200.00'),
            'billing_start_day': 5,
            'billing_end_day': 15,
            'min_wallet_balance_for_fee': Decimal('400.00'),
            'automation_enabled': False,
            'retry_delay_minutes': 10,
            'billing_timezone': 'Asia/Dhaka',
        },
    )
    if not DeliveryFeePricingTier.objects.exists():
        DeliveryFeePricingTier.objects.bulk_create(
            [
                DeliveryFeePricingTier(
                    min_subscribers=1,
                    max_subscribers=2,
                    amount=Decimal('400.00'),
                    is_active=True,
                    sort_order=10,
                    code='both_sub_1_2',
                ),
                DeliveryFeePricingTier(
                    min_subscribers=3,
                    max_subscribers=4,
                    amount=Decimal('350.00'),
                    is_active=True,
                    sort_order=20,
                    code='both_sub_3_4',
                ),
                DeliveryFeePricingTier(
                    min_subscribers=5,
                    max_subscribers=None,
                    amount=Decimal('300.00'),
                    is_active=True,
                    sort_order=30,
                    code='both_sub_5_plus',
                ),
            ]
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0026_test_meal_order_and_settings'),
        ('wallet', '0006_delivery_fee_payment'),
    ]

    operations = [
        migrations.CreateModel(
            name='DeliveryFeeSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('per_meal_enabled', models.BooleanField(default=True, help_text='When true, new subscriptions may select per-meal delivery fee.')),
                ('monthly_enabled', models.BooleanField(default=True, help_text='When true, new subscriptions may select monthly delivery fee.')),
                ('per_meal_amount', models.DecimalField(decimal_places=2, default=Decimal('20.00'), help_text='Per-meal delivery fee amount (BDT).', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('monthly_lunch_amount', models.DecimalField(decimal_places=2, default=Decimal('200.00'), help_text='Monthly fee for lunch-only subscriptions (BDT).', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('monthly_dinner_amount', models.DecimalField(decimal_places=2, default=Decimal('200.00'), help_text='Monthly fee for dinner-only subscriptions (BDT).', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('billing_start_day', models.PositiveSmallIntegerField(default=5, help_text='First day-of-month (billing timezone) for automatic monthly billing.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(28)])),
                ('billing_end_day', models.PositiveSmallIntegerField(default=15, help_text='Last day-of-month (billing timezone) for automatic monthly billing.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(28)])),
                ('min_wallet_balance_for_fee', models.DecimalField(decimal_places=2, default=Decimal('400.00'), help_text='Minimum wallet balance required before attempting a monthly fee debit.', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.00'))])),
                ('automation_enabled', models.BooleanField(default=False, help_text='When false, the monthly billing job does not create new paid debits.')),
                ('retry_delay_minutes', models.PositiveIntegerField(default=10, help_text='Minutes after a successful recharge before pending monthly fees become retry-eligible.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(1440)])),
                ('billing_timezone', models.CharField(default='Asia/Dhaka', help_text='IANA timezone used for billing window day-of-month evaluation.', max_length=64)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Delivery fee settings',
                'verbose_name_plural': 'Delivery fee settings',
            },
        ),
        migrations.CreateModel(
            name='DeliveryFeePricingTier',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('min_subscribers', models.PositiveIntegerField(help_text='Inclusive lower bound of distinct active subscribers in the sub-location.', validators=[django.core.validators.MinValueValidator(1)])),
                ('max_subscribers', models.PositiveIntegerField(blank=True, help_text='Inclusive upper bound; null means open-ended (N+).', null=True, validators=[django.core.validators.MinValueValidator(1)])),
                ('amount', models.DecimalField(decimal_places=2, help_text='Monthly Both fee for this subscriber-count band (BDT).', max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('is_active', models.BooleanField(default=True)),
                ('sort_order', models.PositiveIntegerField(default=0)),
                ('code', models.CharField(blank=True, default='', help_text='Stable rule code snapshotted onto billing records (e.g. both_sub_1_2).', max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Delivery fee pricing tier',
                'verbose_name_plural': 'Delivery fee pricing tiers',
                'ordering': ['sort_order', 'min_subscribers', 'id'],
            },
        ),
        migrations.AddConstraint(
            model_name='deliveryfeepricingtier',
            constraint=models.CheckConstraint(condition=models.Q(('max_subscribers__isnull', True), ('max_subscribers__gte', models.F('min_subscribers')), _connector='OR'), name='delivery_fee_tier_max_gte_min'),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='subscription',
            field=models.ForeignKey(blank=True, help_text='Subscription that owned the fee method at billing time.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='delivery_fee_payments', to='orders.customersubscription'),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='failure_reason',
            field=models.CharField(blank=True, default='', help_text='Machine-readable last failure / skip / review reason code.', max_length=255),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='next_retry_at',
            field=models.DateTimeField(blank=True, db_index=True, help_text='Earliest time a pending billing may be retried.', null=True),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='paid_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='pricing_snapshot',
            field=models.JSONField(blank=True, default=dict, help_text='Immutable pricing inputs (subscriber count, tier, method, amounts).'),
        ),
        migrations.AddField(
            model_name='deliveryfeepayment',
            name='success_notified_at',
            field=models.DateTimeField(blank=True, help_text='Set after the single success notification is sent for this billing.', null=True),
        ),
        migrations.AlterField(
            model_name='deliveryfeepayment',
            name='amount',
            field=models.DecimalField(blank=True, decimal_places=2, help_text='Projected or collected fee amount (BDT). Null until priced.', max_digits=12, null=True, validators=[django.core.validators.MinValueValidator(Decimal('0.00'))]),
        ),
        migrations.AlterField(
            model_name='deliveryfeepayment',
            name='reason',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AlterField(
            model_name='deliveryfeepayment',
            name='status',
            field=models.CharField(choices=[('pending', 'Pending'), ('processing', 'Processing'), ('paid', 'Paid'), ('failed', 'Failed'), ('skipped', 'Skipped'), ('requires_review', 'Requires review'), ('reversed', 'Reversed')], db_index=True, default='pending', max_length=20),
        ),
        migrations.AlterField(
            model_name='deliveryfeepayment',
            name='wallet_transaction',
            field=models.OneToOneField(blank=True, help_text='Set when status becomes paid; null for unpaid lifecycle states.', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='delivery_fee_payment', to='wallet.wallettransaction'),
        ),
        migrations.AddIndex(
            model_name='deliveryfeepayment',
            index=models.Index(fields=['status', 'next_retry_at'], name='wallet_deli_status_7b4f2e_idx'),
        ),
        migrations.RunPython(seed_delivery_fee_defaults, noop_reverse),
    ]
