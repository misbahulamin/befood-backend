# Browser Session Auth (Chrome / Browsable API)

## Summary

Customer login success now establishes a **Django session cookie** in addition to the existing unified JSON auth envelope (`token`, `user`, …). Chrome and DRF Browsable API can stay authenticated via the cookie. **Flutter mobile is unchanged**: keep sending `Authorization: Token <key>` from the login body.

## Dual auth modes

| Client | How to authenticate | Notes |
|--------|---------------------|--------|
| Flutter / mobile | `Authorization: Token <key>` | Primary contract; ignore `Set-Cookie` |
| Chrome / Browsable API | Session cookie after login | Cookie-authenticated **unsafe** methods need CSRF |
| Both present | Token header wins | Conflicting cookie is ignored for identity |

Authentication class order (server): AuthSession → Token → Session.

## Integration steps (browser)

1. `POST /user_management/login/` (or phone OTP verify / Google / Facebook) with credentials.
2. Expect `200` JSON envelope **and** a session cookie (`sessionid` by default).
3. Subsequent same-origin requests can omit `Authorization` if the cookie is sent (`credentials: 'include'` for cross-origin XHR when allowed).
4. For `POST`/`PUT`/`PATCH`/`DELETE` with cookie auth only, send CSRF (`X-CSRFToken` matching the CSRF cookie). Browsable API already does this.
5. `POST /user_management/logout/` clears the Django session and revokes the **current** AuthSession when a Token header is presented. Other devices stay signed in.
6. `POST /user_management/logout-all/` revokes all AuthSessions and clears the current Django session.

## Flutter (unchanged)

```http
POST /user_management/login/
Content-Type: application/json

{ "email": "user@example.com", "password": "…" }
```

```json
{
  "token": "<opaque>",
  "user": { "id": 1, "email": "…", "first_name": "", "last_name": "" },
  "customer_profile": { },
  "device_token_status": { "status": "omitted" }
}
```

```http
GET /user_management/me/
Authorization: Token <opaque>
```

Do not switch Flutter to cookie auth unless product explicitly requires it.

## Local HTTP cookies

Local/DEBUG settings use `SESSION_COOKIE_SECURE = False` and `CSRF_COOKIE_SECURE = False` so Chrome can store cookies on `http://localhost`. Production keeps secure cookies (`True`).

## Target clients

- Web / Chrome / Browsable API: session cookie + CSRF for unsafe methods
- Mobile: Token header only
