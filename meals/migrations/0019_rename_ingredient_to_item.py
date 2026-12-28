"""
Rename the model `Ingredient` to `Item` without touching its data.

The table keeps its name (`meals_ingredient`) and so do the foreign key columns, so PostgreSQL
gets no DDL. The previous release keeps working on this schema, during the deploy and after a
code rollback. Only the content type and its four permissions are renamed.
"""

from decimal import Decimal

import django.core.validators
from django.db import migrations, models

ACTIONS = ('add', 'change', 'delete', 'view')


def _rename_permissions(apps, schema_editor, old, new):
    Permission = apps.get_model('auth', 'Permission')
    permissions = Permission.objects.using(schema_editor.connection.alias)
    for action in ACTIONS:
        # The content type is `item` after the rename and `ingredient` before a reverse.
        permissions.filter(
            content_type__app_label='meals',
            content_type__model__in=('ingredient', 'item'),
            codename=f'{action}_{old}',
        ).update(codename=f'{action}_{new}', name=f'Can {action} {new}')


def forwards(apps, schema_editor):
    _rename_permissions(apps, schema_editor, 'ingredient', 'item')


def backwards(apps, schema_editor):
    _rename_permissions(apps, schema_editor, 'item', 'ingredient')


class Migration(migrations.Migration):

    dependencies = [
        ('meals', '0018_mealcategory_is_free_delivery'),
        # These apps have foreign keys to `meals.Ingredient`, so they must exist before the rename.
        ('inventory', '0001_inventory_and_wallet_types'),
        ('search', '0001_initial'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        # Pins the current table name first, so that the rename below does not rename the table.
        migrations.AlterModelTable(name='ingredient', table='meals_ingredient'),
        migrations.RenameModel(old_name='Ingredient', new_name='Item'),
        migrations.RunPython(forwards, backwards),
        # Help texts only.
        migrations.AlterField(
            model_name="instantmealsettings",
            name="profit_percent",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("50.00"),
                help_text="Profit percent applied to Instant Meal item cost only.",
                max_digits=5,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0")),
                    django.core.validators.MaxValueValidator(Decimal("1000")),
                ],
            ),
        ),
        migrations.AlterField(
            model_name="item",
            name="cost_per_customer",
            field=models.DecimalField(
                blank=True,
                decimal_places=6,
                help_text="Optional per-serving cooking cost for one customer or one piece. Leave empty when unknown. Ignored when kg pricing is complete. Required before the item is used on a meal-cycle plan.",
                max_digits=12,
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.000001"))
                ],
            ),
        ),
        migrations.AlterField(
            model_name="item",
            name="is_customer_visible",
            field=models.BooleanField(
                default=True,
                help_text="When false, item is used for costing/admin schedules but omitted from customer menus.",
            ),
        ),
        migrations.AlterField(
            model_name="mealcycleplanline",
            name="product_role",
            field=models.CharField(
                choices=[
                    ("main", "Main"),
                    ("side", "Side"),
                    ("staple", "Staple"),
                    ("seasoning", "Seasoning"),
                    ("other", "Other"),
                ],
                help_text="Serving role for this item within this meal package cycle plan.",
                max_length=20,
            ),
        ),
    ]
