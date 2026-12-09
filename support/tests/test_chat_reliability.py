"""Reliability regressions: soft-fail broadcast, ack, unread, presence, idempotency."""

from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.core import mail
from django.core.cache import cache
from django.test import TransactionTestCase, override_settings
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from core.asgi import application
from support.models import SupportConversation, SupportMessage
from support.services.messages import post_message
from support.services.notifications import (
    notify_admins_of_customer_message,
    notify_customer_of_admin_reply,
)
from support.services.presence import (
    PRESENCE_CUSTOMER_PREFIX,
    is_any_admin_present,
    is_customer_present,
    mark_admin_online,
    mark_customer_online,
    refresh_presence,
)
from support.tests.test_support_inbox import _make_admin, _make_customer


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class SupportReliabilityRestTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.customer = _make_customer('relcust', 'relcust@example.com', '1791111111')
        self.admin = _make_admin('reladmin', 'reladmin@example.com')
        self.customer_token = Token.objects.create(user=self.customer)
        self.admin_token = Token.objects.create(user=self.admin)
        self.messages_url = '/api/v1/support/messages/'
        self.inbox_url = '/api/v1/support/inbox/'
        self.unread_url = '/api/v1/support/unread/'
        self.admin_list_url = '/api/v1/web/support/conversations/'

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    @patch(
        'support.services.realtime.async_to_sync',
        side_effect=ConnectionError('redis down'),
    )
    def test_customer_post_persists_when_broadcast_fails(self, _broadcast):
        self._auth(self.customer_token)
        response = self.client.post(
            self.messages_url,
            {'message': 'Saved despite redis'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            SupportMessage.objects.filter(body='Saved despite redis').exists()
        )

    @patch(
        'support.services.realtime.async_to_sync',
        side_effect=ConnectionError('redis down'),
    )
    def test_inbox_get_clears_unread_when_broadcast_fails(self, _broadcast):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile,
            customer_unread_count=2,
        )
        post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.ADMIN,
            sender_user=self.admin,
            body='Unread reply',
            broadcast=False,
        )
        self._auth(self.customer_token)
        response = self.client.get(self.inbox_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        conversation.refresh_from_db()
        self.assertEqual(conversation.customer_unread_count, 0)

    def test_unread_summary_does_not_mark_read(self):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile
        )
        post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.ADMIN,
            sender_user=self.admin,
            body='Badge me',
            broadcast=False,
        )
        conversation.refresh_from_db()
        self.assertEqual(conversation.customer_unread_count, 1)

        self._auth(self.customer_token)
        summary = self.client.get(self.unread_url)
        self.assertEqual(summary.status_code, status.HTTP_200_OK)
        self.assertEqual(summary.data['customer_unread_count'], 1)
        self.assertEqual(
            summary.data['conversation_public_id'],
            str(conversation.public_id),
        )
        conversation.refresh_from_db()
        self.assertEqual(conversation.customer_unread_count, 1)
        self.assertFalse(
            SupportMessage.objects.get(body='Badge me').is_read_by_customer
        )

        inbox = self.client.get(self.inbox_url)
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        self.assertEqual(inbox.data['conversation']['customer_unread_count'], 0)
        after = self.client.get(self.unread_url)
        self.assertEqual(after.data['customer_unread_count'], 0)

    def test_unread_summary_requires_auth(self):
        response = self.client.get(self.unread_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_idempotent_customer_send_replays_same_body(self):
        self._auth(self.customer_token)
        headers = {'HTTP_IDEMPOTENCY_KEY': 'msg-key-1'}
        first = self.client.post(
            self.messages_url,
            {'message': 'Once'},
            format='json',
            **headers,
        )
        second = self.client.post(
            self.messages_url,
            {'message': 'Once'},
            format='json',
            **headers,
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data['public_id'], second.data['public_id'])
        self.assertEqual(SupportMessage.objects.filter(body='Once').count(), 1)

    def test_idempotent_customer_send_rejects_different_body(self):
        self._auth(self.customer_token)
        headers = {'HTTP_IDEMPOTENCY_KEY': 'msg-key-2'}
        first = self.client.post(
            self.messages_url,
            {'message': 'Original'},
            format='json',
            **headers,
        )
        conflict = self.client.post(
            self.messages_url,
            {'message': 'Changed'},
            format='json',
            **headers,
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(conflict.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(SupportMessage.objects.filter(conversation__customer=self.customer.customer_profile).count(), 1)

    def test_empty_admin_reply_still_rejected(self):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile,
            last_message='hi',
            last_message_at=conversation_now(),
        )
        self._auth(self.admin_token)
        response = self.client.post(
            f'{self.admin_list_url}{conversation.public_id}/reply/',
            {'message': '   '},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_global_admin_presence_still_emails_when_not_on_thread(self):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile
        )
        mark_admin_online(user_id=self.admin.id)
        self.assertTrue(is_any_admin_present())
        message = post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.CUSTOMER,
            sender_user=self.customer,
            body='Need a human on this thread',
            broadcast=False,
        )
        notify_admins_of_customer_message(message.pk)
        self.assertEqual(len(mail.outbox), 1)

    @patch('support.services.notifications.send_to_tokens')
    @patch('support.services.notifications.get_user_device_tokens', return_value=['tok'])
    @patch('support.services.notifications.create_inbox_notification')
    def test_expired_customer_presence_does_not_skip_push(
        self, mock_inbox, _tokens, mock_send
    ):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile
        )
        public_id = str(conversation.public_id)
        mark_customer_online(user_id=self.customer.id, conversation_public_id=public_id)
        refresh_presence(
            user_id=self.customer.id,
            is_admin=False,
            conversation_public_id=public_id,
        )
        self.assertTrue(is_customer_present(public_id))
        cache.delete(f'{PRESENCE_CUSTOMER_PREFIX}conv:{public_id}')
        self.assertFalse(is_customer_present(public_id))

        message = post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.ADMIN,
            sender_user=self.admin,
            body='After expiry',
            broadcast=False,
        )
        notify_customer_of_admin_reply(message.pk)
        mock_inbox.assert_called_once()
        self.assertEqual(mock_inbox.call_args.kwargs['body'], 'After expiry')
        mock_send.assert_called_once()

    @patch('support.services.notifications.send_to_tokens')
    @patch('support.services.notifications.get_user_device_tokens', return_value=['tok'])
    @patch('support.services.notifications.create_inbox_notification')
    def test_long_admin_message_preview_is_truncated(self, mock_inbox, _tokens, _send):
        conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile
        )
        body = 'A' * 250
        message = post_message(
            conversation=conversation,
            sender_type=SupportMessage.SenderType.ADMIN,
            sender_user=self.admin,
            body=body,
            broadcast=False,
        )
        notify_customer_of_admin_reply(message.pk)
        preview = mock_inbox.call_args.kwargs['body']
        self.assertLessEqual(len(preview), 200)
        self.assertTrue(preview.endswith('...'))
        self.assertTrue(preview.startswith('A'))


