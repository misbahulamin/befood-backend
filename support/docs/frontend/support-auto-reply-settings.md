# Support Auto Reply Settings (Admin Frontend)

## Summary

Verified-admin singleton settings for Messenger-style delayed Support auto-replies.

- **Base path:** `/api/v1/web/support/auto-reply-settings/`
- **Methods:** `GET`, `PATCH`
- **Auth:** Admin token + verified admin (`IsVerifiedAdmin`)
- **Client header:** `X-Client-Type: web` (recommended)

Timezone for opening/closing hours evaluation at send time: **Asia/Dhaka**.

## Fields

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `is_enabled` | boolean | `true` | Master toggle |
| `open_time` | `HH:MM:SS` | `10:00:00` | Inclusive start of during-hours |
| `close_time` | `HH:MM:SS` | `22:00:00` | Exclusive end of during-hours |
| `delay_minutes` | integer | `5` | Wait after customer message; min `1`, max `1440` |
| `during_hours_template` | string | BeFood during-hours copy | Non-empty when provided |
| `outside_hours_template` | string | BeFood outside-hours copy | Non-empty when provided |
| `during_hours_template_version` | int (read-only) | `1` | Increments only when body text changes |
| `outside_hours_template_version` | int (read-only) | `1` | Increments only when body text changes |
| `timezone` | string (read-only) | `Asia/Dhaka` | Wall-clock for hours selection |
| `updated_at` | RFC3339 | — | Last settings save |

## GET example

```http
GET /api/v1/web/support/auto-reply-settings/
Authorization: Token <admin-token>
X-Client-Type: web
```

```json
{
  "is_enabled": true,
  "open_time": "10:00:00",
  "close_time": "22:00:00",
  "delay_minutes": 5,
  "during_hours_template": "Thank you for contacting BeFood! 💛\n\nHow can we help you today? ...",
  "during_hours_template_version": 1,
  "outside_hours_template": "Thank you for contacting BeFood! 💛\n\nOur official support hours are from 10:00 AM to 10:00 PM. ...",
  "outside_hours_template_version": 1,
  "timezone": "Asia/Dhaka",
  "updated_at": "2026-12-08T04:00:00+00:00"
}
```

## PATCH example

```http
PATCH /api/v1/web/support/auto-reply-settings/
Authorization: Token <admin-token>
Content-Type: application/json
X-Client-Type: web
```

```json
{
  "is_enabled": true,
  "delay_minutes": 7,
  "open_time": "10:00",
  "close_time": "22:00",
  "during_hours_template": "Updated during-hours copy.",
  "outside_hours_template": "Updated outside-hours copy."
}
```

Unchanged template bodies **must not** create a new version. Empty templates and `delay_minutes` outside `1..1440` return validation errors (`400`).

## Permissions

| Caller | GET | PATCH |
| --- | --- | --- |
| Unauthenticated | `401` | `401` |
| Customer | `403` | `403` |
| Verified admin | `200` | `200` |

## UI placement

Add a **Support Auto Reply** section on `/admin/settings` with: enable toggle, open/close time inputs, delay minutes, during/outside textareas, Save.
