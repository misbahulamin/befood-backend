# Generated for add-automatic-meal-skip-cron

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0028_long_meal_block_auto_cancel'),
    ]

    operations = [
        migrations.CreateModel(
            name='AutoMealSkipRun',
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
                    'service_date',
                    models.DateField(
                        help_text=(
                            'Business service date (meal-off timezone) this pass covers.'
                        ),
                    ),
                ),
                (
                    'meal_period',
                    models.CharField(
                        choices=[
                            ('lunch', 'Lunch'),
                            ('dinner', 'Dinner'),
                        ],
                        help_text='lunch or dinner period for this pass.',
                        max_length=10,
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
                ('checked_count', models.PositiveIntegerField(default=0)),
                ('skipped_count', models.PositiveIntegerField(default=0)),
                ('error_count', models.PositiveIntegerField(default=0)),
                ('error_text', models.TextField(blank=True, default='')),
                ('started_at', models.DateTimeField(auto_now_add=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Auto meal-skip run',
                'verbose_name_plural': 'Auto meal-skip runs',
                'ordering': ['-service_date', 'meal_period'],
            },
        ),
        migrations.AddConstraint(
            model_name='automealskiprun',
            constraint=models.UniqueConstraint(
                fields=('service_date', 'meal_period'),
                name='unique_auto_meal_skip_run_date_period',
            ),
        ),
    ]
