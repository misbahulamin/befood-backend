"""Registration attribution: pending store + freeze on verify."""

from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from analytics.models import RegistrationSource, UserRegistrationAttribution
from user_management.models import PendingCustomerRegistration
from user_management.services.pending_registration import issue_pending_otp


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class RegistrationAttributionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        Group.objects.get_or_create(name='CUSTOMER')
        self.register_url = reverse('user_management:customer-register')
        self.verify_otp_url = reverse('user_management:verify-email-otp')

    def finalize_via_otp(self, email):
        pending = PendingCustomerRegistration.objects.get(email=email)
        result = issue_pending_otp(pending, force_new=True)
        response = self.client.post(
            self.verify_otp_url,
            {'email': email, 'otp': result.plaintext_otp},
            format='json',
        )
        self.assertEqual(response.status_code, 200)

    def test_pending_stores_mobile_app_source(self):
        response = self.client.post(
            self.register_url,
            {
                'email': 'mobile@example.com',
                'password': 'StrongPassword123',
                'registration_source': 'mobile_app',
            },
            format='json',
            HTTP_X_CLIENT_TYPE='mobile',
        )
        self.assertEqual(response.status_code, 201)
        pending = PendingCustomerRegistration.objects.get(email='mobile@example.com')
        self.assertEqual(pending.registration_source, RegistrationSource.MOBILE_APP)

    def test_pending_stores_web_app_from_header(self):
        response = self.client.post(
            self.register_url,
            {'email': 'web@example.com', 'password': 'StrongPassword123'},
            format='json',
            HTTP_X_CLIENT_TYPE='web',
        )
        self.assertEqual(response.status_code, 201)
        pending = PendingCustomerRegistration.objects.get(email='web@example.com')
        self.assertEqual(pending.registration_source, RegistrationSource.WEB_APP)

    def test_verify_copies_web_app_attribution(self):
        self.client.post(
            self.register_url,
            {
                'email': 'copy@example.com',
                'password': 'StrongPassword123',
                'registration_source': 'web_app',
                'utm_source': 'google',
                'utm_campaign': 'spring',
            },
            format='json',
            HTTP_X_CLIENT_TYPE='web',
        )
        self.finalize_via_otp('copy@example.com')
        attr = UserRegistrationAttribution.objects.get(
            customer__user__email='copy@example.com'
        )
        self.assertEqual(attr.registration_source, RegistrationSource.WEB_APP)
        self.assertEqual(attr.utm_source, 'google')
        self.assertEqual(attr.utm_campaign, 'spring')

    def test_re_register_preserves_earliest_source(self):
        self.client.post(
            self.register_url,
            {
                'email': 'keep@example.com',
                'password': 'StrongPassword123',
                'registration_source': 'mobile_app',
            },
            format='json',
            HTTP_X_CLIENT_TYPE='mobile',
        )
        mail.outbox.clear()
        response = self.client.post(
            self.register_url,
            {
                'email': 'keep@example.com',
                'password': 'StrongPassword123',
                'registration_source': 'web_app',
            },
            format='json',
            HTTP_X_CLIENT_TYPE='web',
        )
        self.assertEqual(response.status_code, 201)
        pending = PendingCustomerRegistration.objects.get(email='keep@example.com')
        self.assertEqual(pending.registration_source, RegistrationSource.MOBILE_APP)

    def test_minimal_registration_still_works_with_attribution(self):
        response = self.client.post(
            self.register_url,
            {
                'email': 'minattr@example.com',
                'password': 'StrongPassword123',
                'registration_source': 'mobile_app',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        pending = PendingCustomerRegistration.objects.get(email='minattr@example.com')
        self.assertEqual(pending.first_name, '')
        self.assertIsNone(pending.phone)
        self.assertEqual(pending.registration_source, RegistrationSource.MOBILE_APP)
