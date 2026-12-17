# Proposal

## Why

BeFood cannot yet answer product questions such as where customers register (mobile vs web), how often they return, which features they use, or when installations go inactive or likely uninstall. Existing domain analytics (search, geo, churn, customer order/wallet history) do not form a first-party, cross-platform product analytics system, so retention and growth decisions lack a shared activity source of truth.

## What Changes

- Add a centralized **product analytics event pipeline** (ingest API, validation, idempotency, anonymous→user linking, client vs authoritative server events) shared by Flutter, customer web, and backend business hooks.
- Persist immutable **registration attribution** (`mobile_app` / `web_app` plus acquisition metadata) separately from current usage platform.
- Track **device installations**, sessions, screen/page views, and engagement metrics (DAU/WAU/MAU, retention, feature usage, conversion funnels) with aggregated tables for dashboard performance.
- Model **installation lifecycle states** (active / inactive / possibly_uninstalled / confirmed_removal / unknown) without treating FCM invalid tokens as confirmed uninstalls.
- Add verified-admin **User Analytics dashboard APIs** (KPIs, charts, filters, CSV export) and an **individual customer activity/analytics profile** surface.
- Integrate Flutter and customer web clients with durable installation IDs, offline event queues, and a shared event catalog; keep analytics failures from breaking core business transactions.
- Document event catalog, APIs, privacy/retention rules, and migrations/tests across backend, admin frontend, and mobile.

## Capabilities

### New Capabilities

- `user-activity-event-collection`: Secure single/batch event ingest, schema validation, idempotency, anonymous support, privacy redaction, and authoritative server-side business event emission without duplicate analytics rows.
- `user-registration-attribution`: Immutable original registration source/platform and acquisition fields (UTM/referral when present), distinct from current usage platform.
- `user-device-installation-lifecycle`: Stable installation IDs, multi-device installs, last-seen/activity, and uninstall/removal signal states with source and detection dates.
- `user-engagement-metrics`: Analytics sessions (inactivity timeout), meaningful-activity DAU/WAU/MAU, retention/cohort definitions, and scheduled aggregations for dashboards.
- `admin-product-analytics`: Verified-admin overview, registration/platform/install/engagement/feature/funnel/retention analytics APIs with period comparisons, filters, and CSV export.
- `admin-customer-product-activity`: Per-customer registration/usage/device/business-activity summaries and chronological product-activity timeline for admin CRM.
- `user-activity-tracking-client-docs`: Shared event naming, Flutter/web integration, offline queue, and privacy constraints for client implementers.

### Modified Capabilities

- `deferred-customer-registration`: Capture and freeze registration attribution when a pending registration is created and when the verified customer account is materialized.
- `customer-simplified-registration`: Accept optional registration/platform attribution inputs on registration start without changing the email/password-only required field set.
- `admin-customer-history`: Extend the composed customer activity surface so admins can access product-analytics timeline/summary data alongside existing domain history (order/meal/wallet), without inventing events that did not occur.
- `auth-identity-client-contract`: Require clients to send registration/usage platform context on signup and to reuse the shared analytics event contract after auth so mobile/web identity stays one customer account.

## Impact

- **Backend (`befood-backend`)**: New analytics models/services/APIs (likely a dedicated Django app), migrations/indexes, registration attribution fields or related model, management-command/cron aggregation jobs (project has managed cron, not Celery), hooks from registration/subscription/wallet/meal delivery for server events, admin permissions, OpenAPI + `docs/backend` + `docs/frontend`.
- **Admin frontend (`befood-frontend`)**: New User Analytics section (brand colors `#FFD100` / `#1C1A17` / `#FDFCF8`), reusing existing admin chart/filter/CSV patterns (e.g. churn/geo analytics); customer detail Activity/Analytics tab enrichment.
- **Flutter (`befood_mobile`)**: First-party analytics client (no `firebase_analytics` today—only FCM); installation UUID, lifecycle/session/screen tracking, offline queue via local storage, shared event names.
- **Customer web (`app.befood.com.bd` / frontend customer surface)**: Parallel page/session/feature tracking and anonymous linking.
- **Existing systems**: Reuse `DeviceToken` for push only; treat invalid FCM as a weak removal signal into installation lifecycle. Do not overload `UserActivityLog` or `AuthSession` as product analytics. Keep `search-analytics` scoped to search demand. Analytics must not block registration, recharge, subscription, or meal delivery.
