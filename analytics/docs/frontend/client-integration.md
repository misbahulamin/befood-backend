# Flutter / Web Analytics Client Integration

## Primary vs legacy customer surfaces

- **Primary customer app**: Flutter (Android/iOS) and Flutter Web at `https://app.befood.com.bd`.
- **Legacy / secondary**: React customer routes in `befood-frontend` still share `ANALYTICS_EVENTS` and `WebAnalyticsClient` for any remaining live surfaces; do not treat them as the source of truth for new journey instrumentation.
- Admin analytics UI lives in `befood-frontend` (`/admin/user-analytics`) and reads backend web APIs only.

## Ingest

- Single: `POST /api/v1/analytics/events/`
- Batch: `POST /api/v1/analytics/events/batch/` (max 50)
- Optional `Authorization: Token …` after login
- Always send durable `installation_id` (UUID) and `anonymous_id` before login
- Optional `flow_id` for subscription/recharge/test-meal attempt stages; optional `environment`

## Registration attribution

On signup send `registration_source`:

- Flutter → `mobile_app`
- Customer web → `web_app`

Also recommended: `X-Client-Type: mobile|web` and optional UTM / `installation_id`.

## Offline queue

1. Enqueue events locally with client `event_id`
2. Flush batch when online
3. Clear only after success / duplicate ack
4. On `409`, drop conflicting local copy after logging

## Session continuity

- Persist session key + last activity; resume within 30 minutes across restart/refresh without spamming `session_started`.
- On logout / identity switch, mint a new session.

## Flutter module

Implemented in sibling repo `befood_mobile`:

- Module: `lib/analytics/`
- QA / auth checklist: `docs/analytics-qa.md`
- Unit tests: `flutter test test/analytics`

## Shared names

Use `analytics/docs/frontend/event-catalog.md` exactly — Flutter and web constants must match.
Update `event-catalog-status.md` and `screen-feature-inventory.md` when adding call sites.
