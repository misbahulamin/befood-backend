# Design

## Context

See `proposal.md` for motivation. Today BeFood has domain analytics (search, geo matrix, churn, test-meal conversion, customer order/wallet history) but no first-party product analytics spine. Relevant existing pieces:

- `CustomerProfile` / `PendingCustomerRegistration` have no immutable registration source.
- `DeviceToken` (FCM) supports multi-device push; it is not an installation analytics entity.
- `UserActivityLog` is a thin audit-style log, unsuitable as the product event store.
- `AuthSession` is auth-token session management (no idle logout) and must stay separate from analytics sessions.
- Background work uses **managed cron + management commands**, not Celery.
- Admin frontend already uses verified-admin APIs, Recharts, date-range filters, and CSV download patterns (e.g. churn).
- Flutter has `firebase_messaging` + `shared_preferences` but **no** `firebase_analytics`.
- Customer web lives alongside admin in `befood-frontend` (`app.befood.com.bd`).

## Goals / Non-Goals

**Goals:**

- Introduce a dedicated analytics domain (models, ingest, aggregations, admin read APIs) that Flutter, web, and server hooks share.
- Keep registration attribution immutable and distinct from current platform usage.
- Make uninstall/removal states honest (signal strength explicit).
- Keep ingest and dashboard paths fast enough that core commerce is unaffected.
- Document client contracts so mobile/web event names stay aligned.

**Non-Goals:**

- Replacing Firebase Crashlytics / marketing tools; this is first-party product analytics.
- Storing chat bodies, payment credentials, or raw PII in event properties.
- Treating FCM invalid tokens as confirmed uninstall.
- Rewriting existing search-analytics or geo-analytics products into this system.
- Introducing Celery solely for this feature (use sync light writes + cron aggregations unless ops later standardizes a worker).

## Decisions

### 1. New Django app `analytics` (name may be `product_analytics` if collision)

**Choice:** New app owning `UserActivityEvent`, `UserDeviceInstallation`, `UserSession` (analytics), `UserRegistrationAttribution` (or 1:1 extension model), daily aggregate tables, ingest services, admin serializers/views, docs.

**Why:** Keeps high-volume writes out of `user_management`/`orders` models while still FK’ing to `User`/`CustomerProfile`.

**Alternatives:** Extend `user_management` only (too crowded); use only external SaaS (fails first-party / admin CRM requirement).

### 2. Registration attribution model

**Choice:** Dedicated `UserRegistrationAttribution` 1:1 with `CustomerProfile` (or user), populated from pending registration at account creation. Fields: `registration_source` (`mobile_app`|`web_app`), timestamps, optional UTM/referral, first device/browser snapshot. Source is write-once (DB constraint / service guard).

**Why:** Avoids bloating `CustomerProfile` with campaign fields and makes immutability explicit.

**Alternatives:** Columns on `CustomerProfile` (simpler but noisier); overwriteable JSON (too easy to mutate).

Pending registration stores the same attribution payload until verify copies it.

### 3. Event ingest path

**Choice:**

- `POST /api/v1/analytics/events/` and `POST /api/v1/analytics/events/batch/` (exact paths documented under `/api/v1/`).
- Auth: optional Token for logged-in customers; anonymous allowed with `anonymous_id` + rate limits.
- Validate against an allowlisted event catalog in code.
- Unique constraint on `event_id`; conflict fingerprint for idempotency.
- Persist synchronously in a short transaction; update session/installation side effects in the same service with tight queries.
- Server emitters call the same service with `event_source=server` and stable business idempotency keys (`subscription:{id}:completed`, etc.).

**Why:** Matches existing DRF style; avoids inventing a message bus before volume proves need.

**Alternatives:** Always-async queue (no Celery today); write-only to object storage (bad for admin CRM joins).

### 4. Meaningful activity & sessions

**Choice:** Catalog marks events as `counts_as_active` (screen/page views, explicit feature actions, login success, etc.). Token refresh / push receive alone are not active. Analytics session timeout default **30 minutes**, configurable via settings/env. Distinct from `AuthSession` idle policy.

