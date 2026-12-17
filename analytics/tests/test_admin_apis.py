from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from analytics.models import (
    DailyEngagementAggregate,
    RegistrationSource,
    UserActivityEvent,
    UserRegistrationAttribution,
)
from analytics.services.aggregation import aggregate_day, business_today
from user_management.models import AdminProfile, CustomerProfile


class AdminAnalyticsAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        Group.objects.get_or_create(name='ADMIN')
        Group.objects.get_or_create(name='CUSTOMER')
        self.admin = User.objects.create_user(
            username='admin-analytics',
            email='admin-analytics@example.com',
            password='pass12345',
            is_staff=True,
        )
        self.admin.groups.add(Group.objects.get(name='ADMIN'))
        AdminProfile.objects.create(user=self.admin, is_verified=True)
        self.token = Token.objects.create(user=self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

        self.customer_user = User.objects.create_user(
            username='cust-a', email='cust-a@example.com', password='pass12345'
        )
        self.customer = CustomerProfile.objects.create(
            user=self.customer_user, is_email_verified=True
        )
        UserRegistrationAttribution.objects.create(
            customer=self.customer,
            registration_source=RegistrationSource.WEB_APP,
            registered_at=timezone.now() - timedelta(days=2),
        )
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='package_view',
            payload_fingerprint='abc',
            platform='web',
            occurred_at=timezone.now() - timedelta(hours=1),
            user=self.customer_user,
            customer=self.customer,
            counts_as_active=True,
            properties={},
        )
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='subscription_completed',
            payload_fingerprint='def',
            platform='web',
            occurred_at=timezone.now() - timedelta(minutes=30),
            user=self.customer_user,
            customer=self.customer,
            counts_as_active=True,
            properties={},
        )
        today = business_today()
        DailyEngagementAggregate.objects.create(date=today, dau=1, sessions=1)
        aggregate_day(today - timedelta(days=1))

    def test_overview_requires_verified_admin(self):
        anon = APIClient()
        url = reverse('web_analytics:overview')
        self.assertEqual(anon.get(url).status_code, 401)

    def test_overview_kpi_shape(self):
        response = self.client.get(reverse('web_analytics:overview'), {'preset': 'last_7_days'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('kpis', response.data)
        self.assertIn('dau', response.data['kpis'])
        self.assertIn('change_pct', response.data['kpis']['dau'])

    def test_unsupported_filter_rejected(self):
        response = self.client.get(
            reverse('web_analytics:registration'),
            {'preset': 'last_7_days', 'hack': '1'},
        )
        self.assertEqual(response.status_code, 400)

    def test_funnel_shows_drop_off(self):
        response = self.client.get(
            reverse('web_analytics:funnel'), {'preset': 'last_7_days'}
        )
        self.assertEqual(response.status_code, 200)
        stages = {row['stage']: row['users'] for row in response.data['stages']}
        self.assertGreaterEqual(stages.get('package_view', 0), stages.get('subscription_completed', 0))

    def test_funnel_zero_first_stage_null_conversion(self):
        response = self.client.get(
            reverse('web_analytics:funnel'),
            {'preset': 'last_7_days', 'funnel': 'recharge'},
        )
        self.assertEqual(response.status_code, 200)
        stages = response.data['stages']
        self.assertTrue(stages)
        # No recharge events seeded → first stage users 0 → conversion null.
        self.assertEqual(stages[0]['users'], 0)
        self.assertIsNone(stages[0]['conversion_pct_from_first'])
        for row in stages[1:]:
            self.assertIsNone(row['conversion_pct_from_first'])

    def test_named_subscription_funnel(self):
        response = self.client.get(
            reverse('web_analytics:funnel'),
            {'preset': 'last_7_days', 'funnel': 'subscription'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['funnel'], 'subscription')
        self.assertIn('attempts', response.data)
        stage_names = [row['stage'] for row in response.data['stages']]
        self.assertIn('package_view', stage_names)
        self.assertIn('subscription_completed', stage_names)

    def test_overview_exposes_last_aggregated_at(self):
        response = self.client.get(
            reverse('web_analytics:overview'), {'preset': 'last_7_days'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('last_aggregated_at', response.data)
        self.assertIn('user_days', response.data['kpis'])
        self.assertIn('semantics', response.data)

    def test_explorer_lists_raw_events(self):
        response = self.client.get(
            reverse('web_analytics:explorer'), {'preset': 'last_7_days'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('results', response.data)
        names = {row['event_name'] for row in response.data['results']}
        self.assertIn('package_view', names)

    def test_explorer_rejects_unknown_filter(self):
        response = self.client.get(
            reverse('web_analytics:explorer'),
            {'preset': 'last_7_days', 'hack': '1'},
        )
        self.assertEqual(response.status_code, 400)

    def test_packages_and_screens(self):
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='package_card_impression',
            payload_fingerprint='imp',
            platform='web',
            occurred_at=timezone.now() - timedelta(minutes=10),
            user=self.customer_user,
            customer=self.customer,
            counts_as_active=True,
            properties={'package_id': 'pkg-1'},
        )
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='scroll_depth',
            payload_fingerprint='scroll',
            platform='web',
            occurred_at=timezone.now() - timedelta(minutes=5),
            user=self.customer_user,
            customer=self.customer,
            counts_as_active=True,
            properties={'screen': 'home', 'scroll_pct': 50},
        )
        packages = self.client.get(
            reverse('web_analytics:packages'), {'preset': 'last_7_days'}
        )
        self.assertEqual(packages.status_code, 200)
        self.assertTrue(any(row['package_id'] == 'pkg-1' for row in packages.data['packages']))
        screens = self.client.get(
            reverse('web_analytics:screens'), {'preset': 'last_7_days'}
        )
        self.assertEqual(screens.status_code, 200)
        self.assertIn('screens', screens.data)

    def test_unknown_segment_rejected(self):
        response = self.client.get(
            reverse('web_analytics:funnel'),
            {'preset': 'last_7_days', 'segment': 'vip_whale'},
        )
        self.assertEqual(response.status_code, 400)

    def test_csv_export(self):
        response = self.client.get(
            reverse('web_analytics:export'),
            {'dataset': 'registration', 'preset': 'last_7_days'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn(b'date', response.content)

    def test_csv_packages_export(self):
        response = self.client.get(
            reverse('web_analytics:export'),
            {'dataset': 'packages', 'preset': 'last_7_days'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'package_id', response.content)

    def test_customer_summary_and_404(self):
        url = reverse(
            'web_customer_product_analytics:summary',
            kwargs={'public_id': self.customer.public_id},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['registration_source'], 'web_app')
        self.assertEqual(response.data['registration_source_display'], 'web_app')

        missing = reverse(
            'web_customer_product_analytics:summary',
            kwargs={'public_id': uuid4()},
        )
        self.assertEqual(self.client.get(missing).status_code, 404)

    def test_customer_summary_legacy_without_attribution(self):
        user = User.objects.create_user(
            username='legacy-cust', email='legacy@example.com', password='pass12345'
        )
        customer = CustomerProfile.objects.create(user=user, is_email_verified=True)
        url = reverse(
            'web_customer_product_analytics:summary',
            kwargs={'public_id': customer.public_id},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['registration_source_display'], 'legacy')

    def test_timeline_ordered_and_safe(self):
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='wallet_recharge_success',
            payload_fingerprint='ghi',
            platform='web',
            occurred_at=timezone.now(),
            user=self.customer_user,
            customer=self.customer,
            counts_as_active=True,
            properties={'password': 'should-not-leak', 'amount_bucket': 'small'},
        )
        url = reverse(
            'web_customer_product_analytics:timeline',
            kwargs={'public_id': self.customer.public_id},
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        results = response.data['results']
        times = [row['occurred_at'] for row in results]
        self.assertEqual(times, sorted(times))
        for row in results:
            self.assertNotIn('password', row.get('properties') or {})
