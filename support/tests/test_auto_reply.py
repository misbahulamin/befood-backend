from datetime import datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from support.constants import DEFAULT_DURING_HOURS_TEMPLATE, DEFAULT_OUTSIDE_HOURS_TEMPLATE
from support.models import (
    SupportAutoReplyPending,
    SupportAutoReplySettings,
    SupportAutoReplyTemplateVersion,
    SupportConversation,
    SupportMessage,
)
from support.services.auto_reply import (
    cancel_pending_auto_reply,
    is_within_support_hours,
    process_due_auto_replies,
    schedule_auto_reply_if_needed,
)
from support.services.auto_reply_settings import (
    ensure_auto_reply_defaults,
    update_auto_reply_settings,
)
from support.services.conversations import get_or_create_conversation
from support.services.messages import post_auto_reply_message, post_message
from user_management.models import AdminProfile, CustomerProfile

DHAKA = ZoneInfo('Asia/Dhaka')


def _make_customer(username: str, email: str, phone: str) -> User:
    user = User.objects.create_user(
        username=username,
        email=email,
        password='StrongPassword123',
        is_active=True,
    )
    CustomerProfile.objects.create(user=user, phone=phone)
    return user


def _make_admin(username: str, email: str) -> User:
    group, _ = Group.objects.get_or_create(name='ADMIN')
    user = User.objects.create_user(
        username=username,
        email=email,
        password='StrongPassword123',
        is_active=True,
    )
    AdminProfile.objects.create(user=user, is_verified=True)
    user.groups.add(group)
    return user


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class AutoReplySettingsApiTests(APITestCase):
    def setUp(self):
        ensure_auto_reply_defaults()
        self.customer = _make_customer('arcust', 'arcust@example.com', '1733333333')
        self.admin = _make_admin('aradmin', 'aradmin@example.com')
        self.customer_token = Token.objects.create(user=self.customer)
        self.admin_token = Token.objects.create(user=self.admin)
        self.url = '/api/v1/web/support/auto-reply-settings/'

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_admin_get_defaults(self):
        self._auth(self.admin_token)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['is_enabled'])
        self.assertEqual(response.data['open_time'], '10:00:00')
        self.assertEqual(response.data['close_time'], '22:00:00')
        self.assertEqual(response.data['delay_minutes'], 5)
        self.assertIn('Thank you for contacting BeFood', response.data['during_hours_template'])
        self.assertEqual(response.data['during_hours_template_version'], 1)

    def test_customer_forbidden(self):
        self._auth(self.customer_token)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_401(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_delay_rejected(self):
        self._auth(self.admin_token)
        response = self.client.patch(self.url, {'delay_minutes': 0}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_creates_version_only_when_changed(self):
        self._auth(self.admin_token)
        before = self.client.get(self.url).data
        unchanged = self.client.patch(
            self.url,
            {
                'delay_minutes': 7,
                'during_hours_template': before['during_hours_template'],
            },
            format='json',
        )
        self.assertEqual(unchanged.status_code, status.HTTP_200_OK)
        self.assertEqual(unchanged.data['delay_minutes'], 7)
        self.assertEqual(
            unchanged.data['during_hours_template_version'],
            before['during_hours_template_version'],
        )

        changed = self.client.patch(
            self.url,
            {'during_hours_template': 'Updated during-hours copy.'},
            format='json',
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK)
        self.assertEqual(
            changed.data['during_hours_template_version'],
            before['during_hours_template_version'] + 1,
        )
        self.assertEqual(
            SupportAutoReplyTemplateVersion.objects.filter(slot='during_hours').count(),
            2,
        )


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class AutoReplyScheduleDispatchTests(TestCase):
    def setUp(self):
        ensure_auto_reply_defaults()
        self.customer = _make_customer('arsched', 'arsched@example.com', '1744444444')
        self.admin = _make_admin('arschedadmin', 'arschedadmin@example.com')
        self.conversation, _ = get_or_create_conversation(self.customer.customer_profile)

    def test_customer_message_schedules_pending(self):
        with self.captureOnCommitCallbacks(execute=True):
            message = post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Need help',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(
            conversation=self.conversation,
            status=SupportAutoReplyPending.Status.PENDING,
        )
        self.assertEqual(pending.trigger_message_id, message.pk)
        delta = pending.scheduled_for - message.created_at
        self.assertAlmostEqual(delta.total_seconds(), 5 * 60, delta=2)

    def test_disabled_skips_schedule(self):
        update_auto_reply_settings(is_enabled=False)
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Hello',
                broadcast=False,
            )
        self.assertFalse(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).exists()
        )

    def test_second_customer_message_does_not_reset(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='First',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(
            conversation=self.conversation,
            status=SupportAutoReplyPending.Status.PENDING,
        )
        original_due = pending.scheduled_for
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Second',
                broadcast=False,
            )
        self.assertEqual(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).count(),
            1,
        )
        pending.refresh_from_db()
        self.assertEqual(pending.scheduled_for, original_due)

    def test_admin_reply_cancels_pending(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Question',
                broadcast=False,
            )
        self.assertTrue(
            SupportAutoReplyPending.objects.filter(
                status=SupportAutoReplyPending.Status.PENDING
            ).exists()
        )
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.ADMIN,
                sender_user=self.admin,
                body='We are on it',
                broadcast=False,
            )
        self.assertFalse(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).exists()
        )
        self.assertTrue(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.CANCELLED,
            ).exists()
        )

    def test_system_message_does_not_schedule(self):
        settings_obj = SupportAutoReplySettings.load()
        post_auto_reply_message(
            conversation=self.conversation,
            body=settings_obj.during_hours_template.body,
            template_version=settings_obj.during_hours_template,
            broadcast=False,
        )
        self.assertFalse(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).exists()
        )

    def test_dispatch_sends_during_hours_template(self):
        with self.captureOnCommitCallbacks(execute=True):
            message = post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='During hours?',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(conversation=self.conversation)
        midday = datetime(2026, 6, 1, 15, 0, tzinfo=DHAKA)
        SupportAutoReplyPending.objects.filter(pk=pending.pk).update(
            scheduled_for=midday - timedelta(minutes=1),
            claimed_at=None,
            claim_token='',
            status=SupportAutoReplyPending.Status.PENDING,
        )
        result = process_due_auto_replies(now=midday)

        self.assertEqual(result.sent, 1)
        auto = SupportMessage.objects.filter(
            conversation=self.conversation,
            is_auto_reply=True,
        ).get()
        self.assertEqual(auto.sender_type, SupportMessage.SenderType.SYSTEM)
        self.assertEqual(auto.body, DEFAULT_DURING_HOURS_TEMPLATE)
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.customer_unread_count, 1)
        self.assertIsNotNone(self.conversation.last_auto_reply_at)
        self.assertFalse(message.is_auto_reply)

    def test_dispatch_outside_hours_template(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Late night',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(conversation=self.conversation)
        night = datetime(2026, 6, 1, 23, 30, tzinfo=DHAKA)
        SupportAutoReplyPending.objects.filter(pk=pending.pk).update(
            scheduled_for=night - timedelta(minutes=1),
            claimed_at=None,
            claim_token='',
        )
        result = process_due_auto_replies(now=night)
        self.assertEqual(result.sent, 1)
        auto = SupportMessage.objects.get(is_auto_reply=True)
        self.assertEqual(auto.body, DEFAULT_OUTSIDE_HOURS_TEMPLATE)

    def test_disable_at_dispatch_skips(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Will disable',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(conversation=self.conversation)
        update_auto_reply_settings(is_enabled=False)
        SupportAutoReplyPending.objects.filter(pk=pending.pk).update(
            scheduled_for=timezone.now() - timedelta(seconds=1)
        )
        result = process_due_auto_replies()
        self.assertEqual(result.skipped, 1)
        self.assertFalse(SupportMessage.objects.filter(is_auto_reply=True).exists())

    def test_cooldown_blocks_second_auto_reply(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='First window',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(conversation=self.conversation)
        SupportAutoReplyPending.objects.filter(pk=pending.pk).update(
            scheduled_for=timezone.now() - timedelta(seconds=1)
        )
        process_due_auto_replies()
        self.assertEqual(SupportMessage.objects.filter(is_auto_reply=True).count(), 1)

        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Again soon',
                broadcast=False,
            )
        self.assertFalse(
            SupportAutoReplyPending.objects.filter(
                conversation=self.conversation,
                status=SupportAutoReplyPending.Status.PENDING,
            ).exists()
        )

    def test_race_safe_claim_single_message(self):
        with self.captureOnCommitCallbacks(execute=True):
            post_message(
                conversation=self.conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=self.customer,
                body='Race',
                broadcast=False,
            )
        pending = SupportAutoReplyPending.objects.get(conversation=self.conversation)
        SupportAutoReplyPending.objects.filter(pk=pending.pk).update(
            scheduled_for=timezone.now() - timedelta(seconds=1)
        )
        r1 = process_due_auto_replies()
        r2 = process_due_auto_replies()
        self.assertEqual(r1.sent, 1)
        self.assertEqual(r2.sent, 0)
        self.assertEqual(SupportMessage.objects.filter(is_auto_reply=True).count(), 1)

    def test_hours_helper_midnight_span(self):
        local = datetime(2026, 1, 1, 23, 0, tzinfo=DHAKA)
        self.assertTrue(
            is_within_support_hours(
                local_now=local,
                open_time=time(22, 0),
                close_time=time(10, 0),
            )
        )
        local_morning = datetime(2026, 1, 1, 9, 0, tzinfo=DHAKA)
        self.assertTrue(
            is_within_support_hours(
                local_now=local_morning,
                open_time=time(22, 0),
                close_time=time(10, 0),
            )
        )
        local_afternoon = datetime(2026, 1, 1, 15, 0, tzinfo=DHAKA)
        self.assertFalse(
            is_within_support_hours(
                local_now=local_afternoon,
                open_time=time(22, 0),
                close_time=time(10, 0),
            )
        )

    def test_settings_load_returns_defaults(self):
        settings_obj = SupportAutoReplySettings.load()
        self.assertTrue(settings_obj.is_enabled)
        self.assertEqual(settings_obj.delay_minutes, 5)
        self.assertEqual(settings_obj.open_time, time(10, 0))
        self.assertEqual(settings_obj.close_time, time(22, 0))
        self.assertEqual(settings_obj.during_hours_template.body, DEFAULT_DURING_HOURS_TEMPLATE)


@override_settings(
    CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
)
class AutoReplyNotificationTests(TestCase):
    def setUp(self):
        ensure_auto_reply_defaults()
        self.customer = _make_customer('arpush', 'arpush@example.com', '1755555555')
        self.conversation, _ = get_or_create_conversation(self.customer.customer_profile)

    @patch('support.services.notifications.send_to_tokens')
    @patch('support.services.notifications.get_user_device_tokens', return_value=['tok'])
    @patch('support.services.notifications.create_inbox_notification')
    @patch('support.services.notifications.is_customer_present', return_value=False)
    def test_auto_reply_notifies_offline_customer(
        self,
        _present,
        mock_inbox,
        _tokens,
        mock_send,
    ):
        from support.services.notifications import notify_customer_of_admin_reply

        settings_obj = SupportAutoReplySettings.load()
        message = post_auto_reply_message(
            conversation=self.conversation,
            body=settings_obj.during_hours_template.body,
            template_version=settings_obj.during_hours_template,
            broadcast=False,
        )
        notify_customer_of_admin_reply(message.pk)
        mock_inbox.assert_called_once()
        mock_send.assert_called_once()
        self.assertEqual(mock_send.call_args.args[1], 'BeFood Support')
