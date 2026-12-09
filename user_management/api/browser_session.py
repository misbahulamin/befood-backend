"""View-layer helpers for Django browser session establishment and clearing."""

from __future__ import annotations

from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout

# Explicit backend so login works when the user was not obtained via authenticate().
MODEL_BACKEND = 'django.contrib.auth.backends.ModelBackend'


def establish_browser_session(request, user) -> None:
    """Create an authenticated Django session cookie for cookie-capable clients."""
    django_login(request, user, backend=MODEL_BACKEND)


def clear_browser_session(request) -> None:
    """Clear the Django session for the current request/response."""
    django_logout(request)
