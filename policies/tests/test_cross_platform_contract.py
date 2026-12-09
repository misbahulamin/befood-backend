"""
Cross-platform contract smoke for Terms & Policy (task 8.2).

Validates the public catalog shape shared by website + mobile clients, and that
publish / unpublish / inactive visibility matches admin mutations.
"""

from django.test import TestCase
from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APIClient

from policies.models import PolicyItem, PolicyType


REQUIRED_TYPE_KEYS = {'public_id', 'name', 'slug', 'sort_order', 'items'}
REQUIRED_ITEM_KEYS = {'public_id', 'title', 'content', 'sort_order'}
FORBIDDEN_KEYS = {'id', 'is_published', 'is_active', 'created_by', 'updated_by', 'published_at'}


class CrossPlatformPolicyContractTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.public_url = reverse('policies:public-list')
        PolicyItem.objects.all().delete()
        PolicyType.objects.all().delete()

        self.type_a = PolicyType.objects.create(
            name='Privacy Policy',
            slug='privacy-policy',
            sort_order=0,
            is_active=True,
        )
        self.type_b = PolicyType.objects.create(
            name='Refund Policy',
            slug='refund-policy',
            sort_order=1,
            is_active=True,
        )
        self.item_a1 = PolicyItem.objects.create(
            type=self.type_a,
            title='Intro',
            content='<p>Privacy intro</p>',
            is_published=True,
            sort_order=0,
        )
        self.item_a2 = PolicyItem.objects.create(
            type=self.type_a,
            title='Draft only',
            content='<p>Hidden</p>',
            is_published=False,
            sort_order=1,
        )
        self.item_b1 = PolicyItem.objects.create(
            type=self.type_b,
            title='Refunds',
            content='<p>Refund rules</p>',
            is_published=True,
            sort_order=0,
        )

    def test_public_shape_matches_web_and_mobile_clients(self):
        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)
        self.assertEqual([row['slug'] for row in response.data], ['privacy-policy', 'refund-policy'])

        for row in response.data:
            self.assertTrue(REQUIRED_TYPE_KEYS.issubset(row.keys()))
            self.assertTrue(FORBIDDEN_KEYS.isdisjoint(row.keys()))
            for item in row['items']:
                self.assertTrue(REQUIRED_ITEM_KEYS.issubset(item.keys()))
                self.assertTrue(FORBIDDEN_KEYS.isdisjoint(item.keys()))

        privacy_items = response.data[0]['items']
        self.assertEqual([item['title'] for item in privacy_items], ['Intro'])
        self.assertIn('<p>', privacy_items[0]['content'])

    def test_unpublish_and_inactive_hide_from_public_clients(self):
        self.item_b1.is_published = False
        self.item_b1.save(update_fields=['is_published', 'updated_at'])

        response = self.client.get(self.public_url)
        self.assertEqual([row['slug'] for row in response.data], ['privacy-policy'])

        self.type_a.is_active = False
        self.type_a.save(update_fields=['is_active', 'updated_at'])
        empty = self.client.get(self.public_url)
        self.assertEqual(empty.data, [])

        self.type_a.is_active = True
        self.type_a.save(update_fields=['is_active', 'updated_at'])
        self.item_b1.is_published = True
        self.item_b1.save(update_fields=['is_published', 'updated_at'])
        restored = self.client.get(self.public_url)
        self.assertEqual(
            [row['slug'] for row in restored.data],
            ['privacy-policy', 'refund-policy'],
        )
