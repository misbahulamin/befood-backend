from unittest.mock import patch
from uuid import uuid4

from channels.testing import WebsocketCommunicator
from django.db import IntegrityError
from django.test import TransactionTestCase, override_settings
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core.asgi import application
from support.models import SupportConversation, SupportMessage
from support.services.conversations import get_or_create_conversation
from support.services.messages import post_message
from support.services.presence import mark_customer_online
from support.tests.test_support_inbox import _make_admin, _make_customer


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class AdminStartConversationAPITests(APITestCase):
    def setUp(self):
        self.customer = _make_customer('startcust', 'startcust@example.com', '1811111111')
        self.admin = _make_admin('startadmin', 'startadmin@example.com')
        self.customer_token = Token.objects.create(user=self.customer)
        self.admin_token = Token.objects.create(user=self.admin)
        self.start_url = '/api/v1/web/support/conversations/start/'
        self.inbox_url = '/api/v1/support/inbox/'
        self.messages_url = '/api/v1/support/messages/'
        self.profile = self.customer.customer_profile

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def _start(self, payload, token=None):
        self._auth(token or self.admin_token)
        return self.client.post(self.start_url, payload, format='json')

    def test_start_empty_conversation_201(self):
        response = self._start({'customer_public_id': str(self.profile.public_id)})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data['created'])
        self.assertIsNone(response.data['message'])
        conversation = SupportConversation.objects.get(customer=self.profile)
        self.assertEqual(response.data['conversation']['public_id'], str(conversation.public_id))
        self.assertEqual(response.data['conversation']['status'], 'open')
        self.assertEqual(SupportMessage.objects.filter(conversation=conversation).count(), 0)

    def test_start_with_first_message_201(self):
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'Welcome to BeFood',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data['created'])
        message = response.data['message']
        self.assertEqual(message['sender_type'], 'admin')
        self.assertEqual(message['body'], 'Welcome to BeFood')
        self.assertFalse(message['is_read_by_customer'])
        self.assertTrue(message['is_read_by_admin'])
        self.assertIsNotNone(message['created_at'])

        conversation = SupportConversation.objects.get(customer=self.profile)
        self.assertEqual(conversation.customer_unread_count, 1)
        self.assertEqual(conversation.last_message_sender, SupportConversation.LastMessageSender.ADMIN)
        self.assertEqual(conversation.last_message, 'Welcome to BeFood')
        self.assertEqual(SupportMessage.objects.filter(conversation=conversation).count(), 1)
        self.assertEqual(response.data['conversation']['customer_unread_count'], 1)

    def test_reuse_existing_conversation_200(self):
        existing = SupportConversation.objects.create(customer=self.profile)
        response = self._start({'customer_public_id': str(self.profile.public_id)})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['created'])
        self.assertEqual(response.data['conversation']['public_id'], str(existing.public_id))
        self.assertEqual(SupportConversation.objects.filter(customer=self.profile).count(), 1)

    def test_two_starts_yield_one_conversation(self):
        first = self._start({'customer_public_id': str(self.profile.public_id)})
        second = self._start({'customer_public_id': str(self.profile.public_id)})
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(
            first.data['conversation']['public_id'],
            second.data['conversation']['public_id'],
        )
        self.assertEqual(SupportConversation.objects.filter(customer=self.profile).count(), 1)

    def test_unknown_customer_404(self):
        response = self._start({'customer_public_id': str(uuid4())})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(SupportConversation.objects.count(), 0)
        self.assertEqual(SupportMessage.objects.count(), 0)

    def test_non_admin_403(self):
        response = self._start(
            {'customer_public_id': str(self.profile.public_id)},
            token=self.customer_token,
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(SupportConversation.objects.count(), 0)

    def test_unauthenticated_401(self):
        self.client.credentials()
        response = self.client.post(
            self.start_url,
            {'customer_public_id': str(self.profile.public_id)},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_blank_message_rejected(self):
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': '   ',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(SupportConversation.objects.count(), 0)
        self.assertEqual(SupportMessage.objects.count(), 0)

    def test_blank_body_alias_rejected(self):
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'body': '',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(SupportMessage.objects.count(), 0)

    def test_customer_inbox_shows_admin_initiated_message(self):
        started = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'Hello from support',
            }
        )
        public_id = started.data['conversation']['public_id']
        conversation = SupportConversation.objects.get(public_id=public_id)
        self.assertEqual(conversation.customer_unread_count, 1)

        self._auth(self.customer_token)
        inbox = self.client.get(self.inbox_url)
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        self.assertEqual(inbox.data['conversation']['public_id'], public_id)
        self.assertEqual(inbox.data['messages'][0]['sender_type'], 'admin')
        self.assertEqual(inbox.data['messages'][0]['body'], 'Hello from support')
        self.assertEqual(inbox.data['conversation']['customer_unread_count'], 0)
        conversation.refresh_from_db()
        self.assertEqual(conversation.customer_unread_count, 0)
        stored = SupportMessage.objects.get(conversation=conversation)
        self.assertTrue(stored.is_read_by_customer)
        self.assertEqual(
            parse_datetime(inbox.data['messages'][0]['created_at']),
            stored.created_at,
        )

    def test_empty_admin_start_reused_by_customer_inbox(self):
        started = self._start({'customer_public_id': str(self.profile.public_id)})
        public_id = started.data['conversation']['public_id']
        self._auth(self.customer_token)
        inbox = self.client.get(self.inbox_url)
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        self.assertEqual(inbox.data['conversation']['public_id'], public_id)
        self.assertEqual(inbox.data['messages'], [])
        self.assertEqual(SupportConversation.objects.filter(customer=self.profile).count(), 1)

    def test_customer_reply_stays_on_same_thread(self):
        started = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'Checking in',
            }
        )
        public_id = started.data['conversation']['public_id']
        self._auth(self.customer_token)
        reply = self.client.post(self.messages_url, {'message': 'Thanks'}, format='json')
        self.assertEqual(reply.status_code, status.HTTP_201_CREATED)
        conversation = SupportConversation.objects.get(customer=self.profile)
        self.assertEqual(str(conversation.public_id), public_id)
        self.assertEqual(conversation.admin_unread_count, 1)
        bodies = list(
            conversation.messages.order_by('created_at', 'id').values_list('body', flat=True)
        )
        self.assertEqual(bodies, ['Checking in', 'Thanks'])

    def test_start_reopens_closed_conversation(self):
        existing = SupportConversation.objects.create(
            customer=self.profile,
            status=SupportConversation.Status.CLOSED,
        )
        response = self._start({'customer_public_id': str(self.profile.public_id)})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['conversation']['public_id'], str(existing.public_id))
        self.assertEqual(response.data['conversation']['status'], 'open')
        existing.refresh_from_db()
        self.assertEqual(existing.status, SupportConversation.Status.OPEN)

    def test_admin_message_reopens_closed_conversation(self):
        existing = SupportConversation.objects.create(
            customer=self.profile,
            status=SupportConversation.Status.CLOSED,
        )
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'Reopening with a note',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        existing.refresh_from_db()
        self.assertEqual(existing.status, SupportConversation.Status.OPEN)
        self.assertEqual(existing.messages.count(), 1)

        existing.status = SupportConversation.Status.CLOSED
        existing.save(update_fields=['status'])
        self._auth(self.admin_token)
        reply = self.client.post(
            f'/api/v1/web/support/conversations/{existing.public_id}/reply/',
            {'message': 'Still here'},
            format='json',
        )
        self.assertEqual(reply.status_code, status.HTTP_201_CREATED)
        existing.refresh_from_db()
        self.assertEqual(existing.status, SupportConversation.Status.OPEN)

    def test_customer_reply_reopens_closed_conversation(self):
        conversation = SupportConversation.objects.create(
            customer=self.profile,
            status=SupportConversation.Status.CLOSED,
        )
        self._auth(self.customer_token)
        response = self.client.post(self.messages_url, {'message': 'I need help again'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        conversation.refresh_from_db()
        self.assertEqual(conversation.status, SupportConversation.Status.OPEN)
        self.assertEqual(str(conversation.public_id), response.data and str(conversation.public_id))
        self.assertTrue(conversation.messages.filter(body='I need help again').exists())

    def test_get_or_create_is_idempotent_and_refetches_on_integrity_error(self):
        first, created = get_or_create_conversation(self.profile)
        second, created_again = get_or_create_conversation(self.profile)
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(SupportConversation.objects.filter(customer=self.profile).count(), 1)

        with patch.object(
            SupportConversation.objects,
            'get_or_create',
            side_effect=IntegrityError,
        ):
            raced, raced_created = get_or_create_conversation(self.profile)
        self.assertFalse(raced_created)
        self.assertEqual(raced.pk, first.pk)

    def test_reopen_archived_and_system_message_does_not_reopen(self):
        conversation = SupportConversation.objects.create(
            customer=self.profile,
            status=SupportConversation.Status.ARCHIVED,
        )
        response = self._start({'customer_public_id': str(self.profile.public_id)})
        self.assertEqual(response.data['conversation']['status'], 'open')

        conversation.refresh_from_db()
        conversation.status = SupportConversation.Status.ARCHIVED
        conversation.save(update_fields=['status'])
        post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.SYSTEM,
            sender_user=None,
            body='System note',
            broadcast=False,
        )
        conversation.refresh_from_db()
        self.assertEqual(conversation.status, SupportConversation.Status.ARCHIVED)

        post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.CUSTOMER,
            sender_user=self.customer,
            body='Customer continues',
            broadcast=False,
        )
        conversation.refresh_from_db()
        self.assertEqual(conversation.status, SupportConversation.Status.OPEN)
        self.assertEqual(conversation.last_message, 'Customer continues')
        self.assertEqual(
            conversation.last_message_sender,
            SupportConversation.LastMessageSender.CUSTOMER,
        )

    def test_schema_includes_start_route(self):
        response = self.client.get(
            '/api/schema/',
            HTTP_ACCEPT='application/vnd.oai.openapi+json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        content = response.content.decode()
        self.assertIn('/api/v1/web/support/conversations/start/', content)
        self.assertIn('Admin Support', content)
        self.assertIn('customer_public_id', content)


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class AdminStartNotificationTests(APITestCase):
    def setUp(self):
        self.customer = _make_customer('startnotify', 'startnotify@example.com', '1822222222')
        self.admin = _make_admin('startnotifyadmin', 'startnotifyadmin@example.com')
        self.admin_token = Token.objects.create(user=self.admin)
        self.start_url = '/api/v1/web/support/conversations/start/'
        self.profile = self.customer.customer_profile

    def _start(self, payload):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.start_url, payload, format='json')

    @patch('support.services.notifications.send_to_tokens')
    @patch('support.services.notifications.get_user_device_tokens', return_value=['tok'])
    @patch('support.services.notifications.create_inbox_notification')
    def test_offline_customer_gets_push_for_first_admin_message(
        self, mock_inbox, mock_tokens, mock_send
    ):
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'We wanted to reach out',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        mock_inbox.assert_called_once()
        mock_send.assert_called_once()
        _args, kwargs = mock_send.call_args
        data = _args[3] if len(_args) > 3 else kwargs.get('data')
        self.assertEqual(data['type'], 'support_reply')
        self.assertEqual(data['screen'], 'support_inbox')
        self.assertEqual(
            data['conversation_public_id'],
            response.data['conversation']['public_id'],
        )
        self.assertEqual(data['message_public_id'], response.data['message']['public_id'])

    @patch('support.services.notifications.send_to_tokens')
    @patch('support.services.notifications.create_inbox_notification')
    def test_online_customer_skips_push(self, mock_inbox, mock_send):
        conversation, _created = get_or_create_conversation(self.profile)
        mark_customer_online(
            user_id=self.customer.id,
            conversation_public_id=str(conversation.public_id),
        )
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'You are already here',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data['message'])
        mock_inbox.assert_not_called()
        mock_send.assert_not_called()

    @patch(
        'support.services.notifications.send_to_tokens',
        side_effect=RuntimeError('boom'),
    )
    @patch('support.services.notifications.get_user_device_tokens', return_value=['tok'])
    @patch('support.services.notifications.create_inbox_notification')
    def test_push_failure_keeps_conversation_and_message(self, mock_inbox, mock_tokens, mock_send):
        response = self._start(
            {
                'customer_public_id': str(self.profile.public_id),
                'message': 'Still stored',
            }
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        conversation = SupportConversation.objects.get(customer=self.profile)
        self.assertTrue(
            SupportMessage.objects.filter(conversation=conversation, body='Still stored').exists()
        )


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
    ALLOWED_HOSTS=['*'],
)
class AdminStartRealtimeTests(TransactionTestCase):
    def setUp(self):
        self.customer = _make_customer('startrt', 'startrt@example.com', '1833333333')
        self.admin = _make_admin('startrtadmin', 'startrtadmin@example.com')
        self.admin_token = Token.objects.create(user=self.admin)
        self.customer_token = Token.objects.create(user=self.customer)
        self.profile = self.customer.customer_profile

    def _conversation_ws(self, public_id, token):
        return WebsocketCommunicator(
            application,
            f'/ws/support/{public_id}/?token={token}',
            headers=[(b'origin', b'http://localhost')],
        )

    def _inbox_ws(self, token):
        return WebsocketCommunicator(
            application,
            f'/ws/support/inbox/?token={token}',
            headers=[(b'origin', b'http://localhost')],
        )

    async def test_start_with_message_broadcasts_receive_and_inbox_update(self):
        from channels.db import database_sync_to_async
        from rest_framework.test import APIClient

        def _create_empty():
            conversation, created = get_or_create_conversation(self.profile)
            self.assertTrue(created)
            return str(conversation.public_id)

        public_id = await database_sync_to_async(_create_empty)()
        customer_ws = self._conversation_ws(public_id, self.customer_token.key)
        inbox_ws = self._inbox_ws(self.admin_token.key)
        self.assertTrue((await customer_ws.connect())[0])
        self.assertTrue((await inbox_ws.connect())[0])

        def _start():
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f'Token {self.admin_token.key}')
            return client.post(
                '/api/v1/web/support/conversations/start/',
                {
                    'customer_public_id': str(self.profile.public_id),
                    'message': 'Live hello',
                },
                format='json',
            )

        response = await database_sync_to_async(_start)()
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        got_receive = False
        for _ in range(12):
            event = await customer_ws.receive_json_from(timeout=5)
            if event.get('type') == 'message.receive':
                got_receive = True
                self.assertEqual(event['payload']['sender_type'], 'admin')
                self.assertEqual(event['payload']['body'], 'Live hello')
                break
        self.assertTrue(got_receive)

        got_updated = False
        for _ in range(12):
            event = await inbox_ws.receive_json_from(timeout=5)
            if event.get('type') == 'conversation.updated':
                got_updated = True
                self.assertEqual(event['payload']['last_message_sender'], 'admin')
                self.assertEqual(event['payload']['public_id'], public_id)
                break
        self.assertTrue(got_updated)

        await customer_ws.disconnect()
        await inbox_ws.disconnect()
