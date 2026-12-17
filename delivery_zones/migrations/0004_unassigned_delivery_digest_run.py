from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('delivery_zones', '0003_backfill_default_sub_locations'),
    ]

    operations = [
        migrations.CreateModel(
            name='UnassignedDeliveryDigestRun',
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
                            'Business service date (meal-off timezone) this digest covers.'
                        ),
                    ),
                ),
                (
                    'meal_period',
                    models.CharField(
                        choices=[('lunch', 'Lunch'), ('dinner', 'Dinner')],
                        help_text='lunch or dinner period for this digest pass.',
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
                ('candidate_count', models.PositiveIntegerField(default=0)),
                ('email_sent', models.BooleanField(default=False)),
                ('error_text', models.TextField(blank=True, default='')),
                ('started_at', models.DateTimeField(auto_now_add=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Unassigned delivery digest run',
                'verbose_name_plural': 'Unassigned delivery digest runs',
                'ordering': ['-service_date', 'meal_period'],
            },
        ),
        migrations.AddConstraint(
            model_name='unassigneddeliverydigestrun',
            constraint=models.UniqueConstraint(
                fields=('service_date', 'meal_period'),
                name='unique_unassigned_digest_run_date_period',
            ),
        ),
    ]
