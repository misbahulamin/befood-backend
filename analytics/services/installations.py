"""Device installation upsert and lifecycle transitions."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from analytics.models import (
    InstallationStatus,
    Platform,
    RemovalSignalSource,
    UserDeviceInstallation,
)

logger = logging.getLogger(__name__)


def _inactive_threshold() -> timedelta:
    days = int(getattr(settings, 'ANALYTICS_INSTALLATION_INACTIVE_DAYS', 30))
    return timedelta(days=max(1, days))


def upsert_installation(
    *,
    installation_id: uuid.UUID | str,
    occurred_at=None,
    user=None,
    customer=None,
    anonymous_id: str = '',
    platform: str = Platform.UNKNOWN,
    device_type: str = '',
    os_name: str = '',
    os_version: str = '',
    app_version: str = '',
    browser: str = '',
    counts_as_active: bool = False,
    device_token=None,
) -> UserDeviceInstallation:
    now = occurred_at or timezone.now()
    install_uuid = uuid.UUID(str(installation_id))
    anonymous_id = (anonymous_id or '')[:64]

    with transaction.atomic():
        installation = (
            UserDeviceInstallation.objects.select_for_update()
            .filter(installation_id=install_uuid)
            .first()
        )
        if installation is None:
            status = (
                InstallationStatus.ACTIVE
                if counts_as_active
                else InstallationStatus.UNKNOWN
            )
            installation = UserDeviceInstallation.objects.create(
                installation_id=install_uuid,
                user=user,
                customer=customer,
                anonymous_id=anonymous_id,
                platform=platform or Platform.UNKNOWN,
                device_type=(device_type or '')[:64],
                os_name=(os_name or '')[:64],
                os_version=(os_version or '')[:64],
                app_version=(app_version or '')[:64],
                browser=(browser or '')[:128],
                status=status,
                first_seen_at=now,
                last_seen_at=now,
                last_meaningful_at=now if counts_as_active else None,
                device_token=device_token,
            )
            return installation

        update_fields = ['last_seen_at', 'updated_at']
        if now > installation.last_seen_at:
            installation.last_seen_at = now
        if user is not None and installation.user_id is None:
            installation.user = user
            update_fields.append('user')
        if customer is not None and installation.customer_id is None:
            installation.customer = customer
            update_fields.append('customer')
        if anonymous_id and not installation.anonymous_id:
            installation.anonymous_id = anonymous_id
            update_fields.append('anonymous_id')
        if platform and platform != Platform.UNKNOWN:
            installation.platform = platform
            update_fields.append('platform')
        for attr, value, max_len in (
            ('device_type', device_type, 64),
            ('os_name', os_name, 64),
            ('os_version', os_version, 64),
            ('app_version', app_version, 64),
            ('browser', browser, 128),
        ):
            if value:
                setattr(installation, attr, value[:max_len])
                update_fields.append(attr)
        if device_token is not None:
            installation.device_token = device_token
            update_fields.append('device_token')

        if counts_as_active:
            installation.last_meaningful_at = now
            update_fields.append('last_meaningful_at')
            if installation.status != InstallationStatus.CONFIRMED_REMOVAL:
                installation.status = InstallationStatus.ACTIVE
                update_fields.append('status')
                if installation.removal_signal_source:
                    installation.removal_signal_source = ''
                    installation.removal_detected_at = None
                    update_fields.extend(['removal_signal_source', 'removal_detected_at'])

        installation.save(update_fields=list(dict.fromkeys(update_fields)))
        return installation


def mark_inactive_if_stale(installation: UserDeviceInstallation, *, now=None) -> UserDeviceInstallation:
    now = now or timezone.now()
    reference = installation.last_meaningful_at or installation.last_seen_at
    if installation.status not in (
        InstallationStatus.ACTIVE,
        InstallationStatus.UNKNOWN,
    ):
        return installation
    if reference and (now - reference) >= _inactive_threshold():
        installation.status = InstallationStatus.INACTIVE
        installation.save(update_fields=['status', 'updated_at'])
    return installation


def mark_possibly_uninstalled_from_fcm(
    *,
    installation_id: uuid.UUID | str | None = None,
    device_token=None,
    detected_at=None,
) -> UserDeviceInstallation | None:
    """
    Weak uninstall signal from FCM invalid/unregistered.

    Never sets confirmed_removal by itself.
    """
    detected_at = detected_at or timezone.now()
    installation = None
    if installation_id:
        installation = UserDeviceInstallation.objects.filter(
            installation_id=uuid.UUID(str(installation_id))
        ).first()
    elif device_token is not None:
        installation = (
            UserDeviceInstallation.objects.filter(device_token=device_token)
            .order_by('-last_seen_at')
            .first()
        )
    if installation is None:
        return None
    if installation.status == InstallationStatus.CONFIRMED_REMOVAL:
        return installation
    installation.status = InstallationStatus.POSSIBLY_UNINSTALLED
    installation.removal_detected_at = detected_at
    installation.removal_signal_source = RemovalSignalSource.FCM_INVALID
    installation.save(
        update_fields=[
            'status',
            'removal_detected_at',
            'removal_signal_source',
            'updated_at',
        ]
    )
    return installation


def mark_confirmed_removal(
    installation: UserDeviceInstallation,
    *,
    signal_source: str = RemovalSignalSource.PLATFORM_REMOVAL,
    detected_at=None,
) -> UserDeviceInstallation:
    """Reliable platform removal only — never call from FCM-invalid alone."""
    detected_at = detected_at or timezone.now()
    if installation.confirmed_removal_at is None:
        installation.confirmed_removal_at = detected_at
    installation.status = InstallationStatus.CONFIRMED_REMOVAL
    installation.removal_detected_at = detected_at
    installation.removal_signal_source = signal_source
    installation.save(
        update_fields=[
            'status',
            'confirmed_removal_at',
            'removal_detected_at',
            'removal_signal_source',
            'updated_at',
        ]
    )
    return installation
