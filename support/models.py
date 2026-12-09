from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import PublicIdMixin
from support.constants import (
    DEFAULT_AUTO_REPLY_CLOSE_TIME,
    DEFAULT_AUTO_REPLY_DELAY_MINUTES,
    DEFAULT_AUTO_REPLY_ENABLED,
    DEFAULT_AUTO_REPLY_OPEN_TIME,
    MAX_AUTO_REPLY_DELAY_MINUTES,
)


class SupportConversation(PublicIdMixin, models.Model):
    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        CLOSED = 'closed', 'Closed'
        ARCHIVED = 'archived', 'Archived'

    class LastMessageSender(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        ADMIN = 'admin', 'Admin'

    customer = models.OneToOneField(
        'user_management.CustomerProfile',
        on_delete=models.CASCADE,
        related_name='support_conversation',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    last_message = models.CharField(max_length=255, blank=True, default='')
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_message_sender = models.CharField(
        max_length=20,
        choices=LastMessageSender.choices,
        null=True,
        blank=True,
    )
    customer_unread_count = models.PositiveIntegerField(default=0)
    admin_unread_count = models.PositiveIntegerField(default=0)
    last_auto_reply_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text='When the last delayed auto-reply was successfully sent.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = [F('last_message_at').desc(nulls_last=True), F('id').desc()]
        indexes = [
            models.Index(
                F('last_message_at').desc(nulls_last=True),
                F('id').desc(),
                name='support_sup_last_me_nulls_idx',
            ),
            models.Index(fields=['status', '-last_message_at']),
        ]

    def __str__(self):
        return f'SupportConversation({self.public_id}) customer={self.customer_id}'


class SupportMessage(PublicIdMixin, models.Model):
    class SenderType(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        ADMIN = 'admin', 'Admin'
        SYSTEM = 'system', 'System'

    class MessageOrigin(models.TextChoices):
        HUMAN = 'human', 'Human'
        HOURS_AUTO = 'hours_auto', 'Hours auto-reply'
        FAQ = 'faq', 'FAQ reply'

    conversation = models.ForeignKey(
        SupportConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender_type = models.CharField(max_length=20, choices=SenderType.choices, db_index=True)
    sender_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='support_messages',
    )
    body = models.TextField()
    is_read_by_customer = models.BooleanField(default=False)
    is_read_by_admin = models.BooleanField(default=False)
    is_auto_reply = models.BooleanField(
        default=False,
        db_index=True,
        help_text='True when this system message was produced by delayed auto-reply.',
    )
    message_origin = models.CharField(
        max_length=20,
        choices=MessageOrigin.choices,
        default=MessageOrigin.HUMAN,
        db_index=True,
        help_text='Source of the message: human, hours auto-reply, or FAQ selection.',
    )
    faq_question = models.ForeignKey(
        'faqs.FaqQuestion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='support_messages',
    )
    client_request_id = models.CharField(
        max_length=128,
        blank=True,
        default='',
        help_text='Client idempotency key for FAQ selections (customer messages).',
    )
    auto_reply_template_version = models.ForeignKey(
        'support.SupportAutoReplyTemplateVersion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_messages',
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['created_at', 'id']
        indexes = [
            models.Index(fields=['conversation', 'created_at', 'id']),
            models.Index(fields=['conversation', 'is_read_by_admin']),
            models.Index(fields=['conversation', 'is_read_by_customer']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['conversation', 'client_request_id'],
                condition=Q(client_request_id__gt='')
                & Q(sender_type='customer'),
                name='support_msg_customer_client_request_uniq',
            ),
        ]

    def __str__(self):
        return f'SupportMessage({self.public_id}) {self.sender_type}'


class SupportAutoReplyTemplateVersion(models.Model):
    class Slot(models.TextChoices):
        DURING_HOURS = 'during_hours', 'During hours'
        OUTSIDE_HOURS = 'outside_hours', 'Outside hours'

    slot = models.CharField(max_length=32, choices=Slot.choices, db_index=True)
    version = models.PositiveIntegerField()
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['slot', '-version']
        constraints = [
            models.UniqueConstraint(
                fields=['slot', 'version'],
                name='support_autoreply_template_slot_version_uniq',
            ),
        ]

    def __str__(self):
        return f'SupportAutoReplyTemplateVersion({self.slot} v{self.version})'


class SupportAutoReplySettings(models.Model):
    """Singleton Support Auto Reply configuration (pk=1)."""

    is_enabled = models.BooleanField(default=DEFAULT_AUTO_REPLY_ENABLED)
    open_time = models.TimeField(
        default=DEFAULT_AUTO_REPLY_OPEN_TIME,
        help_text='Support opening time (Asia/Dhaka wall-clock).',
    )
    close_time = models.TimeField(
        default=DEFAULT_AUTO_REPLY_CLOSE_TIME,
        help_text='Support closing time (Asia/Dhaka wall-clock).',
    )
    delay_minutes = models.PositiveIntegerField(
        default=DEFAULT_AUTO_REPLY_DELAY_MINUTES,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(MAX_AUTO_REPLY_DELAY_MINUTES),
        ],
        help_text='Minutes to wait after a customer message before auto-reply.',
    )
    during_hours_template = models.ForeignKey(
        SupportAutoReplyTemplateVersion,
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )
    outside_hours_template = models.ForeignKey(
        SupportAutoReplyTemplateVersion,
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Support auto-reply settings'
        verbose_name_plural = 'Support auto-reply settings'

    def __str__(self):
        return (
            f'SupportAutoReplySettings(enabled={self.is_enabled} '
            f'delay={self.delay_minutes}m)'
        )

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls) -> 'SupportAutoReplySettings':
        from support.services.auto_reply_settings import ensure_auto_reply_defaults

        ensure_auto_reply_defaults()
        obj, _ = cls.objects.select_related(
            'during_hours_template',
            'outside_hours_template',
        ).get_or_create(pk=1)
        return obj


class SupportAutoReplyPending(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        CANCELLED = 'cancelled', 'Cancelled'
        SENT = 'sent', 'Sent'
        SKIPPED = 'skipped', 'Skipped'

    conversation = models.ForeignKey(
        SupportConversation,
        on_delete=models.CASCADE,
        related_name='auto_reply_pendings',
    )
    trigger_message = models.ForeignKey(
        SupportMessage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='triggered_auto_reply_pendings',
    )
    scheduled_for = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    claim_token = models.CharField(max_length=64, blank=True, default='')
    sent_message = models.ForeignKey(
        SupportMessage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fulfilling_auto_reply_pendings',
    )
    skip_reason = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['scheduled_for', 'id']
        indexes = [
            models.Index(fields=['status', 'scheduled_for']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['conversation'],
                condition=Q(status='pending'),
                name='support_unique_pending_auto_reply_per_conversation',
            ),
        ]

    def __str__(self):
        return (
            f'SupportAutoReplyPending(conversation={self.conversation_id} '
            f'status={self.status})'
        )
