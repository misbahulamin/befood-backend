"""Verification-attempt limits, exercised with real transactions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from user_management.models import (
    CustomerAuthOTP,
    CustomerProfile,
    PendingCustomerRegistration,
    PhoneAuthOTP,
)
from user_management.services.auth_otp import (
    PURPOSE_EMAIL_VERIFICATION,
    PURPOSE_PASSWORD_RESET,
    AuthOTPError,
    hash_otp_code,
    mark_otp_consumed,
    verify_otp,
)

CODE = '123456'
WRONG = '000000'
MAX_ATTEMPTS = 5
PHONE = '1712345678'
NEW_PASSWORD = 'AnotherStrong456!'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OtpAttemptLimitTests(TransactionTestCase):
    def setUp(self):
        self.client = APIClient()
        group, _ = Group.objects.get_or_create(name='CUSTOMER')
        self.user = User.objects.create_user(
            username='limits', email='limits@example.com', password='StrongPassword123'
        )
        self.user.groups.add(group)
        self.profile = CustomerProfile.objects.create(
            user=self.user, is_email_verified=True, email_verified_at=timezone.now()
        )

    def phone_otp(self):
        return PhoneAuthOTP.objects.create(
            phone=PHONE,
            code_hash=hash_otp_code(CODE),
            expires_at=timezone.now() + timedelta(minutes=10),
            max_attempts=MAX_ATTEMPTS,
        )

    def email_otp(self, purpose):
        return CustomerAuthOTP.objects.create(
            user=self.user,
            purpose=purpose,
            code_hash=hash_otp_code(CODE),
            expires_at=timezone.now() + timedelta(minutes=10),
            max_attempts=MAX_ATTEMPTS,
        )

    def post(self, name, **payload):
        return self.client.post(reverse(f'user_management:{name}'), payload, format='json')

    def verify_phone(self, code):
        return self.post('phone-otp-verify', phone=f'0{PHONE}', otp=code)

    def confirm_reset(self, code):
        return self.post(
            'password-reset-confirm-otp',
            email=self.user.email,
            otp=code,
            new_password=NEW_PASSWORD,
            confirm_password=NEW_PASSWORD,
        )

    def assert_limit(self, record, submit, field='attempt_count'):
        for expected in range(1, MAX_ATTEMPTS + 1):
            self.assertEqual(submit(WRONG).status_code, 400)
            record.refresh_from_db()
            self.assertEqual(getattr(record, field), expected)
        self.assertEqual(submit(CODE).status_code, 400)
        record.refresh_from_db()
        self.assertEqual(getattr(record, field), MAX_ATTEMPTS)

    def test_phone_verify(self):
        record = self.phone_otp()
        self.assert_limit(record, self.verify_phone)
        self.assertIsNone(record.consumed_at)
        self.assertFalse(CustomerProfile.objects.filter(phone=PHONE).exists())

    def test_phone_bind(self):
        self.client.force_authenticate(self.user)
        record = self.phone_otp()
        self.assert_limit(
            record,
            lambda code: self.post('phone-otp-bind-verify', phone=f'0{PHONE}', otp=code),
        )
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_phone_verified)

    def test_password_reset_confirm(self):
        self.assert_limit(self.email_otp(PURPOSE_PASSWORD_RESET), self.confirm_reset)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('StrongPassword123'))

    def test_password_reset_validate_and_confirm_share_the_limit(self):
        record = self.email_otp(PURPOSE_PASSWORD_RESET)
        for _ in range(MAX_ATTEMPTS - 1):
            self.post('password-reset-validate-otp', email=self.user.email, otp=WRONG)
        self.assertEqual(self.confirm_reset(WRONG).status_code, 400)
        self.assertEqual(self.confirm_reset(CODE).status_code, 400)
        record.refresh_from_db()
        self.assertEqual(record.attempt_count, MAX_ATTEMPTS)

    def test_pending_registration(self):
        now = timezone.now()
        pending = PendingCustomerRegistration.objects.create(
            email='pending@example.com',
            password_hash=make_password('StrongPassword123'),
            otp_code_hash=hash_otp_code(CODE),
            otp_created_at=now,
            otp_expires_at=now + timedelta(minutes=10),
            otp_max_attempts=MAX_ATTEMPTS,
            expires_at=now + timedelta(days=1),
        )
        self.assert_limit(
            pending,
            lambda code: self.post('verify-email-otp', email=pending.email, otp=code),
            field='otp_attempt_count',
        )
        self.assertFalse(User.objects.filter(email=pending.email).exists())

    def test_correct_code_works_on_the_last_attempt(self):
        record = self.email_otp(PURPOSE_PASSWORD_RESET)
        for _ in range(MAX_ATTEMPTS - 1):
            self.confirm_reset(WRONG)
        validate = self.post('password-reset-validate-otp', email=self.user.email, otp=CODE)
        self.assertEqual(validate.status_code, 200)
        self.assertEqual(self.confirm_reset(CODE).status_code, 200)
        record.refresh_from_db()
        self.assertIsNotNone(record.consumed_at)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))

    def test_phone_code_is_kept_when_signup_is_rejected(self):
        """A rejected referral code must not use up a correct OTP."""
        record = self.phone_otp()
        rejected = self.post(
            'phone-otp-verify', phone=f'0{PHONE}', otp=CODE, referral_code='NOSUCHCODE'
        )
        self.assertEqual(rejected.status_code, 400)
        record.refresh_from_db()
        self.assertIsNone(record.consumed_at)
        self.assertEqual(self.verify_phone(CODE).status_code, 200)
        self.client = APIClient()  # drop the session of the login above
        self.assertEqual(self.verify_phone(CODE).status_code, 400)

    def test_verified_record_is_consumed_once(self):
        self.email_otp(PURPOSE_EMAIL_VERIFICATION)
        record = verify_otp(self.user, PURPOSE_EMAIL_VERIFICATION, CODE)
        mark_otp_consumed(record)
        with self.assertRaises(AuthOTPError):
            mark_otp_consumed(record)

    @skipUnlessDBFeature('has_select_for_update')
    def test_parallel_requests_are_counted_separately(self):
        record = self.phone_otp()

        def submit(_):
            try:
                return APIClient().post(
                    reverse('user_management:phone-otp-verify'),
                    {'phone': f'0{PHONE}', 'otp': WRONG},
                    format='json',
                ).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(submit, range(4)))
        self.assertEqual(statuses, [400] * 4)
        record.refresh_from_db()
        self.assertEqual(record.attempt_count, 4)
