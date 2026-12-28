from django.conf import settings
from django.db import models

from core.models import PublicIdMixin
from user_management.models import CustomerProfile, TimeStampedModel


class Platform(models.TextChoices):
    MOBILE_APP = 'mobile_app', 'Mobile App'
    WEB_APP = 'web_app', 'Web App'
    ANDROID = 'android', 'Android'
    IOS = 'ios', 'iOS'
    WEB = 'web', 'Web'
    UNKNOWN = 'unknown', 'Unknown'


class RegistrationSource(models.TextChoices):
    MOBILE_APP = 'mobile_app', 'Mobile App'
    WEB_APP = 'web_app', 'Web App'
    UNKNOWN = 'unknown', 'Unknown'


class EventSource(models.TextChoices):
    CLIENT = 'client', 'Client'
    SERVER = 'server', 'Server'


class InstallationStatus(models.TextChoices):
    ACTIVE = 'active', 'Active'
    INACTIVE = 'inactive', 'Inactive'
    POSSIBLY_UNINSTALLED = 'possibly_uninstalled', 'Possibly Uninstalled'
    CONFIRMED_REMOVAL = 'confirmed_removal', 'Confirmed Removal'
    UNKNOWN = 'unknown', 'Unknown'


class RemovalSignalSource(models.TextChoices):
    FCM_INVALID = 'fcm_invalid', 'FCM Invalid/Unregistered'
    CLIENT_REPORTED = 'client_reported', 'Client Reported'
    PLATFORM_REMOVAL = 'platform_removal', 'Platform Removal Event'
    OTHER = 'other', 'Other'


class UserRegistrationAttribution(PublicIdMixin, TimeStampedModel):
    """
    Write-once registration attribution for a customer.

    registration_source must not change after the first non-unknown value is set.
    """

    customer = models.OneToOneField(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='registration_attribution',
    )
    registration_source = models.CharField(
        max_length=32,
        choices=RegistrationSource.choices,
        default=RegistrationSource.UNKNOWN,
        db_index=True,
    )
    registered_at = models.DateTimeField(db_index=True)
    referral_source = models.CharField(max_length=128, blank=True, default='')
    utm_source = models.CharField(max_length=128, blank=True, default='')
    utm_medium = models.CharField(max_length=128, blank=True, default='')
    utm_campaign = models.CharField(max_length=128, blank=True, default='')
    utm_term = models.CharField(max_length=128, blank=True, default='')
    utm_content = models.CharField(max_length=128, blank=True, default='')
    first_installation_id = models.UUIDField(null=True, blank=True)
    first_device_os = models.CharField(max_length=64, blank=True, default='')
    first_app_version = models.CharField(max_length=64, blank=True, default='')
    first_browser = models.CharField(max_length=128, blank=True, default='')
    acquisition_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-registered_at']
        indexes = [
            models.Index(fields=['registration_source', 'registered_at']),
        ]

    def __str__(self):
        return f'{self.customer_id}:{self.registration_source}'

    def save(self, *args, **kwargs):
        if self.pk:
            previous = (
                UserRegistrationAttribution.objects.filter(pk=self.pk)
                .values_list('registration_source', flat=True)
                .first()
            )
            if (
                previous
                and previous != RegistrationSource.UNKNOWN
                and self.registration_source != previous
            ):
                raise ValueError(
                    'registration_source is immutable once set to a known value'
                )
        super().save(*args, **kwargs)


class UserDeviceInstallation(PublicIdMixin, TimeStampedModel):
    """Analytics installation identity, separate from FCM DeviceToken."""

    installation_id = models.UUIDField(unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_installations',
    )
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_installations',
    )
    anonymous_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    platform = models.CharField(
        max_length=32,
        choices=Platform.choices,
        default=Platform.UNKNOWN,
        db_index=True,
    )
    device_type = models.CharField(max_length=64, blank=True, default='')
    os_name = models.CharField(max_length=64, blank=True, default='')
    os_version = models.CharField(max_length=64, blank=True, default='')
    app_version = models.CharField(max_length=64, blank=True, default='')
    browser = models.CharField(max_length=128, blank=True, default='')
    status = models.CharField(
        max_length=32,
        choices=InstallationStatus.choices,
        default=InstallationStatus.UNKNOWN,
        db_index=True,
    )
    first_seen_at = models.DateTimeField(db_index=True)
    last_seen_at = models.DateTimeField(db_index=True)
    last_meaningful_at = models.DateTimeField(null=True, blank=True, db_index=True)
    removal_detected_at = models.DateTimeField(null=True, blank=True)
    removal_signal_source = models.CharField(
        max_length=32,
        choices=RemovalSignalSource.choices,
        blank=True,
        default='',
    )
    confirmed_removal_at = models.DateTimeField(null=True, blank=True)
    device_token = models.ForeignKey(
        'user_management.DeviceToken',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_installations',
    )
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-last_seen_at']
        indexes = [
            models.Index(fields=['customer', 'status']),
            models.Index(fields=['user', '-last_seen_at']),
            models.Index(fields=['status', '-last_seen_at']),
        ]

    def __str__(self):
        return f'{self.installation_id} ({self.status})'


