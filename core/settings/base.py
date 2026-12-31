from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SECRET_KEY = config('SECRET_KEY', default='django-insecure-befood-development-key')
DEBUG = True
# False for local/DEBUG HTTP so Chrome can store cookies on http://localhost.
# Production overrides these to True in prod.py.
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
ALLOWED_HOSTS = ["api.befood.com.bd",'localhost', '127.0.0.1']

INSTALLED_APPS = [
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'storages',
    'corsheaders',
    'django_filters',
    'rest_framework',
    'rest_framework.authtoken',
    'drf_spectacular',
    'channels',
    'business',
    'core',
    'permissions',
    'user_management',
    'meals',
    'orders',
    'delivery',
    'payments',
    'wallet',
    'admin_wallet',
    'inventory',
    'service_area',
    'delivery_zones',
    'search',
    'notifications',
    'promotions',
    'notices',
    'announcements',
    'sliders',
    'assets',
    'faqs',
    'policies',
    'delivery_schedules',
    'blogs',
    'onahar',
    'referrals',
    'app_config',
    'support',
    'analytics',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.debug', 'django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']},
}]
WSGI_APPLICATION = 'core.wsgi.application'
ASGI_APPLICATION = 'core.asgi.application'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Dhaka'
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'user_management.authentication.AuthSessionAuthentication',
        'rest_framework.authentication.TokenAuthentication',
        # Last: cookie auth for Chrome / Browsable API; token header wins when both present.
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Befood-Bachelors E-Food API',
    'DESCRIPTION': 'API documentation for Befood backend.',
    'VERSION': '1.0.0',
}

# --------------------------
# Static files (never on S3 media backend)
# --------------------------
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# --------------------------
# Media files (local filesystem by default; S3 when USE_S3_MEDIA=True)
# --------------------------
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# --------------------------
# AWS S3 (media) — values from environment only; never hardcode secrets
# --------------------------
AWS_ACCESS_KEY_ID = config('AWS_ACCESS_KEY_ID', default='')
AWS_SECRET_ACCESS_KEY = config('AWS_SECRET_ACCESS_KEY', default='')
AWS_STORAGE_BUCKET_NAME = config('AWS_STORAGE_BUCKET_NAME', default='')
AWS_S3_REGION_NAME = config('AWS_S3_REGION_NAME', default='')
AWS_S3_CUSTOM_DOMAIN = config('AWS_S3_CUSTOM_DOMAIN', default='')
AWS_S3_OBJECT_PARAMETERS = {
    'CacheControl': 'max-age=86400',
}
USE_S3_MEDIA = config('USE_S3_MEDIA', default=False, cast=bool)

EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = config('EMAIL_HOST', default='smtp.qiye.aliyun.com')
EMAIL_PORT = config('EMAIL_PORT', default=465, cast=int)
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=True, cast=bool)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=False, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='support@befood.com.bd')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL = config(
    'DEFAULT_FROM_EMAIL',
    default='Befood <noreply@befood.com.bd>',
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_TIMEOUT = 30
FRONTEND_URL = config('FRONTEND_URL', default='https://www.befood.com.bd')

# Branded auth emails (absolute logo URL required for email clients).
EMAIL_LOGO_URL = config(
    'EMAIL_LOGO_URL',
    default=(
        'https://befood-media-storage.s3.ap-south-1.amazonaws.com/'
        'logo/befood_logo_for_template.png'
    ),
)
EMAIL_FACEBOOK_ICON_URL = config(
    'EMAIL_FACEBOOK_ICON_URL',
    default=(
        'https://befood-media-storage.s3.ap-south-1.amazonaws.com/'
        'logo/icon-facebook.png'
    ),
)
EMAIL_INSTAGRAM_ICON_URL = config(
    'EMAIL_INSTAGRAM_ICON_URL',
    default=(
        'https://befood-media-storage.s3.ap-south-1.amazonaws.com/'
        'logo/icon-instagram.png'
    ),
)
EMAIL_WHATSAPP_ICON_URL = config(
    'EMAIL_WHATSAPP_ICON_URL',
    default=(
        'https://befood-media-storage.s3.ap-south-1.amazonaws.com/'
        'logo/icon-whatsapp.png'
    ),
)
EMAIL_PLAY_STORE_URL = config(
    'EMAIL_PLAY_STORE_URL',
    default='https://play.google.com/store/apps/details?id=bd.com.befood',
)
EMAIL_PLAY_STORE_BADGE_URL = config(
    'EMAIL_PLAY_STORE_BADGE_URL',
    default='https://play.google.com/intl/en_us/badges/static/images/badges/en_badge_web_generic.png',
)
EMAIL_SITE_URL = config('EMAIL_SITE_URL', default='https://befood.com.bd')
EMAIL_PHONE = config('EMAIL_PHONE', default='+880 1751-678409')
EMAIL_WHATSAPP = config('EMAIL_WHATSAPP', default='+880 1751-678409')
EMAIL_FACEBOOK_URL = config(
    'EMAIL_FACEBOOK_URL',
    default='https://www.facebook.com/befoodbd',
)
EMAIL_INSTAGRAM_URL = config(
    'EMAIL_INSTAGRAM_URL',
    default='https://instagram.com/befoodbd',
)
EMAIL_ADDRESS = config(
    'EMAIL_ADDRESS',
    default=(
        'K.B Aman Ali Road, Boro Mia Masjid Goli, Bakolia., '
        'Chittagong, Bangladesh, 4203'
    ),
)
PASSWORD_RESET_FRONTEND_PATH = config(
    'PASSWORD_RESET_FRONTEND_PATH',
    default='/reset-password',
)
EMAIL_VERIFICATION_FRONTEND_PATH = config(
    'EMAIL_VERIFICATION_FRONTEND_PATH',
    default='/verify-email',
)
DELIVERYMAN_EMAIL_VERIFICATION_FRONTEND_PATH = config(
    'DELIVERYMAN_EMAIL_VERIFICATION_FRONTEND_PATH',
    default='/deliveryman/verify-email',
)

# Customer auth OTP (email verification + password reset). Plaintext never stored.
AUTH_OTP_TTL_SECONDS = config('AUTH_OTP_TTL_SECONDS', default=600, cast=int)
AUTH_OTP_MAX_ATTEMPTS = config('AUTH_OTP_MAX_ATTEMPTS', default=5, cast=int)
AUTH_OTP_RESEND_COOLDOWN_SECONDS = config(
    'AUTH_OTP_RESEND_COOLDOWN_SECONDS',
    default=60,
    cast=int,
)
AUTH_OTP_MAX_ISSUES_PER_HOUR = config(
    'AUTH_OTP_MAX_ISSUES_PER_HOUR',
    default=10,
    cast=int,
)

# Phone OTP (reuse AUTH_OTP_* defaults; override independently when needed).
PHONE_OTP_TTL_SECONDS = config(
    'PHONE_OTP_TTL_SECONDS',
    default=AUTH_OTP_TTL_SECONDS,
    cast=int,
)
PHONE_OTP_MAX_ATTEMPTS = config(
    'PHONE_OTP_MAX_ATTEMPTS',
    default=AUTH_OTP_MAX_ATTEMPTS,
    cast=int,
)
PHONE_OTP_RESEND_COOLDOWN_SECONDS = config(
    'PHONE_OTP_RESEND_COOLDOWN_SECONDS',
    default=AUTH_OTP_RESEND_COOLDOWN_SECONDS,
    cast=int,
)
PHONE_OTP_MAX_ISSUES_PER_HOUR = config(
    'PHONE_OTP_MAX_ISSUES_PER_HOUR',
    default=AUTH_OTP_MAX_ISSUES_PER_HOUR,
    cast=int,
)

# Google OAuth (ID token audience verification).
GOOGLE_WEB_CLIENT_ID = config('GOOGLE_WEB_CLIENT_ID', default='')
GOOGLE_ANDROID_CLIENT_ID = config('GOOGLE_ANDROID_CLIENT_ID', default='')
GOOGLE_CLIENT_SECRET = config('GOOGLE_CLIENT_SECRET', default='')
GOOGLE_OAUTH_SCOPES = config(
    'GOOGLE_OAUTH_SCOPES',
    default='openid,email,profile',
)

# Facebook OAuth (Graph API token verification).
FACEBOOK_APP_ID = config('FACEBOOK_APP_ID', default='')
FACEBOOK_APP_SECRET = config('FACEBOOK_APP_SECRET', default='')
FACEBOOK_GRAPH_VERSION = config('FACEBOOK_GRAPH_VERSION', default='v21.0')

# SMS.NET.BD (phone OTP delivery).
SMS_NET_BD_API_KEY = config('SMS_NET_BD_API_KEY', default='')
SMS_NET_BD_SEND_SMS_URL = config(
    'SMS_NET_BD_SEND_SMS_URL',
    default='https://api.sms.net.bd/sendsms',
)
SMS_NET_BD_REPORT_URL = config(
    'SMS_NET_BD_REPORT_URL',
    default='https://api.sms.net.bd/report',
)
SMS_NET_BD_BALANCE_URL = config(
    'SMS_NET_BD_BALANCE_URL',
    default='https://api.sms.net.bd/user/balance',
)

# Customer wallet: manual recharge/withdraw path (replace with gateway-only when ready).
WALLET_MANUAL_FUNDING_ENABLED = config(
    'WALLET_MANUAL_FUNDING_ENABLED',
    default=True,
    cast=bool,
)

# SSLCOMMERZ hosted checkout for wallet recharge. Sandbox only: test cards pay with no real
# money, so prod.py keeps this off whatever the environment says.
SSLCOMMERZ_ENABLED = config('SSLCOMMERZ_ENABLED', default=False, cast=bool)
SSLCOMMERZ_STORE_ID = config('SSLCOMMERZ_STORE_ID', default='')
SSLCOMMERZ_STORE_PASS = config('SSLCOMMERZ_STORE_PASS', default='')
# Address of this backend as the customer's browser reaches it.
SSLCOMMERZ_CALLBACK_BASE_URL = config(
    'SSLCOMMERZ_CALLBACK_BASE_URL',
    default='http://localhost:8000',
)
# Public HTTPS address for server-to-server IPN. Blank: same as the callback address.
SSLCOMMERZ_IPN_BASE_URL = config('SSLCOMMERZ_IPN_BASE_URL', default='')

# Debit customer wallet when an order delivery is marked delivered.
MEAL_DELIVERY_WALLET_CHARGE_ENABLED = config(
    'MEAL_DELIVERY_WALLET_CHARGE_ENABLED',
    default=True,
    cast=bool,
)

# Cron/management auto mark-delivered for scheduled lunch/dinner slots.
AUTO_MEAL_DELIVERY_ENABLED = config(
    'AUTO_MEAL_DELIVERY_ENABLED',
    default=True,
    cast=bool,
)

# Cron/management system-skip for still-scheduled low-balance blocked meals.
AUTO_MEAL_SKIP_ENABLED = config(
    'AUTO_MEAL_SKIP_ENABLED',
    default=True,
    cast=bool,
)

# Deprecated for cash accounting: meal charges must not cash-credit Admin Wallet
# (custody credits happen on customer recharge). Keep False unless emergency rollback.
ADMIN_WALLET_MEAL_PAYMENT_CREDIT_ENABLED = config(
    'ADMIN_WALLET_MEAL_PAYMENT_CREDIT_ENABLED',
    default=False,
    cast=bool,
)

# Credit/debit BeFood Admin Wallet when a customer recharges/withdraws (custody).
ADMIN_WALLET_CUSTOMER_FUNDING_CREDIT_ENABLED = config(
    'ADMIN_WALLET_CUSTOMER_FUNDING_CREDIT_ENABLED',
    default=True,
    cast=bool,
)

# Onahar charity campaign: credit points on delivered meals.
ONAHAR_ENABLED = config('ONAHAR_ENABLED', default=True, cast=bool)

# Referral / affiliate commission program.
REFERRAL_ENABLED = config('REFERRAL_ENABLED', default=True, cast=bool)
# Seed / emergency fallback only. Runtime rate is ReferralProgramSettings
# (admin GET/PATCH /api/v1/web/referrals/settings/).
REFERRAL_COMMISSION_PERCENT = config(
    'REFERRAL_COMMISSION_PERCENT',
    default='5',
    cast=str,
)
REFERRAL_LINK_BASE_URL = config(
    'REFERRAL_LINK_BASE_URL',
    default='https://befood.com.bd/invite',
)

# Bridge: accept legacy delivery_location_public_id assign by mapping to default sub-location.
# Set False after Admin Panel is dual-aware (Contract phase).
DELIVERY_SUB_LOCATION_LEGACY_LOCATION_ASSIGN = config(
    'DELIVERY_SUB_LOCATION_LEGACY_LOCATION_ASSIGN',
    default=True,
    cast=bool,
)

# Reject meal package order create when delivery coords are outside active hubs.
SERVICE_AREA_ORDER_GATE_ENABLED = config(
    'SERVICE_AREA_ORDER_GATE_ENABLED',
    default=True,
    cast=bool,
)

# Soft GPS accuracy threshold (meters) for location_reliable on check API.
SERVICE_AREA_ACCURACY_THRESHOLD_M = config(
    'SERVICE_AREA_ACCURACY_THRESHOLD_M',
    default=500,
    cast=int,
)

# Emergency rollback: charge Order.per_meal_price_snapshot instead of published
# lunch/dinner slot final_meal_price_snapshot. Default False (slot pricing).
MEAL_DELIVERY_CHARGE_USE_ORDER_AVERAGE = config(
    'MEAL_DELIVERY_CHARGE_USE_ORDER_AVERAGE',
    default=False,
    cast=bool,
)

CORS_ALLOWED_ORIGINS = [
    'http://localhost:5173',
    'http://127.0.0.1:5173',
    'http://localhost:5174',
    # Your frontend domain should be here
    'http://befood.com.bd',
    'https://befood.com.bd',
    'http://www.befood.com.bd',
    'https://www.befood.com.bd',
    # Flutter Web customer app
    'https://app.befood.com.bd',
    # Local Flutter Web (flutter run / static build/web)
    'http://127.0.0.1:8080',
    'http://127.0.0.1:8081',
    'http://localhost:8080',
    'http://localhost:8081',
]

CORS_ALLOW_CREDENTIALS = True

# Default corsheaders list + wallet funding / multi-client headers.
# Without these, browsers complete OPTIONS then block POST (axios "Network Error").
CORS_ALLOW_HEADERS = [
    'accept',
    'authorization',
    'content-type',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'idempotency-key',
    'x-client-type',
    'x-guest-session-id',
    'x-registration-source',
]


# CSRF settings
CSRF_TRUSTED_ORIGINS = [
    "https://befood.com.bd",
    "https://api.befood.com.bd",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "https://api.befood.com.bd",
    "https://app.befood.com.bd",
    # Local Flutter Web (flutter run / static build/web)
    "http://127.0.0.1:8080",
    "http://127.0.0.1:8081",
    "http://localhost:8080",
    "http://localhost:8081",
]

# --------------------------
# Firebase
# --------------------------
FIREBASE_CREDENTIALS = BASE_DIR / 'credentials' / 'firebase_service_account.json'

# --------------------------
# Django Channels / support chat
# --------------------------
# Prefer CHANNEL_REDIS_URL; fall back to REDIS_URL. Tests override to InMemory.
CHANNEL_REDIS_URL = config(
    'CHANNEL_REDIS_URL',
    default=config('REDIS_URL', default='redis://127.0.0.1:6379/0'),
)
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [CHANNEL_REDIS_URL],
        },
    },
}
SUPPORT_PRESENCE_TTL_SECONDS = config('SUPPORT_PRESENCE_TTL_SECONDS', default=60, cast=int)
SUPPORT_MESSAGE_MAX_LENGTH = config('SUPPORT_MESSAGE_MAX_LENGTH', default=5000, cast=int)

# Product analytics (first-party user activity tracking)
ANALYTICS_SESSION_TIMEOUT_MINUTES = config(
    'ANALYTICS_SESSION_TIMEOUT_MINUTES',
    default=30,
    cast=int,
)
ANALYTICS_EVENT_FUTURE_SKEW_SECONDS = config(
    'ANALYTICS_EVENT_FUTURE_SKEW_SECONDS',
    default=300,
    cast=int,
)
ANALYTICS_BATCH_MAX_EVENTS = config('ANALYTICS_BATCH_MAX_EVENTS', default=50, cast=int)
ANALYTICS_RAW_EVENT_RETENTION_DAYS = config(
    'ANALYTICS_RAW_EVENT_RETENTION_DAYS',
    default=180,
    cast=int,
)
ANALYTICS_INSTALLATION_INACTIVE_DAYS = config(
    'ANALYTICS_INSTALLATION_INACTIVE_DAYS',
    default=30,
    cast=int,
)
ANALYTICS_REJECT_SENSITIVE_PROPERTIES = config(
    'ANALYTICS_REJECT_SENSITIVE_PROPERTIES',
    default=True,
    cast=bool,
)
