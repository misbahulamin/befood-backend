# Analytics Event Ingest

## Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/api/v1/analytics/events/` | Optional Token | Single event |
| POST | `/api/v1/analytics/events/batch/` | Optional Token | Batch (max 50) |

Rate limits: anonymous `60/min`, authenticated `120/min` → `429` when exceeded.

## Required fields

| Field | Type | Notes |
|-------|------|-------|
| `event_id` | UUID | Client-generated idempotency key |
| `event_name` | string | Must be catalog-allowlisted |
| `platform` | enum | `mobile_app`, `web_app`, `android`, `ios`, `web`, `unknown` |
| `occurred_at` | RFC 3339 | Rejected if too far in the future (default skew 300s) |

## Optional fields

`properties`, `anonymous_id`, `installation_id`, `business_key`, `event_source`, `app_version`, `os_name`, `os_version`, `device_type`, `browser`, `flow_id`, `environment`.

| Field | Notes |
|-------|-------|
| `flow_id` | Optional attempt id (subscription/recharge). Also accepted inside `properties.flow_id`. |
| `environment` | `development` \| `staging` \| `production` (blank allowed). Used to keep local noise out of production admin reports. |

### Privacy: reject vs strip

Sensitive property keys (`password`, `otp`, `token`, `pin`, chat bodies, raw email/phone, full address, `payment_number`, etc.) are **rejected** by default (`ANALYTICS_REJECT_SENSITIVE_PROPERTIES=true` → HTTP `422`). When that setting is `false`, forbidden keys are **stripped** and the rest of the event may still be stored. Never send payment numbers on `payment_number_copied` — use `copied_label` only.

Per-event property allowlists drop unknown keys (non-sensitive) without failing the event.

## Idempotency

- Same `event_id` + same payload fingerprint → `200` with `duplicate: true`
- Same `event_id` + different fingerprint → `409`
- Non-empty `business_key` already stored → treated as duplicate (server/client dedupe)

## Examples

### Single event (201)

```http
POST /api/v1/analytics/events/
Content-Type: application/json

{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "event_name": "screen_view",
  "platform": "android",
  "occurred_at": "2026-12-11T12:00:00Z",
  "anonymous_id": "anon-abc-123",
  "installation_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "properties": {"screen": "home"}
}
```

```json
{
  "event_id": "550e8400-e29b-41d4-a716-446655440000",
  "created": true,
  "duplicate": false
}
```

### Batch

```http
POST /api/v1/analytics/events/batch/
Content-Type: application/json

{ "events": [ { "...same as single..." } ] }
```

Response includes `accepted`, `duplicates`, `errors`, and counts.

## Identity linking

When an authenticated customer posts with `anonymous_id`, prior anonymous events/installations/sessions for that id are linked to the customer. Linking never creates a second `User`/`CustomerProfile`.

## Sessions

Meaningful events (`counts_as_active`) extend an open analytics session within `ANALYTICS_SESSION_TIMEOUT_MINUTES` (default 30). Idle beyond timeout starts a new session. This is separate from `AuthSession`.

## Server-authoritative events

These are emitted by backend domain services (try/log; never fail commerce) and deduped via `business_key`:

- `registration_completed` → `registration:{user_id}:completed`
- `login_success` (unique per login)
- `subscription_completed` / `subscription_cancelled`
- `wallet_recharge_success` / `wallet_recharge_failed`
- `payment_success` / `payment_failed`
- `meal_delivered` / `first_meal_payment`

See `analytics/docs/frontend/event-catalog.md` for the full shared catalog (includes
`package_card_impression`, `subscribe_clicked`, recharge funnel stages, meal/test/guest,
inbox/support, and profile events).
