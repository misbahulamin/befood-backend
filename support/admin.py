from django.contrib import admin

from support.models import (
    SupportAutoReplyPending,
    SupportAutoReplySettings,
    SupportAutoReplyTemplateVersion,
    SupportConversation,
    SupportMessage,
)


class SupportMessageInline(admin.TabularInline):
    model = SupportMessage
    extra = 0
    can_delete = False
    fields = (
        'public_id',
        'sender_type',
        'sender_user',
        'body',
        'is_auto_reply',
        'message_origin',
        'is_read_by_customer',
        'is_read_by_admin',
        'created_at',
    )
    readonly_fields = fields
    ordering = ('created_at',)

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SupportConversation)
class SupportConversationAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'customer',
        'status',
        'last_message_at',
        'last_message_sender',
        'customer_unread_count',
        'admin_unread_count',
        'last_auto_reply_at',
        'updated_at',
    )
    list_filter = ('status', 'last_message_sender')
    search_fields = (
        'public_id',
        'customer__user__email',
        'customer__user__username',
        'customer__phone',
        'last_message',
    )
    readonly_fields = (
        'public_id',
        'customer',
        'last_message',
        'last_message_at',
        'last_message_sender',
        'customer_unread_count',
        'admin_unread_count',
        'last_auto_reply_at',
        'created_at',
        'updated_at',
    )
    inlines = [SupportMessageInline]


@admin.register(SupportMessage)
class SupportMessageAdmin(admin.ModelAdmin):
    list_display = (
        'public_id',
        'conversation',
        'sender_type',
        'message_origin',
        'is_auto_reply',
        'sender_user',
        'is_read_by_customer',
        'is_read_by_admin',
        'created_at',
    )
    list_filter = (
        'sender_type',
        'message_origin',
        'is_auto_reply',
        'is_read_by_customer',
        'is_read_by_admin',
    )
    search_fields = ('public_id', 'body', 'conversation__public_id', 'client_request_id')
    readonly_fields = (
        'public_id',
        'conversation',
        'sender_type',
        'sender_user',
        'body',
        'is_auto_reply',
        'message_origin',
        'faq_question',
        'client_request_id',
        'auto_reply_template_version',
        'is_read_by_customer',
        'is_read_by_admin',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupportAutoReplyTemplateVersion)
class SupportAutoReplyTemplateVersionAdmin(admin.ModelAdmin):
    list_display = ('slot', 'version', 'created_at')
    list_filter = ('slot',)
    search_fields = ('body',)
    readonly_fields = ('slot', 'version', 'body', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupportAutoReplySettings)
class SupportAutoReplySettingsAdmin(admin.ModelAdmin):
    list_display = (
        'is_enabled',
        'open_time',
        'close_time',
        'delay_minutes',
        'during_hours_template',
        'outside_hours_template',
        'updated_at',
    )
    readonly_fields = (
        'is_enabled',
        'open_time',
        'close_time',
        'delay_minutes',
        'during_hours_template',
        'outside_hours_template',
        'updated_at',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupportAutoReplyPending)
class SupportAutoReplyPendingAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'conversation',
        'status',
        'scheduled_for',
        'claimed_at',
        'skip_reason',
        'created_at',
    )
    list_filter = ('status',)
    search_fields = ('conversation__public_id', 'claim_token', 'skip_reason')
    readonly_fields = (
        'conversation',
        'trigger_message',
        'scheduled_for',
        'status',
        'claimed_at',
        'claim_token',
        'sent_message',
        'skip_reason',
        'created_at',
        'updated_at',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
