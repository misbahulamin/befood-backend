from django.contrib import admin

from analytics.models import (
    AnalyticsSession,
    AnonymousIdentityLink,
    DailyEngagementAggregate,
    RetentionCohortAggregate,
    UserActivityEvent,
    UserDeviceInstallation,
    UserRegistrationAttribution,
)


@admin.register(UserRegistrationAttribution)
class UserRegistrationAttributionAdmin(admin.ModelAdmin):
    list_display = ('customer', 'registration_source', 'registered_at', 'utm_source')
    list_filter = ('registration_source',)
    search_fields = ('customer__user__email', 'utm_campaign', 'referral_source')
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(UserDeviceInstallation)
class UserDeviceInstallationAdmin(admin.ModelAdmin):
    list_display = (
        'installation_id',
        'customer',
        'platform',
        'status',
        'last_seen_at',
        'app_version',
    )
    list_filter = ('platform', 'status')
    search_fields = ('installation_id', 'anonymous_id', 'customer__user__email')
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(AnalyticsSession)
class AnalyticsSessionAdmin(admin.ModelAdmin):
    list_display = (
        'session_key',
        'customer',
        'platform',
        'started_at',
        'last_activity_at',
        'is_open',
    )
    list_filter = ('platform', 'is_open')
    search_fields = ('session_key', 'anonymous_id', 'customer__user__email')
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(UserActivityEvent)
class UserActivityEventAdmin(admin.ModelAdmin):
    list_display = (
        'event_name',
        'event_id',
        'platform',
        'event_source',
        'occurred_at',
        'counts_as_active',
    )
    list_filter = ('event_source', 'platform', 'counts_as_active', 'event_name')
    search_fields = ('event_id', 'event_name', 'business_key', 'anonymous_id')
    readonly_fields = ('public_id', 'received_at')


@admin.register(AnonymousIdentityLink)
class AnonymousIdentityLinkAdmin(admin.ModelAdmin):
    list_display = ('anonymous_id', 'customer', 'linked_at')
    search_fields = ('anonymous_id', 'customer__user__email')
    readonly_fields = ('public_id', 'created_at', 'updated_at', 'linked_at')


@admin.register(DailyEngagementAggregate)
class DailyEngagementAggregateAdmin(admin.ModelAdmin):
    list_display = ('date', 'dau', 'sessions', 'registrations_mobile', 'registrations_web')
    ordering = ('-date',)


@admin.register(RetentionCohortAggregate)
class RetentionCohortAggregateAdmin(admin.ModelAdmin):
    list_display = (
        'cohort_date',
        'registration_source',
        'cohort_size',
        'day_1',
        'day_7',
        'day_30',
    )
    list_filter = ('registration_source',)
