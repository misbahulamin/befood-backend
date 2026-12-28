# Registration Attribution

## Quick summary

Captures immutable `mobile_app` / `web_app` registration source (plus optional UTM/device metadata) on pending signup and freezes it onto `UserRegistrationAttribution` when the customer account is created.

| Item | Value |
|------|-------|
| Capture | `POST /user_management/customer/register/` |
| Headers | `X-Client-Type: mobile\|web`, optional `X-Registration-Source: mobile_app\|web_app` |
| Body fields | Optional attribution fields below |
| Storage | `PendingCustomerRegistration` → `analytics.UserRegistrationAttribution` |

## Required vs optional

**Required for registration (unchanged):** `email`, `password`

**Optional attribution (never required):**

| Field | Meaning |
|-------|---------|
| `registration_source` | `mobile_app` or `web_app` (preferred explicit) |
| `utm_source` / `utm_medium` / `utm_campaign` / `utm_term` / `utm_content` | Campaign params |
| `referral_source` | Free-text acquisition label |
| `device_os` | First device OS |
| `app_version` | First app version |
| `browser` | First browser (web) |
| `installation_id` | Client UUID for first install |

## Resolution order

1. Body `registration_source` if `mobile_app` / `web_app`
2. Header `X-Registration-Source`
3. Map `X-Client-Type` (`mobile` → `mobile_app`, `web` → `web_app`)
4. Otherwise store `unknown` (never invent a platform)

## Immutability

- On re-register while pending exists, the earliest non-`unknown` source is kept.
- After verify, `UserRegistrationAttribution.registration_source` cannot change from a known value.

## Example

```http
POST /user_management/customer/register/
Content-Type: application/json
X-Client-Type: mobile

{
  "email": "user@example.com",
  "password": "StrongPassword123",
  "registration_source": "mobile_app",
  "app_version": "1.4.0",
  "device_os": "android"
}
```

After OTP/link verify, admin/product analytics read `registration_source=mobile_app` from `UserRegistrationAttribution`.