### 5. Installation lifecycle vs DeviceToken

**Choice:** `UserDeviceInstallation` is analytics truth for install/uninstall states. `DeviceToken` remains push-only. FCM invalid/unregistered handlers may set `possibly_uninstalled` + `removal_signal_source=fcm_invalid` and never `confirmed_removal` alone.

### 6. Aggregations via managed cron

**Choice:** Management commands (e.g. `aggregate_user_analytics_daily`) installed through existing `scripts/cron/install_managed_cron.sh` pattern. Aggregates feed overview KPIs, DAU/WAU/MAU, feature counts, funnel stage counts. Admin APIs read aggregates first; raw events only for per-customer timelines and narrow investigations.

### 7. Admin API & frontend

**Choice:** Web-only verified-admin routes under `/api/v1/web/analytics/...` plus customer-scoped `/api/v1/web/customers/{public_id}/product-analytics/...`. Frontend: new sidebar “User Analytics” using brand colors and Recharts/CSV patterns from churn/geo pages; customer detail gains/extends Activity or Analytics tab consuming the product-analytics endpoints.

### 8. Client SDKs (lightweight)

**Choice:** In-repo analytics modules (Flutter + web) with shared event name constants, local queue (`shared_preferences` / IndexedDB or equivalent), batch flush, installation UUID persistence. No mandatory Firebase Analytics dependency for v1.

### 9. Privacy & retention

**Choice:** Ingest-time deny/strip list for sensitive keys; retention policy settings for raw events vs aggregates (e.g. raw N days/months, aggregates longer); admin RBAC via existing verified-admin gates. Privacy Policy content update called out in tasks/docs, not as a code-only change.

### 10. Implementation phasing (same change, ordered delivery)

Although this is one OpenSpec change, implementation tasks are ordered:

1. Models + attribution + ingest + server hooks for core business events  
2. Aggregations + admin overview/registration/platform APIs  
3. Admin dashboard UI + customer profile tab  
4. Flutter + web client integration + offline queue  
5. Funnel/retention polish, CSV, docs, uninstall signal wiring  

Specs remain the full behavior contract; phasing does not drop requirements.

## Risks / Trade-offs

- **[High event volume slows DB]** → Batch client flush, indexes on `(occurred_at)`, `(user_id, occurred_at)`, unique `event_id`, daily aggregates, consider partitioning later if needed.
- **[Duplicate business events from client + server]** → Shared idempotency/business keys; catalog marks server-authoritative events.
- **[False uninstall reporting]** → Explicit status enum; UI copy separates possible vs confirmed.
- **[Analytics outage breaks checkout]** → Server emit wrapped in try/log; never raises out of payment/subscription transactions.
- **[Attribution missing on old clients]** → Document required client fields; temporary `unknown` only if product accepts—prefer reject on new app versions once rolled out.
- **[Repo-local OpenSpec vs multi-repo code]** → Backend change owns specs; frontend/mobile work tracked in tasks with paths outside this repo—implementers must apply those repos in the same initiative.

## Migration Plan

1. Ship migrations for analytics tables + attribution; backfill registration source as `unknown` or null for historical customers (dashboard filters treat historical separately)—do not invent `mobile_app`/`web_app` for past users.
2. Deploy ingest APIs behind feature flag if available; enable server emitters gradually.
3. Install daily aggregation cron; backfill aggregates from raw events for a short recent window if needed.
4. Release admin APIs/UI read-only first, then client SDKs.
5. Rollback: disable client flush + admin routes; leave tables in place (no destructive drop on rollback). Server emitters gated off without reversing commerce migrations.

## Open Questions

- Exact raw-event retention window (product/legal)—default proposal 180 days raw / longer aggregates until confirmed.
- Whether historical customers remain `unknown` forever or a one-time heuristic backfill is desired later (out of v1 automatic scope).
