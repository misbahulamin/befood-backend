"""FAQ selection API + post_faq_selection coverage."""

from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from faqs.models import FaqQuestion, FaqType
from faqs.services import get_public_faq_catalog
from support.models import SupportAutoReplyPending, SupportConversation, SupportMessage
from support.services.auto_reply_settings import ensure_auto_reply_defaults
from support.services.messages import (
    FaqQuestionUnavailableError,
    post_faq_selection,
    post_message,
)
from support.services.notifications import _should_notify_customer
from support.services.realtime import serialize_message
from support.tests.test_support_inbox import _make_admin, _make_customer


def _make_type(**overrides) -> FaqType:
    defaults = {
        'name': f'FAQ Type {timezone.now().timestamp()}',
        'sort_order': 0,
        'is_active': True,
    }
    defaults.update(overrides)
    faq_type = FaqType(**defaults)
    faq_type.full_clean()
    faq_type.save()
    return faq_type


def _make_question(faq_type: FaqType, **overrides) -> FaqQuestion:
    defaults = {
        'type': faq_type,
        'question': 'How do I pause meals?',
        'answer': 'Open Meal ON/OFF and toggle off. See https://befood.app/help',
        'is_published': True,
        'sort_order': 0,
    }
    defaults.update(overrides)
    question = FaqQuestion(**defaults)
    question.full_clean()
    question.save()
    return question


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class FaqReplyServiceTests(APITestCase):
    def setUp(self):
        ensure_auto_reply_defaults()
        self.customer = _make_customer('faqcust', 'faqcust@example.com', '1733333333')
        self.conversation = SupportConversation.objects.create(
            customer=self.customer.customer_profile,
        )
        self.faq_type = _make_type(name='Ordering')
        self.question = _make_question(self.faq_type)

    def test_happy_path_creates_pair_and_skips_hours_auto(self):
        with self.captureOnCommitCallbacks(execute=True):
            customer_msg, reply_msg = post_faq_selection(
                conversation=self.conversation,
                sender_user=self.customer,
                faq_question_public_id=self.question.public_id,
                client_request_id='req-1',
                broadcast=False,
            )
        self.assertEqual(customer_msg.body, self.question.question)
        self.assertEqual(reply_msg.body, self.question.answer)
        self.assertEqual(customer_msg.message_origin, SupportMessage.MessageOrigin.FAQ)
        self.assertEqual(reply_msg.message_origin, SupportMessage.MessageOrigin.FAQ)
        self.assertFalse(reply_msg.is_auto_reply)
        self.assertEqual(reply_msg.sender_type, SupportMessage.SenderType.SYSTEM)
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.admin_unread_count, 1)
        self.assertEqual(self.conversation.customer_unread_count, 1)
        self.assertFalse(
            SupportAutoReplyPending.objects.filter(conversation=self.conversation).exists()
        )

    def test_unpublished_or_inactive_rejected(self):
        unpublished = _make_question(
            self.faq_type,
            question='Secret?',
            answer='Nope',
            is_published=False,
        )
        with self.assertRaises(FaqQuestionUnavailableError):
            post_faq_selection(
                conversation=self.conversation,
                sender_user=self.customer,
                faq_question_public_id=unpublished.public_id,
                client_request_id='req-unpub',
                broadcast=False,
            )
        inactive_type = _make_type(name='Inactive Cat', is_active=False)
        inactive_q = _make_question(inactive_type, question='Hidden?', answer='Yes')
        with self.assertRaises(FaqQuestionUnavailableError):
            post_faq_selection(
                conversation=self.conversation,
                sender_user=self.customer,
                faq_question_public_id=inactive_q.public_id,
                client_request_id='req-inactive',
                broadcast=False,
            )
        self.assertEqual(SupportMessage.objects.filter(conversation=self.conversation).count(), 0)

    def test_idempotent_replay_and_conflict(self):
        first_q, first_r = post_faq_selection(
            conversation=self.conversation,
            sender_user=self.customer,
            faq_question_public_id=self.question.public_id,
            client_request_id='same-key',
            broadcast=False,
        )
        again_q, again_r = post_faq_selection(
            conversation=self.conversation,
            sender_user=self.customer,
            faq_question_public_id=self.question.public_id,
            client_request_id='same-key',
            broadcast=False,
        )
        self.assertEqual(first_q.pk, again_q.pk)
        self.assertEqual(first_r.pk, again_r.pk)
        self.assertTrue(getattr(again_q, 'idempotent_replay', False))
        other = _make_question(
            self.faq_type,
            question='Other Q?',
            answer='Other A',
            sort_order=2,
        )
        from support.services.idempotency import IdempotencyConflictError

        with self.assertRaises(IdempotencyConflictError):
            post_faq_selection(
                conversation=self.conversation,
                sender_user=self.customer,
                faq_question_public_id=other.public_id,
                client_request_id='same-key',
                broadcast=False,
            )

    def test_history_stable_after_faq_edit_and_delete(self):
        customer_msg, reply_msg = post_faq_selection(
            conversation=self.conversation,
            sender_user=self.customer,
            faq_question_public_id=self.question.public_id,
            client_request_id='stable-1',
            broadcast=False,
        )
        original_q = customer_msg.body
        original_a = reply_msg.body
        self.question.question = 'Edited question'
        self.question.answer = 'Edited answer'
        self.question.save()
        customer_msg.refresh_from_db()
        reply_msg.refresh_from_db()
        self.assertEqual(customer_msg.body, original_q)
        self.assertEqual(reply_msg.body, original_a)

        self.question.delete()
        customer_msg.refresh_from_db()
        reply_msg.refresh_from_db()
        self.assertIsNone(customer_msg.faq_question_id)
        self.assertEqual(customer_msg.body, original_q)
        self.assertEqual(reply_msg.body, original_a)
        payload = serialize_message(reply_msg)
        self.assertEqual(payload['message_origin'], 'faq')
        self.assertIsNone(payload['faq_question_public_id'])

    def test_typed_message_still_schedules_hours_auto(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Typed help please',
                broadcast=False,
            )
        self.assertTrue(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).exists()
        )

    def test_should_notify_faq_origin(self):
        _, reply = post_faq_selection(
            conversation=self.conversation,
            sender_user=self.customer,
            faq_question_public_id=self.question.public_id,
            client_request_id='notify-1',
            broadcast=False,
        )
        self.assertTrue(_should_notify_customer(reply))


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class FaqReplyAPITests(APITestCase):
    def setUp(self):
        self.customer = _make_customer('faqapicust', 'faqapicust@example.com', '1744444444')
        self.other = _make_customer('faqapiother', 'faqapiother@example.com', '1755555555')
        self.admin = _make_admin('faqapiadmin', 'faqapiadmin@example.com')
        self.customer_token = Token.objects.create(user=self.customer)
        self.other_token = Token.objects.create(user=self.other)
        self.admin_token = Token.objects.create(user=self.admin)
        self.url = '/api/v1/support/faq-replies/'
        self.inbox_url = '/api/v1/support/inbox/'
        self.faq_type = _make_type(name='API Ordering')
        self.question = _make_question(self.faq_type)

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_post_faq_reply_201_and_inbox_keys(self):
        self._auth(self.customer_token)
        response = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'api-req-1',
                'answer': 'forged client answer',
                'body': 'ignored',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            response.data['customer_message']['body'],
            self.question.question,
        )
        self.assertEqual(response.data['reply_message']['body'], self.question.answer)
        self.assertEqual(response.data['reply_message']['message_origin'], 'faq')
        self.assertFalse(response.data['reply_message']['is_auto_reply'])
        self.assertEqual(
            response.data['reply_message']['faq_question_public_id'],
            str(self.question.public_id),
        )

        inbox = self.client.get(self.inbox_url)
        self.assertEqual(inbox.status_code, status.HTTP_200_OK)
        origins = {m['message_origin'] for m in inbox.data['messages']}
        self.assertIn('faq', origins)
        for message in inbox.data['messages']:
            self.assertIn('faq_question_public_id', message)
            self.assertIn('message_origin', message)

    def test_idempotent_replay_200(self):
        self._auth(self.customer_token)
        payload = {
            'faq_question_public_id': str(self.question.public_id),
            'client_request_id': 'api-req-dup',
        }
        first = self.client.post(self.url, payload, format='json')
        second = self.client.post(self.url, payload, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(
            first.data['customer_message']['public_id'],
            second.data['customer_message']['public_id'],
        )
        self.assertEqual(
            SupportMessage.objects.filter(
                conversation__customer=self.customer.customer_profile,
                message_origin=SupportMessage.MessageOrigin.FAQ,
            ).count(),
            2,
        )

    def test_404_unpublished(self):
        unpublished = _make_question(
            self.faq_type,
            question='No',
            answer='Hidden',
            is_published=False,
        )
        self._auth(self.customer_token)
        response = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(unpublished.public_id),
                'client_request_id': 'api-404',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_409_same_key_different_question(self):
        other = _make_question(
            self.faq_type,
            question='Alt?',
            answer='Alt A',
            sort_order=3,
        )
        self._auth(self.customer_token)
        first = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'conflict-key',
            },
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        conflict = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(other.public_id),
                'client_request_id': 'conflict-key',
            },
            format='json',
        )
        self.assertEqual(conflict.status_code, status.HTTP_409_CONFLICT)

    def test_admin_token_forbidden(self):
        self._auth(self.admin_token)
        response = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'admin-try',
            },
            format='json',
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED),
        )

    def test_other_customer_cannot_pollute_conversation(self):
        # Ensure customer A has a conversation, then other customer posts to own thread only.
        self._auth(self.customer_token)
        self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'own-1',
            },
            format='json',
        )
        own_count = SupportMessage.objects.filter(
            conversation__customer=self.customer.customer_profile,
        ).count()
        self._auth(self.other_token)
        response = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'other-1',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            SupportMessage.objects.filter(
                conversation__customer=self.customer.customer_profile,
            ).count(),
            own_count,
        )
        self.assertEqual(
            SupportMessage.objects.filter(
                conversation__customer=self.other.customer_profile,
            ).count(),
            2,
        )

    @patch('support.services.notifications.notify_customer_of_admin_reply')
    def test_offline_schedules_one_notification(self, notify_mock):
        self._auth(self.customer_token)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.url,
                {
                    'faq_question_public_id': str(self.question.public_id),
                    'client_request_id': 'notify-offline',
                },
                format='json',
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(notify_mock.call_count, 1)

    @patch('support.services.notifications.create_inbox_notification')
    @patch('support.services.notifications.is_customer_present', return_value=True)
    def test_online_presence_skips_push(self, _present, inbox_mock):
        from support.services.notifications import notify_customer_of_admin_reply

        self._auth(self.customer_token)
        response = self.client.post(
            self.url,
            {
                'faq_question_public_id': str(self.question.public_id),
                'client_request_id': 'notify-online',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        reply_id = SupportMessage.objects.get(
            public_id=response.data['reply_message']['public_id']
        ).pk
        notify_customer_of_admin_reply(reply_id)
        inbox_mock.assert_not_called()
        _present.assert_called()

    def test_public_faq_catalog_unchanged(self):
        catalog = list(get_public_faq_catalog())
        self.assertTrue(any(t.public_id == self.faq_type.public_id for t in catalog))
        public = self.client.get('/faqs/public/')
        self.assertEqual(public.status_code, status.HTTP_200_OK)
