# Tasks

## 1. Backend catalog, privacy, and ingest foundations

- [x] 1.1 Expand `analytics/catalog.py` with the full journey allowlist (lifecycle, auth, home, package, subscription, wallet/recharge, meal, test/guest, inbox/support, profile, engagement) plus categories, server-authoritative flags, and property allowlists; verify unknown names still reject and new names accept via ingest unit tests
- [x] 1.2 Extend privacy denylist (payment numbers, PIN, chat content, full address) and document reject-vs-strip behavior; verify sensitive-property tests pass
- [x] 1.3 Support `flow_id` / environment on ingest payloads (store + index as needed) without breaking existing clients; verify serializer/ingest tests for optional fields
- [x] 1.4 Update OpenAPI + `analytics/docs/backend/event-ingest.md` / frontend event catalog docs for new events and ownership; verify docs list at least package impression, subscribe click, and recharge funnel events

## 2. Funnel engine and engagement query correctness

- [x] 2.1 Fix `build_funnel_analytics` so first-stage user count 0 yields null/N/A conversion-from-first (never 100% substitution); verify admin API funnel tests cover the zero-first case
- [x] 2.2 Implement named funnel definitions (acquisition, subscription, recharge, test-meal) with required vs optional stages, unique users vs attempts, abandonment via incomplete `flow_id` within documented conversion window (default 24h); verify multi-funnel service/API tests
- [x] 2.3 Confirm DAU/WAU/MAU unique-user semantics and expose `last_aggregated_at` / user-days separation where needed; verify aggregation/admin overview tests

## 3. Admin analytics APIs (explorer, packages, screens, segments)

- [x] 3.1 Add paginated Event Explorer API over raw events with allowlisted filters (customer, event name/category, platform, date range, app version, session id, flow id, source, environment) and safe property summaries; verify permission, filter rejection, and pagination tests
- [x] 3.2 Add package performance and screen/navigation analytics query APIs (impressions, views, conversion rates, scroll depth, previous/next screens); verify API tests with seeded events
- [x] 3.3 Expand filter allowlist for user segments (new/returning, active/inactive app user, subscriber/non-subscriber, paying/non-paying, app version, OS/device, meal package, environment) with documented definitions; verify unknown filters return 400
- [x] 3.4 Ensure CSV export covers new sections/filters; verify export tests for filtered package/funnel/explorer-compatible exports
- [x] 3.5 Update admin analytics OpenAPI + `analytics/docs/frontend/admin-user-analytics.md`; verify documented paths match `web_urls.py`

## 4. Retention purge and registration attribution display

- [x] 4.1 Implement `purge_user_analytics_events` management command with `--dry-run`, batch deletes by retention cutoff, preserving aggregates and non-analytics history; verify command tests delete only expired raw events
- [x] 4.2 Add cron wrapper + wire into `scripts/cron/install_managed_cron.sh` idempotently; verify installer references the purge wrapper without duplicating jobs
- [x] 4.3 Ensure admin registration/source displays use Unknown/Legacy when attribution evidence is missing (no invented mobile/web); verify attribution/admin display tests

## 5. Flutter client instrumentation (primary customer app)

- [x] 5.1 Sync Flutter `AnalyticsEventNames` with backend catalog and add environment + `flow_id` support on track APIs; verify Flutter analytics unit tests for name parity / non-active set
- [x] 5.2 Add development debug lifecycle logging (created/queued/submitted/accepted/rejected/retried/deduped/synced) without secrets; verify debug logs appear in test/debug mode only
- [x] 5.3 Harden queue: batch flush, ack-before-delete, partial failure retention, backoff, queue size/expiry, critical-flow flush; verify offline→online and partial-failure tests
- [x] 5.4 Persist session key + last activity for 30-minute continuity across restart/refresh/multi-tab (Flutter Web); verify session continuity unit tests
- [x] 5.5 Wire explicit call sites for auth, home, package list/detail/menu/subscribe, subscription funnel steps (with `flow_id`), wallet/recharge funnel, meal on/off, test/guest meal, inbox/support, profile; verify widget/service tests or integration hooks prove events enqueue (not route-only)
- [x] 5.6 Implement package card impression tracker (≥50% visible ≥1s, session dedupe) and scroll depth milestones (25/50/75/100 once per screen session); verify impression/scroll unit tests
- [x] 5.7 Run `flutter test test/analytics` (and targeted widget tests added) and record exit code 0

