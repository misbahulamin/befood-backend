from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from analytics.models import (
    AnalyticsSession,
    AnonymousIdentityLink,
    UserActivityEvent,
    UserDeviceInstallation,
)
from analytics.services.exceptions import AnalyticsConflictError, AnalyticsValidationError
from analytics.services.ingest import ingest_event, ingest_event_batch
from user_management.models import CustomerProfile


class IngestServiceTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def _payload(self, **overrides):
        data = {
            'event_id': uuid4(),
            'event_name': 'screen_view',
            'platform': 'android',
            'occurred_at': self.now,
            'anonymous_id': 'anon-1',
            'installation_id': uuid4(),
            'properties': {'screen': 'home'},
        }
        data.update(overrides)
        return data

    def test_accepts_valid_event(self):
        result = ingest_event(self._payload())
        self.assertTrue(result.created)
        self.assertEqual(UserActivityEvent.objects.count(), 1)
        self.assertTrue(result.event.counts_as_active)

    def test_rejects_unknown_event_name(self):
        with self.assertRaises(AnalyticsValidationError):
            ingest_event(self._payload(event_name='not_a_real_event'))

    def test_rejects_sensitive_properties(self):
        with self.assertRaises(AnalyticsValidationError):
            ingest_event(self._payload(properties={'password': 'secret'}))

    def test_duplicate_event_id_same_fingerprint(self):
        payload = self._payload()
        first = ingest_event(payload)
        second = ingest_event(payload)
        self.assertTrue(first.created)
        self.assertTrue(second.duplicate)
        self.assertEqual(UserActivityEvent.objects.count(), 1)

    def test_conflicting_event_id_raises(self):
        event_id = uuid4()
        ingest_event(self._payload(event_id=event_id, properties={'screen': 'a'}))
        with self.assertRaises(AnalyticsConflictError):
            ingest_event(self._payload(event_id=event_id, properties={'screen': 'b'}))

    def test_business_key_dedupes(self):
        key = 'subscription:99:completed'
        first = ingest_event(
            self._payload(
                event_name='subscription_completed',
                business_key=key,
                event_source='server',
            )
        )
        second = ingest_event(
            self._payload(
                event_id=uuid4(),
                event_name='subscription_completed',
                business_key=key,
                event_source='client',
            )
        )
        self.assertTrue(first.created)
        self.assertTrue(second.duplicate)
        self.assertEqual(UserActivityEvent.objects.count(), 1)

    def test_batch_oversize_rejected(self):
        with override_settings(ANALYTICS_BATCH_MAX_EVENTS=2):
            with self.assertRaises(AnalyticsValidationError):
                ingest_event_batch([self._payload() for _ in range(3)])

    def test_anonymous_link_does_not_create_second_customer(self):
        Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username='link-user', email='link@example.com', password='pass12345'
        )
        customer = CustomerProfile.objects.create(user=user)
        anon = 'anon-link-1'
        install_id = uuid4()
        ingest_event(
            self._payload(anonymous_id=anon, installation_id=install_id, user=None)
        )
        before_users = User.objects.count()
        before_customers = CustomerProfile.objects.count()
        ingest_event(
            self._payload(
                event_id=uuid4(),
                anonymous_id=anon,
                installation_id=install_id,
            ),
            user=user,
        )
        self.assertEqual(User.objects.count(), before_users)
        self.assertEqual(CustomerProfile.objects.count(), before_customers)
        self.assertTrue(AnonymousIdentityLink.objects.filter(anonymous_id=anon).exists())
        event = UserActivityEvent.objects.filter(anonymous_id=anon, customer=customer).first()
        self.assertIsNotNone(event)

    def test_session_extends_within_timeout(self):
        install_id = uuid4()
        anon = 'anon-session'
        # Use past timestamps so future-skew validation does not reject.
        t0 = timezone.now() - timedelta(minutes=20)
        ingest_event(
            self._payload(
                occurred_at=t0,
                anonymous_id=anon,
                installation_id=install_id,
            )
        )
        ingest_event(
            self._payload(
                event_id=uuid4(),
                occurred_at=t0 + timedelta(minutes=10),
                anonymous_id=anon,
                installation_id=install_id,
            )
        )
        self.assertEqual(AnalyticsSession.objects.filter(is_open=True).count(), 1)
        self.assertEqual(AnalyticsSession.objects.count(), 1)

    def test_session_new_after_timeout(self):
        install_id = uuid4()
        anon = 'anon-session-2'
        t0 = timezone.now() - timedelta(minutes=45)
        with override_settings(ANALYTICS_SESSION_TIMEOUT_MINUTES=30):
            ingest_event(
                self._payload(
                    occurred_at=t0,
                    anonymous_id=anon,
                    installation_id=install_id,
                )
            )
            ingest_event(
                self._payload(
                    event_id=uuid4(),
                    occurred_at=t0 + timedelta(minutes=31),
                    anonymous_id=anon,
                    installation_id=install_id,
                )
            )
        self.assertEqual(AnalyticsSession.objects.count(), 2)
        self.assertEqual(AnalyticsSession.objects.filter(is_open=True).count(), 1)

    def test_token_refresh_does_not_count_as_active(self):
        result = ingest_event(self._payload(event_name='token_refresh'))
        self.assertFalse(result.event.counts_as_active)

    def test_accepts_journey_events(self):
        for name in (
            'package_card_impression',
            'subscribe_clicked',
            'package_menu_viewed',
            'recharge_started',
            'tap_for_balance',
            'scroll_depth',
            'meal_on',
            'test_meal_started',
        ):
            result = ingest_event(
                self._payload(
                    event_id=uuid4(),
                    event_name=name,
                    properties={'screen': 'packages', 'package_id': '1'},
                )
            )
            self.assertTrue(result.created, msg=name)

    def test_rejects_payment_number_property(self):
        with self.assertRaises(AnalyticsValidationError):
            ingest_event(
                self._payload(
                    event_name='payment_number_copied',
                    properties={'payment_number': '01700000000'},
                )
            )

    def test_strips_sensitive_when_reject_disabled(self):
        with override_settings(ANALYTICS_REJECT_SENSITIVE_PROPERTIES=False):
            result = ingest_event(
                self._payload(
                    event_name='payment_number_copied',
                    properties={
                        'payment_number': '01700000000',
                        'copied_label': 'bkash',
                        'screen': 'wallet',
                    },
                )
            )
        self.assertTrue(result.created)
        self.assertNotIn('payment_number', result.event.properties)
        self.assertEqual(result.event.properties.get('copied_label'), 'bkash')

    def test_stores_flow_id_and_environment(self):
        flow = str(uuid4())
        result = ingest_event(
            self._payload(
                event_name='subscribe_started',
                flow_id=flow,
                environment='development',
                properties={'package_id': '42', 'screen': 'package_detail'},
            )
        )
        self.assertTrue(result.created)
        self.assertEqual(result.event.flow_id, flow)
        self.assertEqual(result.event.environment, 'development')

    def test_flow_id_from_properties_fallback(self):
        flow = str(uuid4())
        result = ingest_event(
            self._payload(
                event_name='recharge_started',
                properties={'flow_id': flow, 'screen': 'wallet'},
            )
        )
        self.assertEqual(result.event.flow_id, flow)

    def test_invalid_environment_rejected(self):
        with self.assertRaises(AnalyticsValidationError):
            ingest_event(self._payload(environment='local-dev'))


class IngestAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse('analytics:event-ingest')
        self.batch_url = reverse('analytics:event-batch-ingest')
        self.now = timezone.now().isoformat().replace('+00:00', 'Z')

    def _body(self, **overrides):
        data = {
            'event_id': str(uuid4()),
            'event_name': 'page_view',
            'platform': 'web',
            'occurred_at': self.now,
            'anonymous_id': 'anon-api',
            'properties': {'path': '/home'},
        }
        data.update(overrides)
        return data

    def test_api_accepts_anonymous_event(self):
        response = self.client.post(self.url, self._body(), format='json')
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['created'])

    def test_api_duplicate_returns_200(self):
        body = self._body()
        self.assertEqual(self.client.post(self.url, body, format='json').status_code, 201)
        response = self.client.post(self.url, body, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['duplicate'])

    def test_api_conflict_returns_409(self):
        event_id = str(uuid4())
        self.client.post(
            self.url, self._body(event_id=event_id, properties={'path': '/a'}), format='json'
        )
        response = self.client.post(
            self.url, self._body(event_id=event_id, properties={'path': '/b'}), format='json'
        )
        self.assertEqual(response.status_code, 409)

    def test_api_unknown_event_returns_422(self):
        response = self.client.post(
            self.url, self._body(event_name='totally_unknown'), format='json'
        )
        self.assertEqual(response.status_code, 422)

    def test_api_batch_oversize_returns_422(self):
        with override_settings(ANALYTICS_BATCH_MAX_EVENTS=2):
            response = self.client.post(
                self.batch_url,
                {'events': [self._body() for _ in range(3)]},
                format='json',
            )
        self.assertEqual(response.status_code, 422)

    def test_authenticated_ingest_links_user(self):
        Group.objects.get_or_create(name='CUSTOMER')
        user = User.objects.create_user(
            username='api-user', email='api@example.com', password='pass12345'
        )
        CustomerProfile.objects.create(user=user)
        token = Token.objects.create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = self.client.post(
            self.url,
            self._body(anonymous_id='anon-auth'),
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        event = UserActivityEvent.objects.get(event_id=response.data['event_id'])
        self.assertEqual(event.user_id, user.pk)
