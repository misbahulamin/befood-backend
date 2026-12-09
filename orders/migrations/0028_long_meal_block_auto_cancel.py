# Generated for auto-cancel-long-meal-block-subscriptions

from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0027_subscription_delivery_fee_method'),
    ]

    operations = [
        migrations.AddField(
            model_name='orderwalletsettings',
            name='max_meal_block_days',
            field=models.PositiveIntegerField(
                default=45,
                help_text=(
                    'Maximum inclusive business days a customer may remain on a '
                    'low-balance meal block before automatic subscription cancellation.'
                ),
                validators=[MinValueValidator(1)],
            ),
        ),
        migrations.CreateModel(
            name='LongMealBlockCancelRun',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                (
                    'target_date',
                    models.DateField(
                        help_text='Business date (meal-off timezone) this pass covers.',
                        unique=True,
                    ),
                ),
                (
                    'status',
                    models.CharField(
                        choices=[
                            ('running', 'Running'),
                            ('completed', 'Completed'),
                            ('failed', 'Failed'),
                        ],
                        db_index=True,
                        default='running',
                        max_length=20,
                    ),
                ),
                ('cancelled_count', models.PositiveIntegerField(default=0)),
                ('due_count', models.PositiveIntegerField(default=0)),
                ('manual_review_count', models.PositiveIntegerField(default=0)),
                (
                    'email_state',
                    models.CharField(
                        choices=[
                            ('not_required', 'Not required'),
                            ('pending', 'Pending'),
                            ('sent', 'Sent'),
                        ],
                        default='pending',
                        max_length=20,
                    ),
                ),
                ('error_text', models.TextField(blank=True, default='')),
                ('started_at', models.DateTimeField(auto_now_add=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Long meal-block cancel run',
                'verbose_name_plural': 'Long meal-block cancel runs',
                'ordering': ['-target_date'],
            },
        ),
    ]