## 6. Admin frontend dashboard (befood-frontend)

- [x] 6.1 Refactor `/admin/user-analytics` into the documented tab structure backed by real API hooks (no mocked live KPIs); verify each tab mounts and fetches its endpoint
- [x] 6.2 Build Event Explorer + Live Activity UI (filters, detail drawer, manual/limited auto-refresh) reading raw explorer API; verify API client tests and UI empty/error states
- [x] 6.3 Fix funnel UI to render N/A/`—` when conversion is null; add multi-funnel views; verify frontend funnel rendering tests
- [x] 6.4 Add segment/date/platform filters and CSV export wiring for new tabs; verify filter param tests
- [x] 6.5 Enhance customer detail product analytics timeline (session grouping, filters, attempt/abandon summary) with Unknown/Legacy registration source; verify customer analytics panel tests
- [x] 6.6 Run frontend analytics-focused tests (`npm test` targeted suites) and record exit code 0; run `tsc`/production build check when practical

## 7. React customer-surface parity and session hygiene

- [x] 7.1 Align remaining React customer-route event names/properties with the shared catalog for any still-live customer surfaces; verify web analytics unit tests
- [x] 7.2 Fix React web session continuity (storage-backed session within 30 minutes; logout identity switch); verify refresh-within-timeout does not spam `session_started`
- [x] 7.3 Document that `app.befood.com.bd` is Flutter Web primary and note legacy React customer analytics scope in client docs

## 8. Documentation, inventory, and development rule

- [x] 8.1 Publish centralized event catalog with implementation/test status columns covering all journey events; verify catalog file exists under `analytics/docs/`
- [x] 8.2 Publish Flutter/Web screen & feature inventory mapped to events; verify inventory covers home, packages, subscribe, wallet, meals, support, profile
- [x] 8.3 Add a short development rule/checklist that new customer features must update catalog + tracking together; verify rule file or docs section exists

## 9. Backend test suite and API regression

- [x] 9.1 Extend/add backend tests for ingest catalog expansion, funnel zero-first, explorer, purge, segments, package/screen queries; verify `python manage.py test analytics.tests user_management.tests.test_registration_attribution -v 1` exits 0
- [x] 9.2 Dry-run aggregation and purge commands locally; verify both exit 0 and print expected summaries

## 10. End-to-end verification and final report

- [x] 10.1 Seed or manually exercise local/test journey: register → login → home → package impression/view/menu → subscribe flow → wallet/recharge steps → subscription complete; verify matching rows in DB + Event Explorer + customer timeline
- [x] 10.2 Verify specifically that `package_view`, package menu view, `subscribe_started`/`subscribe_clicked`, tap-for-balance, and recharge stage events appear when exercised; record evidence in change report notes
- [x] 10.3 Verify funnel stage counts/drop-offs, DAU/WAU/MAU uniqueness, offline queue sync, web refresh session continuity, and no sensitive fields in stored properties for the exercised path
- [x] 10.4 Produce final implementation report (problems fixed, catalog counts, client vs server events, screens tracked, funnels, API/model changes, tests run with exit codes, remaining PARTIAL/NOT VERIFIED); verify report file exists under this change directory

## Workflow follow-up

- Archive this change after stakeholder review of the final report.
- Optionally delete or supersede the empty scaffold `complete-customer-journey-analytics` once this change is the accepted plan.
- Production retention purge first run requires dry-run impact review and explicit approval before destructive delete.
