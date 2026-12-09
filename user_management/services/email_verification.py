import logging
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode
from django.utils import timezone
from rest_framework import status

from .auth_session import is_phone_verification_required
from .auth_otp import (
    AuthOTPError,
    EMAIL_SEND_FAILED_MESSAGE,
    EmailSendError,
    IssueStatus,
    OTP_COOLDOWN_MESSAGE,
    OTP_RATE_LIMITED_MESSAGE,
    PURPOSE_EMAIL_VERIFICATION,
    consume_otp,
    issue_otp,
)
from .email_branding import build_activation_frontend_link, build_brand_email_context
from .identity_normalization import normalize_email
from .pending_registration import (
    EMAIL_ALREADY_VERIFIED_MESSAGE,
    EMAIL_OTP_INVALID_MESSAGE,
    EMAIL_VERIFIED_SUCCESS_MESSAGE,
    email_owned_by_verified_customer,
    get_active_pending,
    resend_pending_verification,
    send_pending_activation_email,
    verify_pending_email_with_link,
    verify_pending_email_with_otp,
)

logger = logging.getLogger(__name__)


def _email_verify_success_payload(message: str, profile=None, *, referral_outcome=None) -> dict:
    """Additive verify success body; keeps existing ``message`` contract."""
    phone_required = True if profile is None else is_phone_verification_required(profile)
    payload = {
        'message': message,
        'email_verified': True,
        'phone_verification_required': phone_required,
    }
    if referral_outcome:
        payload['referral_attributed'] = referral_outcome.get('referral_attributed')
        payload['referral_status_reason'] = referral_outcome.get('referral_status_reason')
    return payload


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return f'{user.pk}{user.password}{user.last_login}{timestamp}{user.is_active}'


token_generator = EmailVerificationTokenGenerator()
TOKEN_EXPIRY_SECONDS = 24 * 60 * 60
DjangoEpoch = datetime(2001, 1, 1, tzinfo=dt_timezone.utc)


def generate_uid(user):
    return urlsafe_base64_encode(force_bytes(user.pk))


def generate_token(user):
    return token_generator.make_token(user)


def build_activation_link(request, user):
    """Build SPA activation URL from FRONTEND_URL (request host is ignored)."""
    uidb64 = generate_uid(user)
    token = generate_token(user)
    return build_activation_frontend_link(uidb64, token), uidb64, token


def send_activation_email(request, user, *, force_new_otp: bool = False):
    """
    Send branded activation email with link + OTP when a new OTP is issued.

    Legacy path for existing inactive unverified User rows.
    Returns IssueStatus (issued / reused / rate_limited). When reused or
    rate_limited, no email is sent (cooldown / hourly protection).
    """
    issue = issue_otp(user, PURPOSE_EMAIL_VERIFICATION, force_new=force_new_otp)
    if issue.status != IssueStatus.ISSUED:
        return issue.status

    activation_link, _, _ = build_activation_link(request, user)
    context = build_brand_email_context(
        user,
        extra={
            'activation_link': activation_link,
            'otp_code': issue.plaintext_otp,
            'otp_ttl_minutes': int(getattr(settings, 'AUTH_OTP_TTL_SECONDS', 600)) // 60,
        },
    )
    # Never put plaintext OTP into logs; keep it only in the email body.
    subject = render_to_string('emails/customer_activation_subject.txt', context).strip()
    text_body = render_to_string('emails/customer_activation_email.txt', context)
    html_body = render_to_string('emails/customer_activation_email.html', context)
    email = EmailMultiAlternatives(subject, text_body, settings.DEFAULT_FROM_EMAIL, [user.email])
    email.attach_alternative(html_body, 'text/html')
    try:
        email.send(fail_silently=False)
    except Exception:
        logger.exception(
            'Failed to send verification email to %s (otp redacted)',
            user.email,
        )
        raise EmailSendError(EMAIL_SEND_FAILED_MESSAGE) from None
    return issue.status


def get_user_from_uid(uidb64):
    try:
        raw = force_str(urlsafe_base64_decode(uidb64))
    except (TypeError, ValueError, OverflowError):
        return None
    if raw.startswith('pending:'):
        return None
    try:
        return User.objects.get(pk=raw)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None


def token_is_expired(token):
    try:
        ts_b36 = token.split('-')[0]
        ts = base36_to_int(ts_b36)
    except Exception:
        return True
    return timezone.now() > (DjangoEpoch + timedelta(seconds=ts + TOKEN_EXPIRY_SECONDS))


def verify_token(user, token):
    return user is not None and not token_is_expired(token) and token_generator.check_token(user, token)


def mark_email_verified(profile):
    profile.is_email_verified = True
    profile.email_verified_at = timezone.now()
    profile.user.is_active = True
    profile.user.save(update_fields=['is_active'])
    profile.save(update_fields=['is_email_verified', 'email_verified_at', 'updated_at'])