def conversation_now():
    from django.utils import timezone

    return timezone.now()


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
    ALLOWED_HOSTS=['*'],
)
class SupportReliabilityWebsocketTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.customer = _make_customer('relws', 'relws@example.com', '1792222222')
        self.admin = _make_admin('relwsadmin', 'relwsadmin@example.com')
        self.customer_token = Token.objects.create(user=self.customer).key
        self.admin_token = Token.objects.create(user=self.admin).key
        self.conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile
        )

    def _ws(self, token: str):
        return WebsocketCommunicator(
            application,
            f'/ws/support/{self.conversation.public_id}/?token={token}',
            headers=[(b'origin', b'http://localhost')],
        )

    def _inbox(self, token: str):
        return WebsocketCommunicator(
            application,
            f'/ws/support/inbox/?token={token}',
            headers=[(b'origin', b'http://localhost')],
        )

    async def test_message_send_ack_and_empty_error(self):
        communicator = self._ws(self.customer_token)
        self.assertTrue((await communicator.connect())[0])

        await communicator.send_json_to(
            {'type': 'message.send', 'payload': {'message': 'Ack me'}}
        )
        ack = None
        for _ in range(8):
            event = await communicator.receive_json_from(timeout=5)
            if event.get('type') == 'message.ack':
                ack = event
                break
        self.assertIsNotNone(ack)
        self.assertEqual(ack['payload']['body'], 'Ack me')
        self.assertTrue(ack['payload']['public_id'])

        await communicator.send_json_to(
            {'type': 'message.send', 'payload': {'message': '   '}}
        )
        error = None
        for _ in range(8):
            event = await communicator.receive_json_from(timeout=5)
            if event.get('type') == 'error':
                error = event
                break
        self.assertIsNotNone(error)
        await communicator.disconnect()

    async def test_ws_idempotency_key_does_not_duplicate(self):
        communicator = self._ws(self.customer_token)
        self.assertTrue((await communicator.connect())[0])
        payload = {
            'type': 'message.send',
            'payload': {'message': 'Same', 'client_message_id': 'ws-k1'},
        }
        await communicator.send_json_to(payload)
        first = None
        for _ in range(8):
            event = await communicator.receive_json_from(timeout=5)
            if event.get('type') == 'message.ack':
                first = event['payload']['public_id']
                break
        await communicator.send_json_to(payload)
        second = None
        for _ in range(8):
            event = await communicator.receive_json_from(timeout=5)
            if event.get('type') == 'message.ack':
                second = event['payload']['public_id']
                break
        self.assertEqual(first, second)
        count = await database_sync_to_async(
            lambda: SupportMessage.objects.filter(body='Same').count()
        )()
        self.assertEqual(count, 1)
        await communicator.disconnect()

    async def test_inbox_connect_marks_admin_online_then_offline(self):
        inbox = self._inbox(self.admin_token)
        self.assertTrue((await inbox.connect())[0])
        online = await database_sync_to_async(is_any_admin_present)()
        self.assertTrue(online)
        await inbox.send_json_to({'type': 'presence.ping', 'payload': {}})
        still = await database_sync_to_async(is_any_admin_present)()
        self.assertTrue(still)
        await inbox.disconnect()
        offline = await database_sync_to_async(is_any_admin_present)()
        self.assertFalse(offline)

    async def test_rest_customer_post_reaches_inbox_only_admin(self):
        inbox = self._inbox(self.admin_token)
        self.assertTrue((await inbox.connect())[0])

        def _post():
            client = APIClient()
            token = Token.objects.get(user__username='relws')
            client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
            return client.post(
                '/api/v1/support/messages/',
                {'message': 'From REST'},
                format='json',
            )

        response = await database_sync_to_async(_post)()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        got = False
        for _ in range(10):
            event = await inbox.receive_json_from(timeout=5)
            if event.get('type') == 'conversation.updated':
                got = True
                self.assertEqual(event['payload']['last_message'], 'From REST')
                break
        self.assertTrue(got)
        await inbox.disconnect()
