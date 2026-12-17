"""Allowlisted product analytics event catalog and privacy rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet


@dataclass(frozen=True)
class EventDefinition:
    name: str
    counts_as_active: bool = True
    server_authoritative: bool = False
    category: str = 'product'
    # Empty frozenset = no property-key allowlist (any non-sensitive key OK).
    # Non-empty = only these property keys are retained; others are dropped.
    allowed_properties: FrozenSet[str] = field(default_factory=frozenset)


# Sensitive property keys that must never be stored.
# When ANALYTICS_REJECT_SENSITIVE_PROPERTIES=true (default), presence → 422 reject.
# When false, keys are stripped and the rest of the event may still be stored.
SENSITIVE_PROPERTY_KEYS: FrozenSet[str] = frozenset(
    {
        'password',
        'password_confirm',
        'passwd',
        'otp',
        'otp_code',
        'code',
        'token',
        'access_token',
        'refresh_token',
        'authorization',
        'auth_token',
        'api_key',
        'card_number',
        'cvv',
        'cvc',
        'pin',
        'payment_pin',
        'wallet_pin',
        'chat_message',
        'message_body',
        'message_text',
        'chat_content',
        'support_message',
        'email',
        'phone',
        'phone_number',
        'street_address',
        'delivery_address',
        'full_address',
        'address_line',
        'address_line1',
        'address_line2',
        'payment_number',
        'copied_payment_number',
        'bkash_number',
        'nagad_number',
        'account_number',
        'imei',
        'serial_number',
        'hardware_id',
    }
)

# Common client property keys used across journey events.
_COMMON_PROPS: FrozenSet[str] = frozenset(
    {
        'screen',
        'previous_screen',
        'source',
        'cta',
        'feature',
        'method',
        'reason_code',
        'app_version',
        'flow_id',
        'environment',
    }
)
_PACKAGE_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset(
    {
        'package_id',
        'package_public_id',
        'package_name',
        'package_slug',
        'list_position',
        'impression_id',
    }
)
_SCROLL_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset(
    {'scroll_pct', 'depth_pct', 'screen_session_id'}
)
_AUTH_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset({'auth_method', 'step'})
_WALLET_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset(
    {
        'amount_tier',
        'currency',
        'provider',
        'recharge_public_id',
        'payment_method',
        'copied_label',  # e.g. "bkash" — never the number itself
    }
)
_MEAL_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset(
    {
        'meal_type',
        'meal_date',
        'subscription_public_id',
        'order_public_id',
        'preference',
    }
)
_SUPPORT_PROPS: FrozenSet[str] = _COMMON_PROPS | frozenset(
    {'conversation_public_id', 'entry_point', 'has_attachment'}
)


def _evt(
    name: str,
    *,
    counts_as_active: bool = True,
    server_authoritative: bool = False,
    category: str = 'product',
    allowed_properties: FrozenSet[str] | None = None,
) -> EventDefinition:
    return EventDefinition(
        name=name,
        counts_as_active=counts_as_active,
        server_authoritative=server_authoritative,
        category=category,
        allowed_properties=allowed_properties or frozenset(),
    )


# Events that never count toward DAU/WAU/MAU on their own.
BACKGROUND_EVENT_NAMES: FrozenSet[str] = frozenset(
    {
        'token_refresh',
        'auth_token_refresh',
        'fcm_token_refresh',
        'push_received',
        'heartbeat',
        'background_sync',
        'app_backgrounded',
        'session_ended',
    }
)

EVENT_DEFINITIONS: dict[str, EventDefinition] = {
    # --- Lifecycle / session ---
    'app_opened': _evt('app_opened', category='lifecycle', allowed_properties=_COMMON_PROPS),
    'app_backgrounded': _evt(
        'app_backgrounded',
        counts_as_active=False,
        category='lifecycle',
        allowed_properties=_COMMON_PROPS,
    ),
    'session_started': _evt(
        'session_started', category='session', allowed_properties=_COMMON_PROPS
    ),
    'session_ended': _evt(
        'session_ended',
        counts_as_active=False,
        category='session',
        allowed_properties=_COMMON_PROPS | frozenset({'duration_seconds'}),
    ),
    'screen_view': _evt(
        'screen_view',
        category='navigation',
        allowed_properties=_COMMON_PROPS | frozenset({'screen_class', 'route'}),
    ),
    'page_view': _evt(
        'page_view',
        category='navigation',
        allowed_properties=_COMMON_PROPS | frozenset({'path', 'route'}),
    ),
    'scroll_depth': _evt(
        'scroll_depth', category='engagement', allowed_properties=_SCROLL_PROPS
    ),
    # --- Auth / push ---
    'registration_started': _evt(
        'registration_started', category='auth', allowed_properties=_AUTH_PROPS
    ),
    'registration_completed': _evt(
        'registration_completed',
        server_authoritative=True,
        category='auth',
        allowed_properties=_AUTH_PROPS | frozenset({'registration_source'}),
    ),
    'login_started': _evt('login_started', category='auth', allowed_properties=_AUTH_PROPS),
    'login_success': _evt(
        'login_success',
        server_authoritative=True,
        category='auth',
        allowed_properties=_AUTH_PROPS,
    ),
    'login_failed': _evt(
        'login_failed', category='auth', allowed_properties=_AUTH_PROPS
    ),
    'logout': _evt('logout', category='auth', allowed_properties=_AUTH_PROPS),
    'token_refresh': _evt(
        'token_refresh',
        counts_as_active=False,
        category='auth',
        allowed_properties=_COMMON_PROPS,
    ),
    'auth_token_refresh': _evt(
        'auth_token_refresh',
        counts_as_active=False,
        category='auth',
        allowed_properties=_COMMON_PROPS,
    ),
    'fcm_token_refresh': _evt(
        'fcm_token_refresh',
        counts_as_active=False,
        category='push',
        allowed_properties=_COMMON_PROPS,
    ),
    'push_received': _evt(
        'push_received',
        counts_as_active=False,
        category='push',
        allowed_properties=_COMMON_PROPS | frozenset({'campaign_id', 'notification_type'}),
    ),
    'push_opened': _evt(
        'push_opened',
        category='push',
        allowed_properties=_COMMON_PROPS | frozenset({'campaign_id', 'notification_type'}),
    ),
    # --- Home ---
    'home_viewed': _evt('home_viewed', category='home', allowed_properties=_COMMON_PROPS),
    'home_cta_clicked': _evt(
        'home_cta_clicked',
        category='home',
        allowed_properties=_COMMON_PROPS | frozenset({'cta_id', 'destination'}),
    ),
    'tap_for_balance': _evt(
        'tap_for_balance',
        category='home',
        allowed_properties=_COMMON_PROPS | frozenset({'balance_visible'}),
    ),
    # --- Package / subscription funnel ---
    'package_list_viewed': _evt(
        'package_list_viewed', category='package', allowed_properties=_PACKAGE_PROPS
    ),
    'package_card_impression': _evt(
        'package_card_impression', category='package', allowed_properties=_PACKAGE_PROPS
    ),
    'package_view': _evt(
        'package_view', category='package', allowed_properties=_PACKAGE_PROPS
    ),
    'package_menu_viewed': _evt(
        'package_menu_viewed', category='package', allowed_properties=_PACKAGE_PROPS
    ),
    'subscribe_clicked': _evt(
        'subscribe_clicked', category='subscription', allowed_properties=_PACKAGE_PROPS
    ),
    'subscribe_started': _evt(
        'subscribe_started', category='subscription', allowed_properties=_PACKAGE_PROPS
    ),
    'subscription_method_selected': _evt(
        'subscription_method_selected',
        category='subscription',
        allowed_properties=_PACKAGE_PROPS | frozenset({'payment_method'}),
    ),
    'subscription_confirmed_clicked': _evt(
        'subscription_confirmed_clicked',
        category='subscription',
        allowed_properties=_PACKAGE_PROPS,
    ),
    'subscription_completed': _evt(
        'subscription_completed',
        server_authoritative=True,
        category='subscription',
        allowed_properties=_PACKAGE_PROPS
        | frozenset({'subscription_public_id', 'payment_method'}),
    ),
    'subscription_cancelled': _evt(
        'subscription_cancelled',
        server_authoritative=True,
        category='subscription',
        allowed_properties=_PACKAGE_PROPS | frozenset({'subscription_public_id'}),
    ),
    # --- Wallet / recharge ---
    'wallet_opened': _evt(
        'wallet_opened', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'recharge_started': _evt(
        'recharge_started', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'recharge_amount_selected': _evt(
        'recharge_amount_selected', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'recharge_method_selected': _evt(
        'recharge_method_selected', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'recharge_submitted': _evt(
        'recharge_submitted', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'payment_number_copied': _evt(
        'payment_number_copied', category='wallet', allowed_properties=_WALLET_PROPS
    ),
    'wallet_recharge_success': _evt(
        'wallet_recharge_success',
        server_authoritative=True,
        category='wallet',
        allowed_properties=_WALLET_PROPS,
    ),
    'wallet_recharge_failed': _evt(
        'wallet_recharge_failed',
        server_authoritative=True,
        category='wallet',
        allowed_properties=_WALLET_PROPS,
    ),
    'wallet_recharge_rejected': _evt(
        'wallet_recharge_rejected',
        server_authoritative=True,
        category='wallet',
        allowed_properties=_WALLET_PROPS,
    ),
    'payment_success': _evt(
        'payment_success',
        server_authoritative=True,
        category='payment',
        allowed_properties=_WALLET_PROPS,
    ),
    'payment_failed': _evt(
        'payment_failed',
        server_authoritative=True,
        category='payment',
        allowed_properties=_WALLET_PROPS,
    ),
    # --- Meal management ---
    'meal_preference_updated': _evt(
        'meal_preference_updated', category='meal', allowed_properties=_MEAL_PROPS
    ),
    'meal_skipped': _evt('meal_skipped', category='meal', allowed_properties=_MEAL_PROPS),
    'meal_on': _evt('meal_on', category='meal', allowed_properties=_MEAL_PROPS),
    'meal_off': _evt('meal_off', category='meal', allowed_properties=_MEAL_PROPS),
    'meal_delivered': _evt(
        'meal_delivered',
        server_authoritative=True,
        category='delivery',
        allowed_properties=_MEAL_PROPS,
    ),
    'first_meal_payment': _evt(
        'first_meal_payment',
        server_authoritative=True,
        category='funnel',
        allowed_properties=_MEAL_PROPS | _WALLET_PROPS,
    ),
    # --- Test / guest meal ---
    'test_meal_started': _evt(
        'test_meal_started', category='test_meal', allowed_properties=_MEAL_PROPS
    ),
    'test_meal_submitted': _evt(
        'test_meal_submitted', category='test_meal', allowed_properties=_MEAL_PROPS
    ),
    'test_meal_completed': _evt(
        'test_meal_completed',
        server_authoritative=True,
        category='test_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'guest_meal_started': _evt(
        'guest_meal_started', category='guest_meal', allowed_properties=_MEAL_PROPS
    ),
    'guest_meal_submitted': _evt(
        'guest_meal_submitted', category='guest_meal', allowed_properties=_MEAL_PROPS
    ),
    'guest_meal_ordered': _evt(
        'guest_meal_ordered',
        server_authoritative=True,
        category='guest_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'test_meal_order_confirmed': _evt(
        'test_meal_order_confirmed',
        server_authoritative=True,
        category='test_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'test_meal_address_pending': _evt(
        'test_meal_address_pending',
        server_authoritative=True,
        category='test_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'test_meal_address_completed': _evt(
        'test_meal_address_completed',
        server_authoritative=True,
        category='test_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'test_meal_order_cancelled': _evt(
        'test_meal_order_cancelled',
        server_authoritative=True,
        category='test_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'guest_meal_order_cancelled': _evt(
        'guest_meal_order_cancelled',
        server_authoritative=True,
        category='guest_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    'guest_meal_refunded': _evt(
        'guest_meal_refunded',
        server_authoritative=True,
        category='guest_meal',
        allowed_properties=_MEAL_PROPS,
    ),
    # --- Inbox / support ---
    'inbox_opened': _evt(
        'inbox_opened', category='inbox', allowed_properties=_SUPPORT_PROPS
    ),
    'support_opened': _evt(
        'support_opened', category='support', allowed_properties=_SUPPORT_PROPS
    ),
    'support_conversation_started': _evt(
        'support_conversation_started',
        category='support',
        allowed_properties=_SUPPORT_PROPS,
    ),
    'support_message_sent': _evt(
        'support_message_sent', category='support', allowed_properties=_SUPPORT_PROPS
    ),
    # --- Profile / settings ---
    'profile_opened': _evt(
        'profile_opened', category='profile', allowed_properties=_COMMON_PROPS
    ),
    'profile_updated': _evt(
        'profile_updated',
        category='profile',
        allowed_properties=_COMMON_PROPS | frozenset({'fields_updated'}),
    ),
    'settings_opened': _evt(
        'settings_opened', category='profile', allowed_properties=_COMMON_PROPS
    ),
    'referral_shared': _evt(
        'referral_shared',
        category='profile',
        allowed_properties=_COMMON_PROPS | frozenset({'share_channel'}),
    ),
}

# Legacy default acquisition funnel (unique users per stage).
FUNNEL_STAGES: tuple[str, ...] = (
    'registration_completed',
    'login_success',
    'package_view',
    'subscribe_started',
    'subscription_completed',
    'first_meal_payment',
    'meal_delivered',
)

# Named funnels: required stages drive sequential conversion; optional may be skipped.
NAMED_FUNNELS: dict[str, dict] = {
    'acquisition': {
        'label': 'New customer acquisition',
        'required': (
            'registration_completed',
            'login_success',
            'package_view',
            'subscribe_started',
            'subscription_completed',
        ),
        'optional': ('package_menu_viewed', 'subscribe_clicked'),
        'completion_event': 'subscription_completed',
        'attempt_start_events': ('subscribe_started', 'subscribe_clicked'),
    },
    'subscription': {
        'label': 'Subscription conversion',
        'required': (
            'package_view',
            'subscribe_clicked',
            'subscribe_started',
            'subscription_completed',
        ),
        'optional': (
            'package_card_impression',
            'package_menu_viewed',
            'subscription_method_selected',
            'subscription_confirmed_clicked',
        ),
        'completion_event': 'subscription_completed',
        'attempt_start_events': ('subscribe_started', 'subscribe_clicked'),
    },
    'recharge': {
        'label': 'Wallet recharge',
        'required': (
            'wallet_opened',
            'recharge_started',
            'recharge_submitted',
            'wallet_recharge_success',
        ),
        'optional': (
            'recharge_amount_selected',
            'recharge_method_selected',
            'payment_number_copied',
        ),
        'completion_event': 'wallet_recharge_success',
        'attempt_start_events': ('recharge_started',),
    },
    'test_meal': {
        'label': 'Test meal conversion',
        'required': ('test_meal_started', 'test_meal_submitted', 'test_meal_completed'),
        'optional': (),
        'completion_event': 'test_meal_completed',
        'attempt_start_events': ('test_meal_started',),
    },
}

ALLOWED_PLATFORMS: FrozenSet[str] = frozenset(
    {
        'mobile_app',
        'web_app',
        'android',
        'ios',
        'web',
        'unknown',
    }
)

ALLOWED_ENVIRONMENTS: FrozenSet[str] = frozenset(
    {'development', 'staging', 'production', ''}
)

REGISTRATION_SOURCES: FrozenSet[str] = frozenset({'mobile_app', 'web_app', 'unknown'})

# Default conversion window for flow abandonment (hours).
FUNNEL_CONVERSION_WINDOW_HOURS = 24


def get_event_definition(event_name: str) -> EventDefinition | None:
    return EVENT_DEFINITIONS.get(event_name)


def is_allowed_event(event_name: str) -> bool:
    return event_name in EVENT_DEFINITIONS


def event_counts_as_active(event_name: str) -> bool:
    definition = EVENT_DEFINITIONS.get(event_name)
    if definition is None:
        return False
    return definition.counts_as_active


def is_server_authoritative(event_name: str) -> bool:
    definition = EVENT_DEFINITIONS.get(event_name)
    return bool(definition and definition.server_authoritative)


def event_category(event_name: str) -> str:
    definition = EVENT_DEFINITIONS.get(event_name)
    return definition.category if definition else ''


def strip_sensitive_properties(properties: dict | None) -> tuple[dict, list[str]]:
    """
    Strip sensitive keys from properties.

    Returns (cleaned_properties, stripped_keys).
    Reject-style callers may treat stripped_keys as a hard error when desired
    (default: ANALYTICS_REJECT_SENSITIVE_PROPERTIES=true → 422).
    Strip-style callers keep the event and drop only forbidden keys.
    """
    if not properties:
        return {}, []
    cleaned: dict = {}
    stripped: list[str] = []
    for key, value in properties.items():
        normalized = str(key).strip().lower()
        if normalized in SENSITIVE_PROPERTY_KEYS:
            stripped.append(str(key))
            continue
        cleaned[key] = value
    return cleaned, stripped


def apply_property_allowlist(
    event_name: str, properties: dict | None
) -> tuple[dict, list[str]]:
    """
    Drop property keys not in the event's allowlist (when defined).

    Returns (filtered_properties, dropped_keys).
    Events with an empty allowlist accept any non-sensitive keys.
    """
    if not properties:
        return {}, []
    definition = EVENT_DEFINITIONS.get(event_name)
    if definition is None or not definition.allowed_properties:
        return dict(properties), []
    allowed = {k.lower() for k in definition.allowed_properties}
    kept: dict = {}
    dropped: list[str] = []
    for key, value in properties.items():
        if str(key).strip().lower() in allowed:
            kept[key] = value
        else:
            dropped.append(str(key))
    return kept, dropped
