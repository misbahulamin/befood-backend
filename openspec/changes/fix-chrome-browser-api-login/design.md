# Design

## Context

See `proposal.md` for motivation. Observed architecture:

- Customer login (`CustomerLoginView`) returns JSON from `get_login_response` → `build_customer_auth_response`, which issues an `AuthSession` key as `token`.
- `django.contrib.auth.login` is imported in `user_management/api/views.py` but never called.
- `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']` lists only `AuthSessionAuthentication` and DRF `TokenAuthentication` — no session authenticator.
- `core/authentication.SessionAuthenticationWithoutCSRF` exists but is unused.
- `SESSION_COOKIE_SECURE = True` and `CSRF_COOKIE_SECURE = True` are set in `core/settings/base.py` (also for local HTTP), so Chrome will refuse to store those cookies on `http://localhost`.
- Flutter mobile authenticates with `Authorization: Token <key>` and must keep the same endpoint, envelope, and token format.

## Goals / Non-Goals

**Goals:**

- Dual-mode auth: Token/AuthSession for mobile; Django session cookie for Chrome / Browsable API.
- Establish Django session on successful customer auth without changing the login JSON contract.
- Clear Django session on current logout; keep other devices’ AuthSessions intact.
- Make local HTTP cookie storage work in Chrome; keep secure cookies in production HTTPS.
- Regression tests proving mobile token login and header auth still work.

**Non-Goals:**

- Replacing AuthSession with JWT or cookie-only auth for mobile.
- Changing admin or deliveryman login contracts unless required for shared settings.
- Building a new browser SPA login UI.
- Changing CSRF middleware globally off; prefer correct session+CSRF behavior for cookie clients.
- Cross-subdomain SSO redesign beyond existing CORS / CSRF trusted origins.

## Decisions

### 1. Establish Django session on customer auth success (not only email login)

**Choice:** After a successful customer auth that already issues an AuthSession (email login, and other customer success paths that return the unified envelope: phone OTP verify, Google, Facebook), call `django.contrib.auth.login(request, user)` so a session cookie is set.

**Rationale:** Browsers ignore JSON tokens unless the client stores them; Browsable API and cookie clients need `request.user` via Django session. Calling login on all customer success paths keeps Chrome behavior consistent. Mobile clients ignore `Set-Cookie` and keep using the token body.

**Alternatives considered:**

- Email-login only → incomplete for OAuth/phone browser flows.
- Set custom cookie with the AuthSession key → duplicates AuthSession semantics and complicates CSRF/logout.
- Require browser clients to send `Authorization` from localStorage → does not fix Browsable API and is not automatic Chrome “login state.”

### 2. Authentication class order

**Choice:** Keep AuthSession then Token first; append standard DRF `SessionAuthentication` last:

```python
'DEFAULT_AUTHENTICATION_CLASSES': [
    'user_management.authentication.AuthSessionAuthentication',
    'rest_framework.authentication.TokenAuthentication',
    'rest_framework.authentication.SessionAuthentication',
]
```

**Rationale:** Token-first preserves mobile behavior when both header and cookie are present. Standard `SessionAuthentication` enforces CSRF on unsafe methods for cookie auth, which is the correct browser security model.

**Alternatives considered:**

- Reuse `SessionAuthenticationWithoutCSRF` → easier for SPA POSTs without CSRF headers, but weakens cookie-auth CSRF protection; reject as default.
- Session-only for “web” via `X-Client-Type` → adds branching and still needs session establishment on login.

### 3. Logout clears Django session without revoking other AuthSessions

**Choice:** In `LogoutView` (current device), after revoking the current AuthSession/Token as today, call `django.contrib.auth.logout(request)` when a Django session is active. Do **not** revoke all AuthSessions. `LogoutAllView` / `force_logout_user` continue to revoke all AuthSessions; also clear the current Django session on that request.

**Rationale:** Matches concurrent browser + mobile requirement and existing “logout current leaves other devices active” rule.

### 4. Cookie Secure flags for local vs production

**Choice:** In `base.py` (DEBUG / local default), set `SESSION_COOKIE_SECURE = False` and `CSRF_COOKIE_SECURE = False` (or gate with `DEBUG` / env). Keep `True` in `prod.py` for HTTPS.

**Rationale:** Chrome will not persist `Secure` cookies on `http://localhost`, which blocks browser session establishment during local API testing even after calling `django.login`.

### 5. Centralize “establish browser session” helper

**Choice:** Small helper (e.g. in `auth_session` or a thin view helper) that wraps `django.contrib.auth.login` with a fixed backend string if needed, called from customer auth success views after building the response payload. Keep token issuance in `build_customer_auth_response` unchanged so the JSON contract stays stable.

**Rationale:** Avoid scattering login calls with inconsistent backends; keep services free of `Request` where possible by calling the helper from the view layer with `request` + `user`.

### 6. CSRF for cookie clients

**Choice:** Document that cookie-authenticated unsafe requests must send CSRF (`X-CSRFToken` / form) as Django/DRF expect. Browsable API already does this. Flutter mobile continues to use Token auth and remains CSRF-exempt for those header-authenticated requests.

**Rationale:** Enabling session auth without CSRF would create a CSRF hole for any cookie session.

## Risks / Trade-offs

- **[Risk] CSRF failures for web SPAs using cookies** → Mitigation: document CSRF + credentials; keep Token auth as primary for Flutter (including Flutter Web if it already stores the token header).
- **[Risk] Accidental AuthSession revocation of mobile on browser logout** → Mitigation: only revoke `request.auth` when it is the current AuthSession; logout Django session separately; tests for concurrent devices.
- **[Risk] Changing Secure cookie defaults breaks HTTPS-behind-proxy misconfig in “base” deploys** → Mitigation: only relax Secure in DEBUG/local; production settings stay Secure.
- **[Risk] Session fixation** → Mitigation: `django.contrib.auth.login` cycles the session key on login by default.
- **[Trade-off] Dual auth modes increase surface area** → Accepted; required for Chrome without regressing mobile.

## Migration Plan

1. Deploy settings + authentication class + login/logout session wiring together.
2. No DB migration expected (Django sessions already enabled).
3. Rollback: remove SessionAuthentication from defaults and stop calling `django.login` / `logout`; mobile token path unaffected.
4. Clients: Flutter no change; Chrome/Browsable API gain session automatically after login.

## Open Questions

- None material for implementation; Flutter Web, if any, may continue using Token headers rather than cookies — either mode must work under the dual-auth design.
