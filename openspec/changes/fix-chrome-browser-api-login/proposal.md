# Proposal

## Why

Chrome Browser clients (including DRF Browsable API) receive HTTP 200 and a token body from `POST /user_management/login/`, but no browser authentication state is established: the login view never creates a Django session cookie, and DRF `DEFAULT_AUTHENTICATION_CLASSES` only include token authenticators. Flutter mobile already works via `Authorization: Token <key>` and must not regress.

## What Changes

- Establish a Django session cookie on successful customer login (and other customer auth success paths that issue a token) so Chrome can persist authentication without changing the JSON token contract.
- Enable DRF session authentication alongside existing `AuthSessionAuthentication` / `TokenAuthentication`, with token auth remaining first so mobile header auth is unchanged.
- Ensure logout clears both the current AuthSession token and the Django session cookie when present.
- Fix local/dev cookie `Secure` settings so Chrome can store session/CSRF cookies over `http://localhost` while production HTTPS keeps secure cookies.
- Add backend tests covering browser session persistence, browsable-API-visible auth state, logout/re-login, and mobile token regression.

## Capabilities

### New Capabilities

- `browser-session-authentication`: Browser/cookie-based authentication for Chrome and DRF Browsable API, dual-mode coexistence with mobile token auth, cookie security for local vs production.

### Modified Capabilities

- `auth-session-management`: Logout and concurrent device rules must cover Django session cookie clearing without revoking unrelated mobile AuthSessions incorrectly; mobile token contract remains authoritative for Flutter.
- `customer-email-auth`: Successful email login MUST continue returning the unified token envelope and MUST also establish a browser session for cookie-capable clients.

## Impact

- `user_management/api/views.py` (login / oauth / phone verify / logout paths; unused `django_login` import already present)
- `user_management/services/auth_session.py` / `auth_service.py` (session establishment helper if centralized)
- `core/settings/base.py` (authentication classes; `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` for non-HTTPS DEBUG)
- Existing `core/authentication.py` (`SessionAuthenticationWithoutCSRF`) — evaluate reuse vs standard CSRF-enforcing session auth
- Tests under `user_management/tests/` (browser session + mobile token regression)
- Docs under `user_management/docs/` for web/browser session usage (token header still primary for Flutter)
- No intentional **BREAKING** change to login URL, response JSON shape, token format, or Flutter Authorization header contract
