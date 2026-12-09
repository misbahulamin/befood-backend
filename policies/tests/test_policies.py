from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.urls import resolve
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase

from user_management.models import AdminProfile, CustomerProfile

from policies.api.views import (
    PolicyItemViewSet,
    PolicyTypeViewSet,
    PublicPolicyCatalogViewSet,
)
from policies.models import PolicyItem, PolicyType
from policies.services import (
    PolicyTypeDeleteError,
    delete_policy_type,
    get_public_policy_catalog,
    sanitize_policy_content,
    seed_policy_catalog,
    visible_text,
)

User = get_user_model()


def _clear_policies() -> None:
    """Remove seeded + leftover rows so API/catalog tests stay isolated."""
    PolicyItem.objects.all().delete()
    PolicyType.objects.all().delete()


def _make_type(**overrides) -> PolicyType:
    defaults = {
        'name': 'Privacy Policy',
        'slug': 'privacy-policy',
        'sort_order': 0,
        'is_active': True,
    }
    defaults.update(overrides)
    policy_type = PolicyType(**defaults)
    policy_type.full_clean()
    policy_type.save()
    return policy_type


def _make_item(policy_type: PolicyType, **overrides) -> PolicyItem:
    defaults = {
        'type': policy_type,
        'title': 'Section One',
        'content': '<p>Safe policy content.</p>',
        'is_published': False,
        'sort_order': 0,
    }
    defaults.update(overrides)
    item = PolicyItem(**defaults)
    item.full_clean()
    item.save()
    return item


class SanitizePolicyContentTests(SimpleTestCase):
    def test_preserves_allowlisted_markup(self):
        html = (
            '<h2>Title</h2><p style="text-align: center"><strong>Bold</strong> '
            '<em>italic</em> <u>under</u></p><ul><li>One</li></ul>'
            '<blockquote>Quote</blockquote>'
            '<a href="https://befood.com.bd">Link</a>'
        )
        cleaned = sanitize_policy_content(html)
        self.assertIn('<h2>', cleaned)
        self.assertIn('<strong>', cleaned)
        self.assertIn('<em>', cleaned)
        self.assertIn('<u>', cleaned)
        self.assertIn('<ul>', cleaned)
        self.assertIn('<blockquote>', cleaned)
        self.assertIn('href="https://befood.com.bd"', cleaned)
        self.assertIn('text-align', cleaned)

    def test_strips_scripts_and_handlers(self):
        html = (
            '<p onclick="alert(1)">Hello</p>'
            '<script>alert(1)</script>'
            '<a href="javascript:alert(1)">Bad</a>'
        )
        cleaned = sanitize_policy_content(html)
        self.assertNotIn('script', cleaned.lower())
        self.assertNotIn('onclick', cleaned.lower())
        self.assertNotIn('javascript:', cleaned.lower())
        self.assertIn('Hello', cleaned)

    def test_visible_text_blank_for_empty_wrappers(self):
        self.assertEqual(visible_text('<p><br></p>'), '')
        self.assertEqual(visible_text('   '), '')


