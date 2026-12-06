from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meals', '0017_instant_meal_settings'),
    ]

    operations = [
        migrations.AddField(
            model_name='mealcategory',
            name='is_free_delivery',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'When true, subscription delivery fee is waived for this plan '
                    '(live flag at quote/charge time; toggling affects active subscribers).'
                ),
            ),
        ),
    ]
