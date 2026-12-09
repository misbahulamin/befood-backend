"""Browser session + dual-mode auth (Chrome cookie / Flutter token) tests."""

from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.test import APIClient

from user_management.authentication import AuthSessionAuthentication
from user_management.models import AuthSession, CustomerProfile, PhoneAuthOTP
from user_management.services.auth_otp import hash_otp_code
from user_management.services.auth_session import issue_auth_session


def _make_verified_email_customer(email='browser@example.com', password='StrongPassword123'):
    user = User.objects.create_user(
        username=email.split('@')[0] + email.split('@')[1].split('.')[0],
        email=email,
        password=password,
    )
    Group.objects.get_or_create(name='CUSTOMER')
    user.groups.add(Group.objects.get(name='CUSTOMER'))
    CustomerProfile.objects.create(
        user=user,
        is_email_verified=True,
        email_verified_at=timezone.now(),
    )
    return user


class AuthenticationStackSettingsTests(TestCase):
    def test_session_authentication_registered_after_token_authenticators(self):
        classes = settings.REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']
        resolved = []
        for path in classes:
            module_path, _, name = path.rpartition('.')
            module = __import__(module_path, fromlist=[name])
            resolved.append(getattr(module, name))

        self.assertIn(AuthSessionAuthentication, resolved)
        self.assertIn(TokenAuthentication, resolved)
        self.assertIn(SessionAuthentication, resolved)
        self.assertLess(
            resolved.index(AuthSessionAuthentication),
            resolved.index(SessionAuthentication),
        )
        self.assertLess(
            resolved.index(TokenAuthentication),
            resolved.index(SessionAuthentication),
        )

    def test_local_cookie_secure_flags_are_false(self):
        # base/local defaults; prod.py re-forces True for HTTPS.
        self.assertFalse(settings.SESSION_COOKIE_SECURE)
        self.assertFalse(settings.CSRF_COOKIE_SECURE)

    def test_prod_settings_force_secure_cookies(self):
        from django.conf import settings as django_settings

        # Import prod module constants without switching the whole DJANGO_SETTINGS_MODULE.
        from core.settings import prod as prod_settings

        self.assertTrue(prod_settings.SESSION_COOKIE_SECURE)
        self.assertTrue(prod_settings.CSRF_COOKIE_SECURE)
        # Ensure the running test settings module is still local/base.
        self.assertTrue(hasattr(django_settings, 'REST_FRAMEWORK'))


class BrowserSessionAuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = 'StrongPassword123'
        self.user = _make_verified_email_customer(password=self.password)
        self.login_url = reverse('user_management:login')
        self.me_url = reverse('user_management:me')
        self.logout_url = reverse('user_management:logout')
        self.logout_all_url = reverse('user_management:logout-all')

    def _login(self, email=None, password=None):
        return self.client.post(
            self.login_url,
            {
                'email': email or self.user.email,
                'password': password or self.password,
            },
            format='json',
        )

    def test_email_login_establishes_django_session_and_envelope(self):
        response = self._login()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for key in ('token', 'user', 'customer_profile', 'device_token_status'):
            self.assertIn(key, response.data)
        self.assertTrue(self.client.session.get('_auth_user_id'))
        self.assertIn(settings.SESSION_COOKIE_NAME, self.client.cookies)

    def test_browser_session_me_without_authorization_header(self):
        login = self._login()
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.client.credentials()  # ensure no Authorization header
        me = self.client.get(self.me_url)
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['user']['id'], self.user.id)

    def test_browser_logout_clears_session_then_relogin_restores(self):
        login = self._login()
        token = login.data['token']
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_200_OK)

        # Current-device logout with Chrome token + cookie.
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        logout = self.client.post(self.logout_url, format='json')
        self.assertEqual(logout.status_code, status.HTTP_200_OK)

        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(self.client.session.get('_auth_user_id'))

        relogin = self._login()
        self.assertEqual(relogin.status_code, status.HTTP_200_OK)
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_200_OK)

    def test_concurrent_mobile_token_survives_chrome_login_and_logout(self):
        mobile_session = issue_auth_session(self.user, platform='android')
        mobile_token = mobile_session.key

        chrome_login = self._login()
        self.assertEqual(chrome_login.status_code, status.HTTP_200_OK)
        chrome_token = chrome_login.data['token']
        self.assertNotEqual(chrome_token, mobile_token)

        # Mobile still valid after Chrome login.
        mobile_client = APIClient()
        mobile_client.credentials(HTTP_AUTHORIZATION=f'Token {mobile_token}')
        self.assertEqual(mobile_client.get(self.me_url).status_code, status.HTTP_200_OK)

        # Chrome logout revokes only Chrome AuthSession + Django session.
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {chrome_token}')
        self.assertEqual(self.client.post(self.logout_url, format='json').status_code, status.HTTP_200_OK)

        mobile_session.refresh_from_db()
        chrome_session = AuthSession.objects.get(key=chrome_token)
        self.assertIsNone(mobile_session.revoked_at)
        self.assertIsNotNone(chrome_session.revoked_at)
        self.assertEqual(mobile_client.get(self.me_url).status_code, status.HTTP_200_OK)

        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_all_clears_django_session_and_all_auth_sessions(self):
        session_a = issue_auth_session(self.user, platform='android')
        login = self._login()
        chrome_token = login.data['token']

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {chrome_token}')
        response = self.client.post(self.logout_all_url, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        session_a.refresh_from_db()
        chrome = AuthSession.objects.get(key=chrome_token)
        self.assertIsNotNone(session_a.revoked_at)
        self.assertIsNotNone(chrome.revoked_at)
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(self.client.session.get('_auth_user_id'))

    def test_token_header_wins_over_conflicting_session_cookie(self):
        user_a = self.user
        user_b = _make_verified_email_customer(email='other@example.com', password=self.password)
        token_a = issue_auth_session(user_a, platform='android').key

        # Establish Django session as user B.
        login_b = self.client.post(
            self.login_url,
            {'email': user_b.email, 'password': self.password},
            format='json',
        )
        self.assertEqual(login_b.status_code, status.HTTP_200_OK)
        self.assertEqual(int(self.client.session.get('_auth_user_id')), user_b.id)

        # Token for A must win.
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token_a}')
        me = self.client.get(self.me_url)
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['user']['id'], user_a.id)

    def test_flutter_style_token_auth_without_cookies(self):
        login = self._login()
        token = login.data['token']

        flutter = APIClient()
        flutter.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        me = flutter.get(self.me_url)
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['user']['id'], self.user.id)
        # Fresh client has no session cookie dependency.
        self.assertFalse(flutter.cookies.get(settings.SESSION_COOKIE_NAME))


class OtherProviderBrowserSessionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.me_url = reverse('user_management:me')

    @override_settings(SMS_NET_BD_API_KEY='test-key', SMS_NET_BD_SEND_SMS_URL='https://sms.test/send')
    @patch('user_management.services.phone_otp.send_otp_sms')
    def test_phone_otp_verify_establishes_browser_session(self, mock_send):
        mock_send.return_value = {'error': 0}
        self.client.post(
            '/user_management/phone/otp/send/',
            {'phone': '01712345678'},
            format='json',
        )
        otp = PhoneAuthOTP.objects.get(phone='1712345678')
        otp.code_hash = hash_otp_code('123456')
        otp.save(update_fields=['code_hash'])

        response = self.client.post(
            '/user_management/phone/otp/verify/',
            {'phone': '01712345678', 'otp': '123456'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('token', response.data)
        self.assertTrue(self.client.session.get('_auth_user_id'))
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_200_OK)

    @override_settings(GOOGLE_WEB_CLIENT_ID='web-client')
    @patch('user_management.services.google_oauth.verify_google_id_token')
    def test_google_login_establishes_browser_session(self, mock_verify):
        mock_verify.return_value = {
            'sub': 'google-sub-browser-1',
            'email': 'google-browser@example.com',
            'email_verified': True,
            'given_name': 'G',
            'family_name': 'User',
        }
        response = self.client.post(
            '/user_management/oauth/google/',
            {'id_token': 'fake'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('token', response.data)
        self.assertTrue(self.client.session.get('_auth_user_id'))
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_200_OK)

    @override_settings(FACEBOOK_APP_ID='app', FACEBOOK_APP_SECRET='secret')
    @patch('user_management.services.facebook_oauth.verify_facebook_access_token')
    def test_facebook_login_establishes_browser_session(self, mock_verify):
        mock_verify.return_value = {
            'id': 'fb-browser-1',
            'email': 'fb-browser@example.com',
            'first_name': 'F',
            'last_name': 'User',
        }
        response = self.client.post(
            '/user_management/oauth/facebook/',
            {'access_token': 'fake'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('token', response.data)
        self.assertTrue(self.client.session.get('_auth_user_id'))
        self.client.credentials()
        self.assertEqual(self.client.get(self.me_url).status_code, status.HTTP_200_OK)