class PolicyCatalogServiceTests(TestCase):
    def setUp(self):
        _clear_policies()

    def test_public_catalog_filters_and_ordering(self):
        second = _make_type(name='Second', slug='second', sort_order=2)
        first = _make_type(name='First', slug='first', sort_order=1)
        empty = _make_type(name='Empty', slug='empty', sort_order=0)
        inactive = _make_type(
            name='Inactive',
            slug='inactive',
            sort_order=3,
            is_active=False,
        )
        _make_item(first, title='F1', is_published=True, sort_order=0)
        _make_item(second, title='S2', is_published=True, sort_order=2)
        _make_item(second, title='S1', is_published=True, sort_order=1)
        _make_item(second, title='Draft', is_published=False, sort_order=0)
        _make_item(empty, title='Only draft', is_published=False)
        _make_item(inactive, title='Hidden', is_published=True)

        catalog = list(get_public_policy_catalog())
        self.assertEqual([t.slug for t in catalog], ['first', 'second'])
        self.assertEqual(
            [i.title for i in catalog[1].items.all()],
            ['S1', 'S2'],
        )

    def test_delete_type_blocked_with_items(self):
        policy_type = _make_type(name='Refund', slug='refund')
        _make_item(policy_type)
        with self.assertRaises(PolicyTypeDeleteError):
            delete_policy_type(policy_type)
        self.assertTrue(PolicyType.objects.filter(pk=policy_type.pk).exists())

    def test_delete_empty_type(self):
        policy_type = _make_type(name='Empty Type', slug='empty-type')
        delete_policy_type(policy_type)
        self.assertFalse(PolicyType.objects.filter(pk=policy_type.pk).exists())

    def test_seed_is_idempotent(self):
        first = seed_policy_catalog()
        second = seed_policy_catalog()
        self.assertTrue(first['privacy_type_created'])
        self.assertGreater(first['privacy_items_created'], 0)
        self.assertTrue(first['terms_type_created'])
        self.assertTrue(first['terms_item_created'])
        self.assertFalse(second['privacy_type_created'])
        self.assertEqual(second['privacy_items_created'], 0)
        self.assertFalse(second['terms_type_created'])
        self.assertFalse(second['terms_item_created'])
        privacy = PolicyType.objects.get(slug='privacy-policy')
        self.assertTrue(privacy.items.filter(is_published=True).exists())
        terms = PolicyType.objects.get(slug='terms-and-conditions')
        self.assertTrue(terms.items.filter(is_published=False).exists())
        catalog = list(get_public_policy_catalog())
        self.assertEqual([t.slug for t in catalog], ['privacy-policy'])