def verify_email_with_otp(email: str, otp: str) -> dict:
    """
    Verify customer email using OTP.

    Prefers pending registration (no User yet). Falls back to legacy
    inactive unverified User + CustomerAuthOTP rows.

    Returns an additive success payload including ``phone_verification_required``.
    """
    normalized = normalize_email(email)

    if email_owned_by_verified_customer(normalized):
        user = User.objects.filter(email__iexact=normalized).select_related('customer_profile').first()
        profile = getattr(user, 'customer_profile', None) if user else None
        return _email_verify_success_payload(EMAIL_ALREADY_VERIFIED_MESSAGE, profile)

    pending = get_active_pending(normalized)
    if pending is not None:
        user = verify_pending_email_with_otp(normalized, otp)
        return _email_verify_success_payload(
            EMAIL_VERIFIED_SUCCESS_MESSAGE,
            getattr(user, 'customer_profile', None),
            referral_outcome=getattr(user, '_referral_outcome', None),
        )

    user = User.objects.filter(email__iexact=normalized).first()
    if not user or not hasattr(user, 'customer_profile'):
        raise AuthOTPError(EMAIL_OTP_INVALID_MESSAGE)

    profile = user.customer_profile
    if profile.is_email_verified:
        return _email_verify_success_payload(EMAIL_ALREADY_VERIFIED_MESSAGE, profile)

    try:
        consume_otp(user, PURPOSE_EMAIL_VERIFICATION, otp)
    except AuthOTPError as exc:
        if exc.message == 'OTP expired.':
            raise
        raise AuthOTPError(EMAIL_OTP_INVALID_MESSAGE) from exc

    mark_email_verified(profile)
    profile.refresh_from_db()
    return _email_verify_success_payload(EMAIL_VERIFIED_SUCCESS_MESSAGE, profile)


def verify_email_link(uidb64: str, token: str) -> tuple[dict, int]:
    """
    Dual-path link verification: pending registration first, then legacy User.

    Returns (response_body, http_status).
    """
    message, status_code, user = verify_pending_email_with_link(uidb64, token)
    if status_code == 200:
        profile = getattr(user, 'customer_profile', None) if user else None
        if profile is None and message == EMAIL_ALREADY_VERIFIED_MESSAGE:
            # Pending path deleted after conflict with existing verified email.
            return _email_verify_success_payload(message, None), 200
        return (
            _email_verify_success_payload(
                message,
                profile,
                referral_outcome=getattr(user, '_referral_outcome', None) if user else None,
            ),
            200,
        )
    if message == '' and status_code == 400:
        # Not a valid pending link — try legacy user path.
        pass
    elif status_code == 400:
        return {'detail': 'Invalid or expired verification link.'}, 400

    user = get_user_from_uid(uidb64)
    if not user:
        return {'detail': 'Invalid or expired verification link.'}, 400
    if hasattr(user, 'customer_profile') and user.customer_profile.is_email_verified:
        return _email_verify_success_payload('Email is already verified.', user.customer_profile), 200
    if not verify_token(user, token):
        return {'detail': 'Invalid or expired verification link.'}, 400
    mark_email_verified(user.customer_profile)
    user.customer_profile.refresh_from_db()
    return _email_verify_success_payload(EMAIL_VERIFIED_SUCCESS_MESSAGE, user.customer_profile), 200


def _issue_status_to_resend_response(issue_status: IssueStatus) -> tuple[dict, int]:
    """Map OTP issue status to honest HTTP payload (align with phone OTP)."""
    if issue_status == IssueStatus.REUSED:
        return (
            {'detail': OTP_COOLDOWN_MESSAGE, 'code': 'OTP_COOLDOWN'},
            status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if issue_status == IssueStatus.RATE_LIMITED:
        return (
            {'detail': OTP_RATE_LIMITED_MESSAGE, 'code': 'OTP_RATE_LIMITED'},
            status.HTTP_429_TOO_MANY_REQUESTS,
        )
    return {'message': 'Verification email has been sent again.'}, status.HTTP_200_OK


def resend_verification_email(request, email: str) -> tuple[dict, int]:
    """
    Resend for pending registrations, with legacy User fallback.

    Returns ``(payload, http_status)``. Only ``IssueStatus.ISSUED`` yields a
    “sent again” success. Cooldown reuse and hourly caps return 429 with stable
    ``code`` values aligned with phone OTP.
    """
    normalized = normalize_email(email)
    if email_owned_by_verified_customer(normalized):
        return {'message': 'This email is already verified.'}, status.HTTP_200_OK

    pending = get_active_pending(normalized)
    if pending is not None:
        issue_status = send_pending_activation_email(request, pending)
        return _issue_status_to_resend_response(issue_status)

    user = User.objects.filter(email__iexact=normalized).first()
    if not user or not hasattr(user, 'customer_profile'):
        return (
            {'message': 'If the account exists, verification instructions will be sent.'},
            status.HTTP_200_OK,
        )
    if user.customer_profile.is_email_verified:
        return {'message': 'This email is already verified.'}, status.HTTP_200_OK
    issue_status = send_activation_email(request, user)
    return _issue_status_to_resend_response(issue_status)


# Re-export for callers that imported these names previously via this module.
__all__ = [
    'EMAIL_VERIFIED_SUCCESS_MESSAGE',
    'EMAIL_OTP_INVALID_MESSAGE',
    'build_activation_link',
    'generate_token',
    'generate_uid',
    'get_user_from_uid',
    'mark_email_verified',
    'resend_pending_verification',
    'resend_verification_email',
    'send_activation_email',
    'send_pending_activation_email',
    'token_is_expired',
    'verify_email_link',
    'verify_email_with_otp',
    'verify_token',
]
