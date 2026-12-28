from uuid import uuid4
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone

from analytics.models import InstallationStatus, RemovalSignalSource, UserActivityEvent, UserDeviceInstallation
from analytics.services.emit import (
    emit_login_success,
    emit_subscription_completed,
    emit_wallet_recharge_success,
)
from analytics.services.installations import (
    mark_confirmed_removal,
    mark_possibly_uninstalled_from_fcm,
    upsert_installation,
)
from user_management.models import CustomerProfile, DeviceToken


class EmitIsolationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='emit-user', email='emit@example.com', password='pass12345'
        )
        CustomerProfile.objects.create(user=self.user)

    def test_business_key_dedupes_client_and_server(self):
        emit_subscription_completed(user=self.user, subscription_id=42)
        from analytics.services.ingest import ingest_event

        result = ingest_event(
            {
                'event_id': uuid4(),
                'event_name': 'subscription_completed',
                'platform': 'android',
                'occurred_at': timezone.now(),
                'business_key': 'subscription:42:completed',
                'event_source': 'client',
            },
            user=self.user,
        )
        self.assertTrue(result.duplicate)
        self.assertEqual(UserActivityEvent.objects.filter(event_name='subscription_completed').count(), 1)

    def test_emit_failure_does_not_raise(self):
        with patch(
            'analytics.services.emit.ingest_event',
            side_effect=RuntimeError('db down'),
        ):
            emit_wallet_recharge_success(user=self.user, transaction_id=7)

    def test_database_error_in_emit_keeps_outer_transaction_usable(self):
        def fail_in_database(*args, **kwargs):
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM missing_analytics_table')

        with patch('analytics.services.emit.ingest_event', side_effect=fail_in_database):
            with transaction.atomic():
                emit_login_success(user=self.user)
                self.user.first_name = 'Saved'
                self.user.save(update_fields=['first_name'])

        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Saved')


class InstallationLifecycleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='inst-user', email='inst@example.com', password='pass12345'
        )
        self.customer = CustomerProfile.objects.create(user=self.user)
        self.now = timezone.now()

    def test_upsert_same_installation_updates_last_seen(self):
        install_id = uuid4()
        first = upsert_installation(
            installation_id=install_id,
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            platform='android',
            counts_as_active=True,
        )
        second = upsert_installation(
            installation_id=install_id,
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            platform='android',
            counts_as_active=True,
        )
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(UserDeviceInstallation.objects.count(), 1)
        self.assertEqual(second.status, InstallationStatus.ACTIVE)

    def test_second_device_creates_second_installation(self):
        upsert_installation(
            installation_id=uuid4(),
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            counts_as_active=True,
        )
        upsert_installation(
            installation_id=uuid4(),
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            counts_as_active=True,
        )
        self.assertEqual(
            UserDeviceInstallation.objects.filter(customer=self.customer).count(), 2
        )

    def test_fcm_invalid_is_possible_uninstall_only(self):
        token = DeviceToken.objects.create(
            user=self.user, token='fcm-token-xyz', platform='android'
        )
        installation = upsert_installation(
            installation_id=uuid4(),
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            device_token=token,
            counts_as_active=True,
        )
        updated = mark_possibly_uninstalled_from_fcm(device_token=token)
        self.assertEqual(updated.pk, installation.pk)
        self.assertEqual(updated.status, InstallationStatus.POSSIBLY_UNINSTALLED)
        self.assertEqual(updated.removal_signal_source, RemovalSignalSource.FCM_INVALID)
        self.assertIsNone(updated.confirmed_removal_at)

    def test_confirmed_removal_sets_immutable_timestamp(self):
        installation = upsert_installation(
            installation_id=uuid4(),
            occurred_at=self.now,
            customer=self.customer,
            user=self.user,
            counts_as_active=True,
        )
        marked = mark_confirmed_removal(installation)
        first_confirmed = marked.confirmed_removal_at
        marked2 = mark_confirmed_removal(installation)
        self.assertEqual(marked2.status, InstallationStatus.CONFIRMED_REMOVAL)
        self.assertEqual(marked2.confirmed_removal_at, first_confirmed)