class PolicyAuthMixin:
    def setUp(self):
        _clear_policies()
        self.admin_group, _ = Group.objects.get_or_create(name='ADMIN')
        self.customer_group, _ = Group.objects.get_or_create(name='CUSTOMER')

        self.admin_user = User.objects.create_user(
            username='policy-admin',
            email='policy-admin@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.admin_user, is_verified=True)
        self.admin_user.groups.add(self.admin_group)
        self.admin_token = Token.objects.create(user=self.admin_user)

        self.unverified_user = User.objects.create_user(
            username='policy-unverified',
            email='policy-unverified@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        AdminProfile.objects.create(user=self.unverified_user, is_verified=False)
        self.unverified_user.groups.add(self.admin_group)
        self.unverified_token = Token.objects.create(user=self.unverified_user)

        self.customer_user = User.objects.create_user(
            username='policy-customer',
            email='policy-customer@example.com',
            password='StrongPassword123',
            is_active=True,
        )
        CustomerProfile.objects.create(
            user=self.customer_user,
            phone='1712345688',
            occupation='student',
            is_bachelor=True,
            is_email_verified=True,
        )
        self.customer_user.groups.add(self.customer_group)
        self.customer_token = Token.objects.create(user=self.customer_user)

        self.types_url = reverse('policies:types-list')
        self.items_url = reverse('policies:items-list')
        self.public_url = reverse('policies:public-list')

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')

    def _auth_unverified(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.unverified_token.key}')

    def _auth_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.customer_token.key}')

    def _type_detail(self, public_id):
        return reverse('policies:types-detail', kwargs={'public_id': public_id})

    def _item_detail(self, public_id):
        return reverse('policies:items-detail', kwargs={'public_id': public_id})


class PolicyTypeAPITests(PolicyAuthMixin, APITestCase):
    def test_url_resolution(self):
        self.assertEqual(
            resolve('/policies/public/').func.cls,
            PublicPolicyCatalogViewSet,
        )
        self.assertEqual(resolve('/policies/types/').func.cls, PolicyTypeViewSet)
        self.assertEqual(resolve('/policies/items/').func.cls, PolicyItemViewSet)

    def test_anonymous_denied(self):
        response = self.client.get(self.types_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_denied(self):
        self._auth_customer()
        response = self.client.get(self.types_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unverified_admin_denied(self):
        self._auth_unverified()
        response = self.client.get(self.types_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_verified_admin_crud(self):
        self._auth_admin()
        create = self.client.post(
            self.types_url,
            {
                'name': 'Refund Policy',
                'slug': 'refund-policy',
                'description': 'Refunds',
                'sort_order': 1,
            },
            format='json',
        )
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        public_id = create.data['public_id']
        self.assertNotIn('id', create.data)
        self.assertEqual(create.data['slug'], 'refund-policy')
        self.assertTrue(create.data['is_active'])

        listing = self.client.get(self.types_url)
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data['count'], 1)

        detail = self.client.get(self._type_detail(public_id))
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

        patch = self.client.patch(
            self._type_detail(public_id),
            {'sort_order': 5, 'is_active': False},
            format='json',
        )
        self.assertEqual(patch.status_code, status.HTTP_200_OK)
        self.assertEqual(patch.data['sort_order'], 5)
        self.assertFalse(patch.data['is_active'])

        delete = self.client.delete(self._type_detail(public_id))
        self.assertEqual(delete.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(PolicyType.objects.filter(public_id=public_id).exists())

    def test_auto_slug_from_name(self):
        self._auth_admin()
        create = self.client.post(
            self.types_url,
            {'name': 'Delivery Policy'},
            format='json',
        )
        self.assertEqual(create.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create.data['slug'], 'delivery-policy')

    def test_duplicate_name_or_slug_rejected(self):
        _make_type(name='Freshness', slug='freshness')
        self._auth_admin()
        by_name = self.client.post(
            self.types_url,
            {'name': 'freshness', 'slug': 'other-slug'},
            format='json',
        )
        self.assertEqual(by_name.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', by_name.data)

        by_slug = self.client.post(
            self.types_url,
            {'name': 'Other Name', 'slug': 'freshness'},
            format='json',
        )
        self.assertEqual(by_slug.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('slug', by_slug.data)

    def test_delete_blocked_when_items_exist(self):
        policy_type = _make_type(name='Dietary', slug='dietary')
        _make_item(policy_type)
        self._auth_admin()
        response = self.client.delete(self._type_detail(policy_type.public_id))
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(PolicyType.objects.filter(pk=policy_type.pk).exists())

    def test_integer_pk_path_not_resolved(self):
        policy_type = _make_type(name='Quality', slug='quality')
        self._auth_admin()
        response = self.client.get(f'/policies/types/{policy_type.pk}/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_filter_inactive_and_search(self):
        _make_type(name='Active Type', slug='active-type', is_active=True)
        _make_type(name='রিফান্ড পলিসি', slug='refund-bn', is_active=False)
        self._auth_admin()
        inactive = self.client.get(self.types_url, {'is_active': 'false'})
        self.assertEqual(inactive.status_code, status.HTTP_200_OK)
        self.assertEqual(inactive.data['count'], 1)
        search = self.client.get(self.types_url, {'search': 'রিফান্ড'})
        self.assertEqual(search.status_code, status.HTTP_200_OK)
        self.assertEqual(search.data['count'], 1)


class PolicyItemAPITests(PolicyAuthMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.policy_type = _make_type(name='Privacy', slug='privacy')

    def test_anonymous_denied(self):
        response = self.client.get(self.items_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_customer_denied(self):
        self._auth_customer()
        response = self.client.post(
            self.items_url,
            {
                'type_public_id': str(self.policy_type.public_id),
                'title': 'T',
                'content': '<p>Body</p>',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_defaults_unpublished(self):
        self._auth_admin()
        response = self.client.post(
            self.items_url,
            {
                'type_public_id': str(self.policy_type.public_id),
                'title': 'Intro',
                'content': '<p>Welcome to our policy.</p>',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.data['is_published'])
        self.assertIsNone(response.data['published_at'])
        self.assertEqual(
            response.data['type_public_id'],
            str(self.policy_type.public_id),
        )
        self.assertNotIn('id', response.data)
        self.assertEqual(response.data['created_by'], 'policy-admin')

    def test_publish_sets_published_at_and_unpublish_retains(self):
        item = _make_item(self.policy_type, is_published=False)
        self._auth_admin()
        published = self.client.patch(
            self._item_detail(item.public_id),
            {'is_published': True},
            format='json',
        )
        self.assertEqual(published.status_code, status.HTTP_200_OK)
        self.assertTrue(published.data['is_published'])
        self.assertIsNotNone(published.data['published_at'])
        published_at = published.data['published_at']

        unpublished = self.client.patch(
            self._item_detail(item.public_id),
            {'is_published': False},
            format='json',
        )
        self.assertEqual(unpublished.status_code, status.HTTP_200_OK)
        self.assertFalse(unpublished.data['is_published'])
        self.assertEqual(unpublished.data['published_at'], published_at)

    def test_blank_and_unsafe_content(self):
        self._auth_admin()
        blank = self.client.post(
            self.items_url,
            {
                'type_public_id': str(self.policy_type.public_id),
                'title': 'Blank',
                'content': '<p><br></p>',
            },
            format='json',
        )
        self.assertEqual(blank.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('content', blank.data)

        unsafe = self.client.post(
            self.items_url,
            {
                'type_public_id': str(self.policy_type.public_id),
                'title': 'Unsafe',
                'content': '<p>Safe</p><script>alert(1)</script>',
                'is_published': True,
            },
            format='json',
        )
        self.assertEqual(unsafe.status_code, status.HTTP_201_CREATED)
        self.assertNotIn('<script>', unsafe.data['content'].lower())
        self.assertIn('Safe', unsafe.data['content'])

    def test_filter_by_type_and_published(self):
        other = _make_type(name='Other', slug='other', sort_order=2)
        _make_item(self.policy_type, title='Published', is_published=True)
        _make_item(self.policy_type, title='Draft', is_published=False)
        _make_item(other, title='Other Item', is_published=True)

        self._auth_admin()
        by_type = self.client.get(
            self.items_url,
            {'type_public_id': str(self.policy_type.public_id)},
        )
        self.assertEqual(by_type.status_code, status.HTTP_200_OK)
        self.assertEqual(by_type.data['count'], 2)

        published = self.client.get(self.items_url, {'is_published': 'true'})
        self.assertEqual(published.status_code, status.HTTP_200_OK)
        self.assertEqual(published.data['count'], 2)

    def test_invalid_type_public_id_rejected(self):
        self._auth_admin()
        response = self.client.post(
            self.items_url,
            {
                'type_public_id': '00000000-0000-0000-0000-000000000099',
                'title': 'Orphan',
                'content': '<p>No</p>',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('type_public_id', response.data)

    def test_delete_item(self):
        item = _make_item(self.policy_type)
        self._auth_admin()
        response = self.client.delete(self._item_detail(item.public_id))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(PolicyItem.objects.filter(pk=item.pk).exists())


class PublicPolicyFeedTests(PolicyAuthMixin, APITestCase):
    def test_public_feed_no_auth(self):
        policy_type = _make_type(
            name='Privacy Policy',
            slug='privacy-policy',
            sort_order=1,
        )
        _make_item(
            policy_type,
            title='Intro',
            content='<p>We protect your data.</p>',
            is_published=True,
            sort_order=0,
        )
        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['slug'], 'privacy-policy')
        self.assertEqual(len(response.data[0]['items']), 1)
        self.assertNotIn('id', response.data[0])
        self.assertNotIn('id', response.data[0]['items'][0])
        self.assertNotIn('is_published', response.data[0]['items'][0])
        self.assertNotIn('created_by', response.data[0]['items'][0])

    def test_excludes_unpublished_and_empty_and_inactive(self):
        active = _make_type(name='Active With Mix', slug='active-mix', sort_order=0)
        _make_item(active, title='Visible', content='<p>Yes</p>', is_published=True)
        _make_item(active, title='Hidden', content='<p>No</p>', is_published=False)

        empty = _make_type(name='Empty Type', slug='empty-type', sort_order=1)
        _make_item(
            empty,
            title='Draft only',
            content='<p>Soon</p>',
            is_published=False,
        )

        inactive = _make_type(
            name='Inactive Type',
            slug='inactive-type',
            sort_order=2,
            is_active=False,
        )
        _make_item(
            inactive,
            title='Should not show',
            content='<p>Nope</p>',
            is_published=True,
        )

        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        slugs = [row['slug'] for row in response.data]
        self.assertEqual(slugs, ['active-mix'])
        items = response.data[0]['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['title'], 'Visible')

    def test_ordering(self):
        second = _make_type(name='Second', slug='second', sort_order=2)
        first = _make_type(name='First', slug='first', sort_order=1)
        _make_item(second, title='S2', content='<p>A</p>', is_published=True, sort_order=2)
        _make_item(second, title='S1', content='<p>A</p>', is_published=True, sort_order=1)
        _make_item(first, title='F1', content='<p>A</p>', is_published=True, sort_order=0)

        response = self.client.get(self.public_url)
        self.assertEqual(
            [row['slug'] for row in response.data],
            ['first', 'second'],
        )
        self.assertEqual(
            [item['title'] for item in response.data[1]['items']],
            ['S1', 'S2'],
        )
