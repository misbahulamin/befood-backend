"""Disposable GitHub Actions database only."""
from .local import *  # noqa: F403

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "befood_ci", "USER": "postgres", "PASSWORD": "ci",
    "HOST": "127.0.0.1", "PORT": "5432",
}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SMS_NET_BD_API_KEY = ""
