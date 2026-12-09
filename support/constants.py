"""Support app constants (auto-reply defaults and limits)."""

from datetime import time

DEFAULT_AUTO_REPLY_OPEN_TIME = time(10, 0)
DEFAULT_AUTO_REPLY_CLOSE_TIME = time(22, 0)
DEFAULT_AUTO_REPLY_DELAY_MINUTES = 5
DEFAULT_AUTO_REPLY_ENABLED = True
MAX_AUTO_REPLY_DELAY_MINUTES = 1440  # 24 hours
AUTO_REPLY_COOLDOWN_HOURS = 24
AUTO_REPLY_BUSINESS_TZ = 'Asia/Dhaka'

DEFAULT_DURING_HOURS_TEMPLATE = (
    'Thank you for contacting BeFood! 💛\n\n'
    'How can we help you today? Our support team usually responds within 40–60 minutes.\n\n'
    'For urgent assistance, please call us directly at 01751678409.'
)

DEFAULT_OUTSIDE_HOURS_TEMPLATE = (
    'Thank you for contacting BeFood! 💛\n\n'
    'Our official support hours are from 10:00 AM to 10:00 PM. '
    'Our team will get back to you as soon as possible.\n\n'
    'Please leave your questions or concerns here. '
    'For urgent assistance, you may call us at 01751678409.'
)
