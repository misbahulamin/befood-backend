# Tasks

## 1. Analytics app scaffold and data model

- [x] 1.1 Create Django app `analytics` (or `product_analytics`), register in `INSTALLED_APPS`, and verify the app loads in Django checks
- [x] 1.2 Add models for activity events, device installations, analytics sessions, registration attribution, and daily aggregates with indexes/`event_id` uniqueness, then verify migrations apply cleanly
- [x] 1.3 Add model/unit tests for installation status enums and write-once registration source guard; verify tests pass

## 2. Registration attribution (backend)

- [x] 2.1 Extend pending registration + customer creation to store and freeze `mobile_app`/`web_app` attribution; verify deferred-registration tests cover copy-on-verify
- [x] 2.2 Accept optional attribution fields on customer register without requiring profile fields; verify simplified-registration tests still pass with email/password only
- [x] 2.3 Document attribution fields/headers in `user_management` or `analytics` backend docs and verify examples match serializers

## 3. Event ingest and identity linking

- [x] 3.1 Implement event catalog allowlist, privacy strip/reject rules, timestamp validation, and single/batch ingest services; verify unit tests for reject/idempotency/`409` conflict
- [x] 3.2 Expose `/api/v1/analytics/events/` and batch endpoints with auth-optional anonymous support and rate limiting; verify API tests for success, validation, duplicate, and `429`
- [x] 3.3 Implement anonymous_id → user linking on authenticated ingest; verify link test does not create a second customer
- [x] 3.4 Update installation and analytics session side effects on ingest (30-minute timeout setting); verify session extend vs new-session tests
- [x] 3.5 Write OpenAPI + `analytics/docs/backend/event-ingest.md`; verify documented request/response examples match tests

## 4. Server-authoritative business events

- [x] 4.1 Emit analytics events from registration completed, login success (where appropriate), subscription lifecycle, wallet recharge/payment outcomes, and meal delivered without failing domain transactions; verify try/log isolation tests
- [x] 4.2 Deduplicate client vs server business events via shared idempotency/business keys; verify duplicate-suppression tests
- [x] 4.3 Document server-authoritative event names in the event catalog section of docs; verify catalog marks those events as server-owned

## 5. Installation lifecycle and weak uninstall signals

- [x] 5.1 Implement installation upsert by `installation_id` and status transitions for active/inactive/possibly_uninstalled/confirmed_removal/unknown; verify multi-device and immutability-of-confirmed-date tests
- [x] 5.2 Wire FCM invalid/unregistered handling to `possibly_uninstalled` only (never confirmed alone) with `removal_signal_source`; verify signal-strength tests
- [x] 5.3 Document uninstall signal policy in backend docs; verify docs state FCM invalid ≠ confirmed removal

## 6. Engagement aggregates and cron

- [x] 6.1 Define meaningful-activity flags in the catalog and implement DAU/WAU/MAU/retention aggregate builders; verify unit tests exclude token-refresh-only activity
- [x] 6.2 Add management command(s) for daily aggregation and wire managed cron installer/wrapper scripts; verify installer references and dry-run command succeed
- [x] 6.3 Document aggregation schedule and metric definitions; verify docs match code defaults (30-minute session timeout, Asia/Dhaka periods)

## 7. Admin product analytics APIs

- [x] 7.1 Implement verified-admin overview KPI endpoint with previous-period comparison; verify permission and KPI shape tests
- [x] 7.2 Implement registration, platform, installation, engagement, feature usage, funnel, and retention endpoints with allowlisted filters; verify filter rejection and funnel drop-off fixtures
- [x] 7.3 Implement CSV export for allowlisted datasets; verify export content and auth tests
- [x] 7.4 Add OpenAPI + `analytics/docs/frontend/admin-user-analytics.md`; verify paths/params match routes

## 8. Admin per-customer product activity APIs

- [x] 8.1 Implement customer product-analytics summary and installations endpoints by `public_id`; verify `404`/permission tests
- [x] 8.2 Implement paginated product activity timeline; verify chronological order and sensitive-field exclusion tests
- [x] 8.3 Extend admin customer history activity surface (or documented sibling) to include product events; verify combined feed tests and docs update

## 9. Admin frontend User Analytics dashboard (`befood-frontend`)

- [x] 9.1 Add User Analytics routes/nav and API client modules consuming overview + section endpoints; verify TypeScript build/types for new modules
- [x] 9.2 Build overview KPI cards and section charts (registration, platform, install, engagement, feature, funnel, retention) using brand colors and Recharts patterns; verify page renders with mocked API fixtures
- [x] 9.3 Add dashboard filters (presets + custom range, platform, user segments) and CSV export actions; verify filter query wiring tests or Story/manual checklist recorded in frontend docs
- [x] 9.4 Document admin UI usage in frontend docs linked from backend frontend-docs; verify route names match `routes.ts`

## 10. Admin customer profile Activity/Analytics tab (`befood-frontend`)

- [x] 10.1 Add/extend customer detail Activity or Analytics tab for product summary, devices, and timeline; verify tab loads with customer `public_id` fixtures
- [x] 10.2 Show immutable registration source vs current platform clearly in UI; verify copy/fields against API types

## 11. Flutter analytics client (`befood_mobile`)

- [x] 11.1 Add analytics module with durable `installation_id`, event enqueue, batch flush, and privacy denylist; verify unit tests for ID stability and queue clear-after-success
- [x] 11.2 Track app lifecycle, session, screen views, and key feature events with shared event names; verify widget/unit tests for critical emitters
- [x] 11.3 Send `mobile_app` registration attribution on signup and attach auth + anonymous/installation IDs after login; verify auth-flow tests or documented QA script
- [x] 11.4 Follow/update mobile integration notes from client docs; verify offline→online flush behavior in tests

## 12. Customer web analytics client (`befood-frontend` customer app)

- [x] 12.1 Add web analytics client for page/session tracking, anonymous_id, and batch ingest; verify unit tests for queue/idempotent event_id
- [x] 12.2 Send `web_app` registration attribution and post-login linking identifiers; verify registration/login integration tests or QA checklist
- [x] 12.3 Track key package/subscription/wallet/navigation events with shared names; verify event name constants match Flutter catalog

## 13. Client documentation and privacy

- [x] 13.1 Publish shared event catalog + Flutter/web integration docs under `analytics/docs/frontend/`; verify both platforms reference identical event names for comparable metrics
- [x] 13.2 Document retention defaults, admin RBAC, and Privacy Policy update notes for product/legal; verify retention settings exist and are referenced in docs

## 14. Integration validation

- [x] 14.1 Run backend analytics + registration attribution test suite and verify all related tests pass
- [x] 14.2 Execute end-to-end checklist: mobile vs web registration source immutability, cross-platform same account, session timeout, DAU meaningful activity, duplicate business events, FCM not confirmed uninstall, dashboard filters/CSV; verify results recorded in implementation notes

## Workflow follow-up

- Archive this change after review when implementation is complete (`/opsx-archive`).
- Confirm Privacy Policy / legal copy updates outside the codebase if required by product.
