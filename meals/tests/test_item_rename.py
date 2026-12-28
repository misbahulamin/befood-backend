"""`Ingredient` became `Item`; the table, API fields and old address must keep working."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from meals.models import Item, MealCyclePlanLine, MonthlyMenuSlotItem
from user_management.models import AdminProfile


class ItemStorageTests(TestCase):
    def test_live_table_and_columns_keep_their_names(self):
        self.assertEqual(Item._meta.db_table, 'meals_ingredient')
        for model in (MealCyclePlanLine, MonthlyMenuSlotItem):
            self.assertEqual(model._meta.get_field('ingredient').column, 'ingredient_id')


class ItemAddressTests(TestCase):
    def setUp(self):
        admin = get_user_model().objects.create_user(username='item-admin', password='x')
        AdminProfile.objects.create(user=admin, is_verified=True)
        admin.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        self.client = APIClient()
        self.client.force_authenticate(user=admin)

    def test_new_and_former_address_serve_the_same_records(self):
        created = self.client.post(
            reverse('meals:items-list'),
            {'name': 'Khichuri', 'cost_per_customer': '25.000000'},
            format='json',
        )
        self.assertEqual(created.status_code, 201, created.data)
        former = self.client.get(
            reverse('meals:ingredients-detail', kwargs={'public_id': created.data['public_id']})
        )
        self.assertEqual(former.status_code, 200)
        self.assertEqual(former.data, created.data)

        updated = self.client.patch(
            reverse('meals:ingredients-detail', kwargs={'public_id': created.data['public_id']}),
            {'cost_per_customer': '30.000000'},
            format='json',
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(Item.objects.get(name='Khichuri').cost_per_customer, Decimal('30'))

    def test_new_address_is_for_admins_only(self):
        self.assertIn(APIClient().get(reverse('meals:items-list')).status_code, (401, 403))
