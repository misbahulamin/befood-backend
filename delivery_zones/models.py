from django.core.validators import MinValueValidator
from django.db import models

from core.models import PublicIdMixin
from user_management.models import TimeStampedModel


class DeliveryZone(PublicIdMixin, TimeStampedModel):
    """Operational delivery zone for manual neighborhood grouping (not GPS ServiceArea)."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'

    name = models.CharField(max_length=255)
    code = models.SlugField(max_length=64, unique=True)
    priority = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Lower number = higher planning priority.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    assigned_delivery_man = models.ForeignKey(
        'user_management.RiderProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_delivery_zones',
        help_text='Primary Delivery Man for this zone (phase 1: one zone per rider).',
    )
    # Future GPS / map hooks (unused in phase 1).
    centroid_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    centroid_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    boundary_geojson = models.JSONField(null=True, blank=True)
    external_map_place_id = models.CharField(max_length=255, blank=True, default='')
    geo_metadata = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ['priority', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['priority'],
                condition=models.Q(status='active'),
                name='uniq_active_delivery_zone_priority',
            ),
            models.UniqueConstraint(
                fields=['assigned_delivery_man'],
                condition=models.Q(assigned_delivery_man__isnull=False),
                name='uniq_delivery_zone_assigned_rider',
            ),
        ]
        indexes = [
            models.Index(fields=['status', 'priority']),
        ]

    def __str__(self):
        return f'{self.name} (P{self.priority})'


class DeliveryLocation(PublicIdMixin, TimeStampedModel):
    """Named neighborhood/location inside a DeliveryZone (e.g. Chawkbazar)."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'

    name = models.CharField(max_length=255)
    zone = models.ForeignKey(
        DeliveryZone,
        on_delete=models.PROTECT,
        related_name='locations',
    )
    priority = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Lower number = closer / deliver first within the zone.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    # Future GPS / map hooks (unused in phase 1).
    centroid_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    centroid_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    boundary_geojson = models.JSONField(null=True, blank=True)
    external_map_place_id = models.CharField(max_length=255, blank=True, default='')
    geo_metadata = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ['zone__priority', 'priority', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['zone', 'priority'],
                condition=models.Q(status='active'),
                name='uniq_active_delivery_location_priority_per_zone',
            ),
        ]
        indexes = [
            models.Index(fields=['zone', 'status', 'priority']),
            models.Index(fields=['status', 'name']),
        ]

    def __str__(self):
        return f'{self.name} @ {self.zone.name} (P{self.priority})'


class DeliverySubLocation(PublicIdMixin, TimeStampedModel):
    """Named delivery stop inside a DeliveryLocation (e.g. Gate A under Chawkbazar)."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        INACTIVE = 'inactive', 'Inactive'

    name = models.CharField(max_length=255)
    location = models.ForeignKey(
        DeliveryLocation,
        on_delete=models.PROTECT,
        related_name='sub_locations',
    )
    priority = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Lower number = deliver first within the location.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    is_default = models.BooleanField(
        default=False,
        help_text='Designated default stop for legacy location-only assignment mapping.',
    )
    # Future GPS / map hooks (unused in this change).
    centroid_latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    centroid_longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    boundary_geojson = models.JSONField(null=True, blank=True)
    external_map_place_id = models.CharField(max_length=255, blank=True, default='')
    geo_metadata = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ['location__zone__priority', 'location__priority', 'priority', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['location', 'priority'],
                condition=models.Q(status='active'),
                name='uniq_active_delivery_sub_location_priority_per_location',
            ),
            models.UniqueConstraint(
                fields=['location'],
                condition=models.Q(is_default=True),
                name='uniq_default_delivery_sub_location_per_location',
            ),
        ]
        indexes = [
            models.Index(fields=['location', 'status', 'priority']),
            models.Index(fields=['status', 'name']),
        ]

    def __str__(self):
        return f'{self.name} @ {self.location.name} (P{self.priority})'


class UnassignedDeliveryDigestRun(models.Model):
    """Ledger for one unassigned-delivery digest send per service date + meal period."""

    class MealPeriod(models.TextChoices):
        LUNCH = 'lunch', 'Lunch'
        DINNER = 'dinner', 'Dinner'

    class Status(models.TextChoices):
        RUNNING = 'running', 'Running'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    service_date = models.DateField(
        help_text='Business service date (meal-off timezone) this digest covers.',
    )
    meal_period = models.CharField(
        max_length=10,
        choices=MealPeriod.choices,
        help_text='lunch or dinner period for this digest pass.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RUNNING,
        db_index=True,
    )
    candidate_count = models.PositiveIntegerField(default=0)
    email_sent = models.BooleanField(default=False)
    error_text = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-service_date', 'meal_period']
        verbose_name = 'Unassigned delivery digest run'
        verbose_name_plural = 'Unassigned delivery digest runs'
        constraints = [
            models.UniqueConstraint(
                fields=['service_date', 'meal_period'],
                name='unique_unassigned_digest_run_date_period',
            ),
        ]

    def __str__(self):
        return (
            f'UnassignedDeliveryDigestRun {self.service_date} {self.meal_period} '
            f'status={self.status}'
        )
