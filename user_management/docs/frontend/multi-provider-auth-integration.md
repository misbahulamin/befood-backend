# Multi-Provider Auth — Frontend / Mobile Integration

## Base path

`/user_management/`

Auth header after login: `Authorization: Token <token>`

Browser / Chrome clients also receive a Django session cookie on successful login (email, phone OTP verify, Google, Facebook). Flutter should keep using the Token header. See [browser-session-auth.md](./browser-session-auth.md).

## Unified login / register UX

```text
Pick method
  ├─ Email → POST /customer/email-check/
  │     exists    → password → POST /login/          (no referral)
  │     pending   → resume verify OTP/link           (no referral)
  │     available → referral? → register → verify
  ├─ Google / Facebook → POST /oauth/google|facebook/
  └─ Phone → POST /phone/check-availability/ (context=login)
        phone_exists → OTP login                     (no referral)
        else         → referral? → OTP create/login
```

After any success envelope (or after email verify), if `phone_verification_required === true`:

```text
POST /phone/otp/bind/send/   (Authorization: Token …)
POST /phone/otp/bind/verify/
```

Do **not** use anonymous `/phone/otp/verify/` for a logged-in social/email user needing a phone. Use **bind** endpoints. Backend will bind if an authenticated session hits anonymous verify, but clients must still call bind explicitly.

**Referral:** show input only when the pre-check returns `referral_input_allowed: true` (new email `available`, or new phone `phone_exists=false` on login context). Never show referral on bind, existing login, or after the account already exists.

Existing users without phone: login still succeeds; show a non-blocking phone prompt from the flag.

See also: [customer-identity-mobile-checklist.md](./customer-identity-mobile-checklist.md).

## Endpoints

### Email-first check

`POST /customer/email-check/` `{ "email": "user@example.com" }`

```json
{
  "email": "user@example.com",
  "status": "exists" | "pending" | "available",
  "referral_input_allowed": true
}
```

`referral_input_allowed` is `true` only for `available`.

### Email (existing)

1. `POST /customer/register/` `{ email, password }` → pending (no User yet)
2. Verify via OTP or link → includes `phone_verification_required` + existing `message`
3. `POST /login/` `{ email, password, device_token?, platform? }`

### Phone check (before OTP)

`POST /phone/check-availability/` `{ "phone": "017…", "context": "login" | "bind" }`

- Login: `phone_exists`, `referral_input_allowed` (`true` only when phone is new).
- Bind: requires auth; `referral_input_allowed` always `false`.

### Phone OTP (anonymous create-or-login)

1. `POST /phone/otp/send/` `{ "phone": "01712345678" }`  
   Also accept `+8801712345678` / `8801712345678`.
2. `POST /phone/otp/verify/` `{ "phone", "otp", "device_token?", "platform?", "referral_code?" }`  
   → unified envelope; creates phone-only account **only if phone unknown**.  
   Referral applies only on create + mobile client type. Existing phone → login; referral ignored.

Rate limits: `429` with `code` `OTP_COOLDOWN` or `OTP_RATE_LIMITED`.

### Authenticated phone bind

Requires `Authorization: Token <token>`.

1. `POST /phone/otp/bind/send/` `{ "phone" }`
2. `POST /phone/otp/bind/verify/` `{ "phone", "otp", "device_token?", "platform?" }`

`409` + `code: PHONE_CONFLICT` if phone belongs to another customer.

### Google

`POST /oauth/google/` `{ "id_token": "<Google ID token>", "device_token?", "platform?" }`

### Facebook

`POST /oauth/facebook/` `{ "access_token": "<FB user token>", "device_token?", "platform?" }`

### Logout

| Endpoint | Behavior |
|----------|----------|
| `POST /logout/` | Current device/session only. Body optional: `{ "device_token" }` to deactivate that FCM token. |
| `POST /logout-all/` | All sessions + all FCM tokens for the user. |

### Me

`GET /me/` — requires valid token. Includes:

- `phone_verification_required` — **soft** prompt to bind phone (true when phone not verified, even if email already verified)
- `verification_status` — same shape as auth success; use **`identity_verified`** for hard feature gates

Tokens do **not** idle-expire.

**Hard vs soft (critical):**

| Flag | Gate type | Client action |
|------|-----------|---------------|
| `verification_status.identity_verified` | Hard | If `false` → block wallet / subscribe / orders; show identity Bangla toast |
| `phone_verification_required` | Soft | Prompt phone bind only; **do not** block Confirm Recharge when `identity_verified` is true |
| `is_email_verified` / `is_phone_verified` | Display | Never require **both** (`AND`) for access |

Identity rule: **email OR phone OR Google OR Facebook** — never email AND phone.

## Unified success envelope (all methods)

Required top-level keys:

- `token`
- `user`
- `customer_profile`
- `device_token_status` — `{ "status": "bound" | "omitted" | "failed", ... }`
- `auth_provider` — `email` | `phone` | `google` | `facebook`
- `phone_verification_required` — boolean
- `verification_status` — see below
- `groups`
- `onboarding_completion`
- `location_confirmation`

### `verification_status`

```json
{
  "email_verified": false,
  "phone_verified": true,
  "google_verified": false,
  "facebook_verified": false,
  "identity_verified": true
}
```

Use **`identity_verified`** to decide whether the customer may use gated features (orders, subscriptions, wallet). Do **not** require `email_verified` for phone / Google / Facebook users. Do **not** require `phone_verified` for email-verified users. Do **not** hard-block features solely because `phone_verification_required` is true.

Phone-only / social users may have blank `user.email`. Use `phone_verification_required` only for **soft bind UX**, not as a substitute for `identity_verified`.

Onboarding treats phone as complete only when verified (`is_phone_verified`).

## Feature access (identity gate)

Authenticated customer APIs that previously required email verification now require **any** verified identity (`identity_verified`).

| English API detail (example) | Suggested Bangla UI |
|------------------------------|---------------------|
| `Identity verification is required before placing an order.` | আপনার অ্যাকাউন্ট যাচাই সম্পন্ন হয়নি। দয়া করে একটি যাচাইকৃত মাধ্যম দিয়ে অ্যাকাউন্ট নিশ্চিত করুন। |

Email verification UI / resend remains only for the **email** ownership flow — not as a universal block after phone or social login.

Guest service-area / location checks stay public and are **not** blocked by identity verification.

## Device token tips

- Pass `device_token` + `platform` (`android`|`ios`|`web`) on any auth success path to upsert FCM.
- Soft-fail: login still succeeds if FCM upsert fails; inspect `device_token_status`.
- Multiple devices stay active until logout-all or per-token deactivate.
- On current logout, send the same FCM token you registered if you want push stopped on that device only.

## Backward compatibility

- Additive fields only; ignore unknown fields safely on older clients.
- Deploy does **not** invalidate existing tokens or force logout.
- Email verify still returns the original `message` string plus new fields.
- Email verification remains for ownership / recovery / messaging; feature access uses `identity_verified`.

## Errors

- `400` — validation / invalid OTP / invalid OAuth token
- `401` — missing/revoked token on protected routes
- `409` — social provider id already linked (`SOCIAL_CONFLICT`) or phone owned elsewhere (`PHONE_CONFLICT`)
- `429` — phone OTP cooldown / hourly cap