class AnalyticsSession(PublicIdMixin, TimeStampedModel):
    """Product analytics session (distinct from AuthSession)."""

    session_key = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_sessions',
    )
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_sessions',
    )
    anonymous_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    installation = models.ForeignKey(
        UserDeviceInstallation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sessions',
    )
    platform = models.CharField(
        max_length=32,
        choices=Platform.choices,
        default=Platform.UNKNOWN,
        db_index=True,
    )
    started_at = models.DateTimeField(db_index=True)
    last_activity_at = models.DateTimeField(db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    is_open = models.BooleanField(default=True, db_index=True)
    event_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['customer', '-started_at']),
            models.Index(fields=['anonymous_id', 'is_open']),
            models.Index(fields=['user', 'is_open', '-last_activity_at']),
        ]

    def __str__(self):
        return self.session_key


class UserActivityEvent(PublicIdMixin, models.Model):
    """Immutable product analytics event row."""

    event_id = models.UUIDField(unique=True, db_index=True)
    event_name = models.CharField(max_length=128, db_index=True)
    event_source = models.CharField(
        max_length=16,
        choices=EventSource.choices,
        default=EventSource.CLIENT,
        db_index=True,
    )
    business_key = models.CharField(max_length=255, blank=True, default='', db_index=True)
    payload_fingerprint = models.CharField(max_length=64)
    platform = models.CharField(
        max_length=32,
        choices=Platform.choices,
        default=Platform.UNKNOWN,
        db_index=True,
    )
    occurred_at = models.DateTimeField(db_index=True)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_events',
    )
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_events',
    )
    anonymous_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    installation = models.ForeignKey(
        UserDeviceInstallation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='events',
    )
    session = models.ForeignKey(
        AnalyticsSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='events',
    )
    counts_as_active = models.BooleanField(default=False, db_index=True)
    properties = models.JSONField(default=dict, blank=True)
    app_version = models.CharField(max_length=64, blank=True, default='')
    os_name = models.CharField(max_length=64, blank=True, default='')
    device_type = models.CharField(max_length=64, blank=True, default='')
    # Optional attempt/correlation id for subscription/recharge funnels.
    flow_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    # Client environment so admin reports can exclude development noise.
    environment = models.CharField(max_length=32, blank=True, default='', db_index=True)

    class Meta:
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['customer', '-occurred_at']),
            models.Index(fields=['user', '-occurred_at']),
            models.Index(fields=['event_name', '-occurred_at']),
            models.Index(fields=['counts_as_active', '-occurred_at']),
            models.Index(fields=['anonymous_id', '-occurred_at']),
            models.Index(fields=['flow_id', '-occurred_at']),
            models.Index(fields=['environment', '-occurred_at']),
            models.Index(fields=['session', '-occurred_at']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['business_key'],
                condition=~models.Q(business_key=''),
                name='uniq_analytics_event_business_key',
            ),
        ]

    def __str__(self):
        return f'{self.event_name}:{self.event_id}'


class AnonymousIdentityLink(PublicIdMixin, TimeStampedModel):
    """Maps anonymous_id to a customer after login without creating a new account."""

    anonymous_id = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='analytics_anonymous_links',
    )
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name='analytics_anonymous_links',
    )
    linked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-linked_at']

    def __str__(self):
        return f'{self.anonymous_id} → {self.customer_id}'


class DailyEngagementAggregate(models.Model):
    """Precomputed daily engagement KPIs (Asia/Dhaka calendar day)."""

    date = models.DateField(unique=True, db_index=True)
    dau = models.PositiveIntegerField(default=0)
    new_active_users = models.PositiveIntegerField(default=0)
    returning_active_users = models.PositiveIntegerField(default=0)
    sessions = models.PositiveIntegerField(default=0)
    avg_session_seconds = models.FloatField(default=0.0)
    registrations_mobile = models.PositiveIntegerField(default=0)
    registrations_web = models.PositiveIntegerField(default=0)
    registrations_unknown = models.PositiveIntegerField(default=0)
    active_installations = models.PositiveIntegerField(default=0)
    inactive_installations = models.PositiveIntegerField(default=0)
    possibly_uninstalled = models.PositiveIntegerField(default=0)
    confirmed_removals = models.PositiveIntegerField(default=0)
    feature_counts = models.JSONField(default=dict, blank=True)
    funnel_counts = models.JSONField(default=dict, blank=True)
    platform_counts = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']

    def __str__(self):
        return f'Daily engagement {self.date}'


class RetentionCohortAggregate(models.Model):
    """Retention by registration cohort date (Asia/Dhaka)."""

    cohort_date = models.DateField(db_index=True)
    registration_source = models.CharField(
        max_length=32,
        choices=RegistrationSource.choices,
        default=RegistrationSource.UNKNOWN,
        db_index=True,
    )
    cohort_size = models.PositiveIntegerField(default=0)
    day_1 = models.PositiveIntegerField(default=0)
    day_7 = models.PositiveIntegerField(default=0)
    day_30 = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-cohort_date']
        constraints = [
            models.UniqueConstraint(
                fields=['cohort_date', 'registration_source'],
                name='uniq_retention_cohort_source',
            ),
        ]

    def __str__(self):
        return f'Cohort {self.cohort_date}/{self.registration_source}'
