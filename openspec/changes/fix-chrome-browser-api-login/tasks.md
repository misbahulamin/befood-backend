# Tasks

## 1. Settings and DRF authentication stack

- [x] 1.1 Append `rest_framework.authentication.SessionAuthentication` after AuthSession/Token in `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']` and verify settings load without error
- [x] 1.2 Relax `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` for local/DEBUG HTTP while keeping production Secure=True; verify prod settings still force secure cookies
- [x] 1.3 Add a focused settings/auth-class test (or extend an existing smoke test) proving SessionAuthentication is registered after token authenticators

## 2. Establish and clear Django session on auth flows

- [x] 2.1 Add a view-layer helper to call `django.contrib.auth.login(request, user)` after successful customer auth and verify unit/integration coverage that login sets an authenticated Django session
- [x] 2.2 Wire the helper into `CustomerLoginView` success path without changing the unified JSON envelope; verify existing email login envelope assertions still pass
- [x] 2.3 Wire the same helper into other customer auth success paths that issue the unified envelope (phone OTP verify, Google, Facebook) and verify each still returns `token` plus establishes a Django session
- [x] 2.4 On current-device logout, call `django.contrib.auth.logout(request)` after revoking the current AuthSession/Token; verify cookie-only follow-up requests are unauthenticated and other devices’ AuthSessions remain valid
- [x] 2.5 On logout-all / force logout request path, clear the current Django session as well; verify all AuthSessions are revoked and the browser session is cleared

## 3. Browser session and mobile regression tests

- [x] 3.1 Add browser-session tests: login → session cookie present → `me` succeeds without Authorization header → logout → `me` returns 401 → re-login restores cookie auth
- [x] 3.2 Add concurrent-device tests: mobile Token A remains valid after Chrome login that issues Token B / Django session; Chrome logout does not revoke Token A
- [x] 3.3 Add token-precedence test: Authorization token for user A wins when session cookie is for user B
- [x] 3.4 Run existing customer auth / multi-provider / logout tests (`user_management/tests/test_customer_auth.py` and related) and verify all pass as mobile regression suite

## 4. Documentation

- [x] 4.1 Document browser session + CSRF expectations for Chrome / Browsable API in `user_management/docs/` (frontend or backend) and verify docs state that Flutter continues to use `Authorization: Token <key>` unchanged
- [x] 4.2 Update OpenAPI/`extend_schema` descriptions on login/logout if needed to mention dual auth modes; verify schema generation still succeeds

## 5. Integration verification

- [x] 5.1 Manually or via APIClient cookie jar verify Chrome/Browsable-API-equivalent flow: login, authenticated status, refresh-safe session, logout, re-login
- [x] 5.2 Confirm Flutter-style login (JSON token only + Authorization header) still works end-to-end with no response contract changes
