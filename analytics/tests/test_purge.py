from datetime import timedelta
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from io import StringIO

from analytics.models import DailyEngagementAggregate, UserActivityEvent
from analytics.services.aggregation import business_today


class PurgeUserAnalyticsEventsTests(TestCase):
    def test_dry_run_does_not_delete(self):
        old = timezone.now() - timedelta(days=200)
        event = UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='screen_view',
            payload_fingerprint='old',
            platform='web',
            occurred_at=old,
            counts_as_active=True,
            properties={},
        )
        UserActivityEvent.objects.filter(pk=event.pk).update(received_at=old)
        out = StringIO()
        with override_settings(ANALYTICS_RAW_EVENT_RETENTION_DAYS=90):
            call_command('purge_user_analytics_events', '--dry-run', stdout=out)
        self.assertEqual(UserActivityEvent.objects.count(), 1)
        self.assertIn('eligible=1', out.getvalue())
        self.assertIn('dry_run=True', out.getvalue())

    def test_deletes_only_expired_raw_events(self):
        old_time = timezone.now() - timedelta(days=200)
        recent_time = timezone.now() - timedelta(days=1)
        old = UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='screen_view',
            payload_fingerprint='old2',
            platform='web',
            occurred_at=old_time,
            counts_as_active=True,
            properties={},
        )
        recent = UserActivityEvent.objects.create(
            event_id=uuid4(),
            event_name='screen_view',
            payload_fingerprint='new2',
            platform='web',
            occurred_at=recent_time,
            counts_as_active=True,
            properties={},
        )
        UserActivityEvent.objects.filter(pk=old.pk).update(received_at=old_time)
        UserActivityEvent.objects.filter(pk=recent.pk).update(received_at=recent_time)
        aggregate = DailyEngagementAggregate.objects.create(
            date=business_today() - timedelta(days=200), dau=3
        )
        out = StringIO()
        with override_settings(ANALYTICS_RAW_EVENT_RETENTION_DAYS=90):
            call_command('purge_user_analytics_events', '--batch-size', '10', stdout=out)
        self.assertFalse(UserActivityEvent.objects.filter(pk=old.pk).exists())
        self.assertTrue(UserActivityEvent.objects.filter(pk=recent.pk).exists())
        self.assertTrue(DailyEngagementAggregate.objects.filter(pk=aggregate.pk).exists())
        self.assertIn('deleted=1', out.getvalue())
