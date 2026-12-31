"""HTTP client for the SSLCOMMERZ sandbox (hosted checkout, REST API v4)."""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Mapping
from urllib.parse import urlsplit

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Sandbox only, on purpose. A live mode needs its own review and approval.
SANDBOX_BASE_URL = 'https://sandbox.sslcommerz.com'
SESSION_PATH = '/gwprocess/v4/api.php'
VALIDATION_PATH = '/validator/api/validationserverAPI.php'
TRANSACTION_QUERY_PATH = '/validator/api/merchantTransIDvalidationAPI.php'
TIMEOUT_SECONDS = (5, 20)


class SslcommerzError(Exception):
    """The gateway could not be reached or gave an unusable answer."""


def is_enabled() -> bool:
    return bool(
        settings.SSLCOMMERZ_ENABLED
        and settings.SSLCOMMERZ_STORE_ID
        and settings.SSLCOMMERZ_STORE_PASS
    )


def _request(method: str, path: str, fields: dict) -> dict:
    fields = {
        **fields,
        'store_id': settings.SSLCOMMERZ_STORE_ID,
        'store_passwd': settings.SSLCOMMERZ_STORE_PASS,
    }
    kwargs = {'data': fields} if method == 'POST' else {'params': fields}
    try:
        response = requests.request(
            method, SANDBOX_BASE_URL + path, timeout=TIMEOUT_SECONDS, **kwargs
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        # The exception text can hold the full URL with the store password. Log the type only.
        logger.warning('SSLCOMMERZ request failed path=%s error=%s', path, type(exc).__name__)
        raise SslcommerzError('Payment gateway is not reachable.') from None
    if not isinstance(payload, dict):
        raise SslcommerzError('Payment gateway gave an unexpected answer.')
    return payload


def create_session(fields: dict) -> tuple[str, str]:
    """Open a checkout session. Returns (gateway page URL, session key)."""
    payload = _request('POST', SESSION_PATH, fields)
    url = str(payload.get('GatewayPageURL') or '')
    if str(payload.get('status')).upper() != 'SUCCESS' or not _is_gateway_url(url):
        logger.warning(
            'SSLCOMMERZ refused a session tran_id=%s reason=%s',
            fields.get('tran_id'),
            str(payload.get('failedreason') or '')[:200],
        )
        raise SslcommerzError('Payment gateway refused the payment session.')
    return url, str(payload.get('sessionkey') or '')


def _is_gateway_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ''
    return parts.scheme == 'https' and (
        host == 'sslcommerz.com' or host.endswith('.sslcommerz.com')
    )


def validate_payment(val_id: str) -> dict:
    """Order Validation API: the only answer that may lead to a credit."""
    return _request('GET', VALIDATION_PATH, {'val_id': val_id, 'v': '1', 'format': 'json'})


def query_transaction(tran_id: str) -> list[dict]:
    """All payment attempts that the gateway holds for our transaction id."""
    payload = _request('GET', TRANSACTION_QUERY_PATH, {'tran_id': tran_id, 'format': 'json'})
    elements = payload.get('element') or []
    if not isinstance(elements, list):
        return []
    return [row for row in elements if isinstance(row, dict)]


def has_valid_signature(data: Mapping[str, str]) -> bool:
    """Check ``verify_sign``: MD5 over the fields in ``verify_key`` plus the hashed password."""
    signature = str(data.get('verify_sign') or '')
    keys = [key for key in str(data.get('verify_key') or '').split(',') if key]
    # The transaction and its result must themselves be covered by the signature.
    if not signature or not {'tran_id', 'status'} <= set(keys):
        return False
    signed = {key: str(data.get(key, '')) for key in keys}
    signed['store_passwd'] = hashlib.md5(settings.SSLCOMMERZ_STORE_PASS.encode()).hexdigest()
    text = '&'.join(f'{key}={signed[key]}' for key in sorted(signed))
    return hmac.compare_digest(
        hashlib.md5(text.encode()).hexdigest().encode(), signature.encode()
    )
