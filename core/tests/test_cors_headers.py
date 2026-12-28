"""Browser clients can only send request headers that the CORS preflight allows."""

from django.test import SimpleTestCase
from django.urls import reverse

BROWSER_ORIGINS = (
    'https://befood.com.bd',
    'https://www.befood.com.bd',
    'https://app.befood.com.bd',
)
# Every custom header the React site and the Flutter Web app send.
CLIENT_HEADERS = (
    'authorization',
    'content-type',
    'idempotency-key',
    'x-client-type',
    'x-guest-session-id',
    'x-registration-source',
)


class CorsPreflightTests(SimpleTestCase):
    def test_client_headers_are_allowed_for_browser_origins(self):
        for origin in BROWSER_ORIGINS:
            with self.subTest(origin=origin):
                response = self.client.options(
                    reverse('user_management:customer-register'),
                    headers={
                        'origin': origin,
                        'access-control-request-method': 'POST',
                        'access-control-request-headers': ','.join(CLIENT_HEADERS),
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['access-control-allow-origin'], origin)
                allowed = {
                    header.strip().lower()
                    for header in response.headers['access-control-allow-headers'].split(',')
                }
                self.assertEqual(set(CLIENT_HEADERS) - allowed, set())
