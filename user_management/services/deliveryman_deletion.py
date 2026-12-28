"""Self-service deletion of a Delivery Man account."""
import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction
from rest_framework.authtoken.models import Token

from ..models import RiderProfile, UserActivityLog
from .deliveryman_auth import DELIVERY_MAN_GROUP

logger = logging.getLogger(__name__)

DELETED_REASON = 'Account deleted by the delivery man.'


def _has_other_role(user):
    return (
        user.is_staff
        or user.is_superuser
        or any(hasattr(user, name) for name in ('customer_profile', 'admin_profile', 'staff_profile'))
    )


@transaction.atomic
def delete_deliveryman_account(profile):
    """
    Erase the rider's personal data and end access.

    The profile row stays without personal data because delivery history points to it.
    A user who is also a customer or admin keeps that account.
    """
    from delivery_zones.models import DeliveryZone

    profile = RiderProfile.objects.select_for_update().get(pk=profile.pk)
    user = User.objects.select_for_update().get(pk=profile.user_id)
    zones = list(DeliveryZone.objects.filter(assigned_delivery_man=profile).values_list('name', flat=True))
    DeliveryZone.objects.filter(assigned_delivery_man=profile).update(assigned_delivery_man=None)

    profile.riderlocation_set.all().delete()
    profile.phone = None
    profile.address = ''
    profile.vehicle_type = ''
    profile.license_number = ''
    profile.current_latitude = None
    profile.current_longitude = None
    profile.admin_notes = ''
    profile.is_available = False
    profile.is_email_verified = False
    profile.email_verified_at = None
    profile.is_verified = False
    profile.verified_at = None
    profile.approval_status = RiderProfile.ApprovalStatus.REJECTED
    profile.rejection_reason = DELETED_REASON
    profile.save()

    Token.objects.filter(user=user).delete()
    user.groups.remove(*user.groups.filter(name=DELIVERY_MAN_GROUP))
    if not _has_other_role(user):
        UserActivityLog.objects.filter(user=user).delete()
        user.device_tokens.all().delete()
        user.username = f'deleted-rider-{profile.public_id}'
        user.email = f'{user.username}@deleted.invalid'
        user.first_name = 'Deleted'
        user.last_name = 'rider'
        user.is_active = False
        user.set_unusable_password()
        user.save()

    transaction.on_commit(lambda: _notify_admins(profile.public_id, zones))


def _notify_admins(public_id, zones):
    """Tell admins, because an open delivery zone needs a new rider."""
    from wallet.services.funding_notifications import resolve_funding_admin_emails

    try:
        recipients = resolve_funding_admin_emails()
        if not recipients:
            logger.warning('No admin recipients for delivery man deletion %s.', public_id)
            return
        zone_text = ', '.join(zones) or 'none'
        send_mail(
            '[Befood] A delivery man deleted their account',
            f'Delivery man {public_id} deleted their account.\n'
            f'Zones that now need a delivery man: {zone_text}\n',
            settings.DEFAULT_FROM_EMAIL,
            recipients,
        )
    except Exception:
        logger.exception('Could not notify admins about delivery man deletion %s.', public_id)
