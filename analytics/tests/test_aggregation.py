from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from analytics.models import DailyEngagementAggregate, UserActivityEvent
from analytics.services.aggregation import aggregate_day, business_today
from user_management.models import CustomerProfile


class AggregationTests(TestCase):
    def test_token_refresh_excluded_from_dau(self):
        user = User.objects.create_user(
            username='agg', email='agg@example.com', password='pass12345'
        )
        customer = CustomerProfile.objects.create(user=user, is_email_verified=True)
        day = business_today() - timedelta(days=1)
        start = timezone.now() - timedelta(days=1)
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='token_refresh',
            payload_fingerprint='t1',
            platform='android',
            occurred_at=start,
            user=user,
            customer=customer,
            counts_as_active=False,
            properties={},
        )
        payload = aggregate_day(day)
        self.assertEqual(payload['dau'], 0)
        self.assertTrue(DailyEngagementAggregate.objects.filter(date=day).exists())

    def test_screen_view_counts_toward_dau(self):
        user = User.objects.create_user(
            username='agg2', email='agg2@example.com', password='pass12345'
        )
        customer = CustomerProfile.objects.create(user=user, is_email_verified=True)
        day = business_today() - timedelta(days=1)
        from analytics.services.aggregation import day_bounds

        start, _ = day_bounds(day)
        UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='screen_view',
            payload_fingerprint='s1',
            platform='android',
            occurred_at=start + timedelta(hours=1),
            user=user,
            customer=customer,
            counts_as_active=True,
            properties={'screen': 'home'},
        )
        payload = aggregate_day(day)
        self.assertEqual(payload['dau'], 1)
