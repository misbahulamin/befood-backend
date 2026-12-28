from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from analytics.models import (
    InstallationStatus,
    RegistrationSource,
    UserDeviceInstallation,
    UserRegistrationAttribution,
)
from user_management.models import CustomerProfile


class InstallationStatusTests(TestCase):
    def test_installation_status_enum_values(self):
        expected = {
            'active',
            'inactive',
            'possibly_uninstalled',
            'confirmed_removal',
            'unknown',
        }
        self.assertEqual(set(InstallationStatus.values), expected)

    def test_create_installation_with_each_status(self):
        now = timezone.now()
        for status in InstallationStatus.values:
            installation = UserDeviceInstallation.objects.create(
                installation_id=uuid4(),
                platform='android',
                status=status,
                first_seen_at=now,
                last_seen_at=now,
            )
            self.assertEqual(installation.status, status)


class RegistrationAttributionImmutabilityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='attr-user',
            email='attr@example.com',
            password='pass12345',
        )
        self.customer = CustomerProfile.objects.create(user=self.user)

    def test_write_once_registration_source_blocks_change(self):
        attr = UserRegistrationAttribution.objects.create(
            customer=self.customer,
            registration_source=RegistrationSource.WEB_APP,
            registered_at=timezone.now(),
        )
        attr.registration_source = RegistrationSource.MOBILE_APP
        with self.assertRaises(ValueError):
            attr.save()
        attr.refresh_from_db()
        self.assertEqual(attr.registration_source, RegistrationSource.WEB_APP)

    def test_unknown_may_upgrade_to_known_source(self):
        attr = UserRegistrationAttribution.objects.create(
            customer=self.customer,
            registration_source=RegistrationSource.UNKNOWN,
            registered_at=timezone.now() - timedelta(days=1),
        )
        attr.registration_source = RegistrationSource.MOBILE_APP
        attr.save()
        attr.refresh_from_db()
        self.assertEqual(attr.registration_source, RegistrationSource.MOBILE_APP)

    def test_known_source_cannot_become_unknown(self):
        attr = UserRegistrationAttribution.objects.create(
            customer=self.customer,
            registration_source=RegistrationSource.MOBILE_APP,
            registered_at=timezone.now(),
        )
        attr.registration_source = RegistrationSource.UNKNOWN
        with self.assertRaises(ValueError):
            attr.save()
