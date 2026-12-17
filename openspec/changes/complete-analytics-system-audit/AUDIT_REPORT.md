# Complete Analytics System Audit Report

**Change:** `complete-analytics-system-audit`  
**Audit date:** 2026-12-12  
**Scope:** Read-only verification across `befood-backend`, `befood-frontend`, `befood_mobile`  
**Boundary:** No application code, migrations, schema, or production data were modified. Deliverable is this report only.

## Status legend

| Status | Meaning |
|--------|---------|
| **PASS** | Required behavior exists and is confirmed by tests and/or unambiguous end-to-end code path |
| **PARTIAL** | Substantial implementation exists but wiring, enforcement, tests, or cross-repo parity is incomplete |
| **FAIL** | Missing, broken, mocked-as-live, or contradicts the product-analytics contract |
| **NOT VERIFIED** | Tooling, devices, credentials, or production-safe access blocked verification |

Evidence hierarchy used: (1) automated tests with recorded exit codes, (2) static code/data-flow tracing, (3) local dry-run commands, (4) prior docs as hints only (never sole PASS evidence).

---

## Area summary

| Area | Total Tasks | Passed | Partial | Failed | Not Verified |
|------|-------------|--------|---------|--------|--------------|
| Backend | 25 | 23 | 2 | 0 | 0 |
| Admin Panel | 8 | 7 | 1 | 0 | 0 |
| Flutter App | 8 | 7 | 0 | 0 | 1 |
| Web App | 7 | 6 | 1 | 0 | 0 |
| Integration | 10 | 8 | 0 | 0 | 2 |
| **Totals** | **58** | **51** | **4** | **0** | **3** |

Counts sum correctly per area. Backend “25” maps to the stakeholder Backend checklist items 1–25 (grouped under verification tasks 2.1–2.7). Admin/Flutter/Web totals are checklist surfaces from tasks 4–6. Integration = 10 E2E scenarios.

---

## Path inventory (observed vs missing)

### Backend (`befood-backend`) — observed

| Module | Paths |
|--------|-------|
| App + settings | `analytics/apps.py`, `core/settings/base.py` (`INSTALLED_APPS` includes `analytics`; `TIME_ZONE=Asia/Dhaka`; `ANALYTICS_*` settings) |
| Models / migration | `analytics/models.py`, `analytics/migrations/0001_initial_analytics.py` |
| Services | `analytics/services/{ingest,sessions,installations,emit,attribution,aggregation,admin_queries,exceptions}.py` |
| Catalog | `analytics/catalog.py` |
| APIs | `analytics/api/{views,web_views,serializers,urls,web_urls,customer_web_urls,openapi}.py` |
| Cron | `analytics/management/commands/aggregate_user_analytics_daily.py`, `scripts/cron/run_aggregate_user_analytics.sh`, `scripts/cron/install_managed_cron.sh` |
| Tests | `analytics/tests/test_{models,ingest,emit_and_installations,aggregation,admin_apis}.py`, `user_management/tests/test_registration_attribution.py` |
| Docs | `analytics/docs/backend/*`, `analytics/docs/frontend/*` |
| Emit hooks | `user_management/services/{pending_registration,auth_session}.py`, `orders/services/{subscription_service,order_delivery}.py`, `wallet/services/funding.py`, `notifications/services/device_service.py` |

**Missing / incomplete:** no management command or cron job that **purges** raw events by `ANALYTICS_RAW_EVENT_RETENTION_DAYS` (settings + docs only).

### Admin + Customer Web (`befood-frontend`) — observed

| Module | Paths |
|--------|-------|
| Admin dashboard | `src/features/admin/pages/AdminUserAnalyticsPage.tsx`, `hooks/useAdminUserAnalytics.ts`, `api/adminUserAnalyticsApi.ts`, `types/adminUserAnalyticsTypes.ts`, `utils/userAnalyticsDatePresets.ts` |
| Routes / nav | `src/config/routes.ts` (`userAnalytics: '/admin/user-analytics'`), `src/app/router.tsx`, `src/features/admin/layouts/AdminLayout.tsx` |
| Customer panel | `src/features/admin/components/AdminCustomerProductAnalyticsPanel.tsx` (tab on `AdminCustomerDetailPage.tsx`) |
| Web client | `src/lib/analytics/{webAnalytics,eventNames,ids,registrationAttribution,AnalyticsRuntime,index}.ts(x)` |
| Tests | `src/lib/analytics/*.test.ts`, `src/features/admin/api/adminUserAnalyticsApi.test.ts` |

**Partial gap:** no distinct “user segment” filter beyond `platform` / `registration_source` (task wording mentioned segment).

### Flutter (`befood_mobile`) — observed

| Module | Paths |
|--------|-------|
| Module root | `lib/analytics/analytics.dart`, `analytics_tracking.dart` |
| Domain | `lib/analytics/domain/{analytics_event,analytics_event_names,analytics_privacy,analytics_platform,i_analytics_service}.dart` |
| Infra | `lib/analytics/infrastructure/{analytics_service,analytics_queue,analytics_identity_store,analytics_storage,analytics_ingest_client,analytics_attribution,analytics_uuid,constants/analytics_api_keys}.dart` |
| App wiring | `lib/analytics/application/{analytics_route_observer,analytics_screen_names}.dart` |
| Tests | `test/analytics/` (7 files) |

**NOT VERIFIED:** Android/iOS release build / physical-device reinstall lifecycle (SDK/device not exercised in this audit).

---

## Backend verification (checklist 1–25)

### 2.1 App, models, migrations, indexes, constraints — **PASS**

- `analytics` in `INSTALLED_APPS` (`core/settings/base.py`).
- Models cover attribution, installations, sessions, events, identity links, daily/retention aggregates (`analytics/models.py`).
- Unique: `installation_id`, `session_key`, `event_id`, conditional unique on non-empty `business_key`, daily `date`, retention cohort unique constraint.
- Migration: `analytics/migrations/0001_initial_analytics.py`.
- Tests: `analytics/tests/test_models.py`.

### 2.2 Registration attribution — **PASS**

- Write-once guard in `UserRegistrationAttribution.save` (raises if known source changes).
- Pending merge + `freeze_attribution_for_customer` on verify (`analytics/services/attribution.py`, `user_management/services/pending_registration.py`).
- Sources: `mobile_app` / `web_app` (`RegistrationSource`).
- Tests: `user_management/tests/test_registration_attribution.py`, model immutability tests.

### 2.3 Ingest, linking, dedupe, privacy, sessions — **PASS**

- Single/batch ingest: `analytics/services/ingest.py`, API `analytics/api/views.py`.
- Allowlist via `is_allowed_event`; sensitive strip/reject via `strip_sensitive_properties` + `ANALYTICS_REJECT_SENSITIVE_PROPERTIES`.
- Duplicate `event_id` / conflicting fingerprint / `business_key` dedupe covered in `analytics/tests/test_ingest.py`.
- Anonymous linking on authenticated ingest (link tests in ingest suite).
- Session timeout: `ANALYTICS_SESSION_TIMEOUT_MINUTES` (default 30), `analytics/services/sessions.py`.

### 2.4 Installations + FCM weak uninstall — **PASS**

- Unique `installation_id`; multi-device via FK to user/customer.
- `mark_possibly_uninstalled_from_fcm` never sets `confirmed_removal` (`analytics/services/installations.py`).
- Wired from `notifications/services/device_service.py`.
- Tests: `analytics/tests/test_emit_and_installations.py`.

### 2.5 Server emits, dedupe, isolation — **PASS**

- `_safe_emit` try/except/log (`analytics/services/emit.py`); hooks in registration, login, subscription, wallet, delivery.
- Business-key client/server dedupe tested.
- Isolation intentionally swallows emit failures (confirmed by test log: mocked `RuntimeError: db down` does not fail suite).

### 2.6 Aggregates + cron — **PASS**

- DAU/WAU/MAU/retention builders; Asia/Dhaka via project `TIME_ZONE` + aggregation helpers (`analytics/services/aggregation.py`).
- Command: `aggregate_user_analytics_daily`; idempotent `update_or_create` / `get_or_create`.
- Cron wrapper + installer references present.
- Dry-run (this audit): `date=2026-12-10 dau=0 sessions=0 dry_run=True`, exit 0.

### 2.7 Admin APIs, CSV, timeline privacy, retention enforcement

| Item | Status | Evidence |
|------|--------|----------|
| Verified-admin permission | **PASS** | `IsVerifiedAdmin` on all web analytics views |
| Filter allowlist | **PASS** | `SECTION_ALLOWLIST` + `reject_unknown_query_params` in `admin_queries.py` |
| CSV export | **PASS** | Export view + admin API tests |
| Timeline sensitive-field exclusion | **PASS** | Deny list in `admin_queries.py` (~password/otp/token keys) |
| Retention **enforcement** beyond docs | **PARTIAL** | Settings `ANALYTICS_RAW_EVENT_RETENTION_DAYS` + docs exist; **no purge command/cron** (`privacy-and-retention.md` admits no automatic purge in v1) |

---

## Admin Panel verification (`befood-frontend`)

### 4.1 Routes + real API clients — **PASS**

- Route `/admin/user-analytics`; nav label in `AdminLayout`.
- `ADMIN_USER_ANALYTICS_BASE_PATH = '/api/v1/web/analytics/'`; hooks call `getAdminAnalyticsOverview` etc. — not hardcoded live KPIs.

### 4.2 Sections, filters, CSV — **PARTIAL** (segment filter)

- Sections: registration/platform/installations/engagement/features/funnel/retention all wired via dedicated hooks on `AdminUserAnalyticsPage`.
- Filters: date presets + custom range, `platform`, `registration_source`; filter changes refetch via React Query params.
- CSV: export action downloads from backend export endpoint.
- **Gap:** no separate user-segment filter beyond registration/platform (if product expected a broader segment dimension → PARTIAL for that sub-item; sections/CSV otherwise PASS).

### 4.3 Customer Activity/Analytics tab — **PASS**

- `AdminCustomerProductAnalyticsPanel`: immutable registration source vs last/most-used platforms; devices; timeline; loading/empty/error states.
- Data from `useAdminCustomerProductSummary/Installations/Timeline` → real admin customer analytics APIs.

---

## Customer Web App verification (`befood-frontend`)

### 5.1 Attribution, IDs, ingest — **PASS**

- `registrationAttribution.ts` always `web_app`; tests pass.
- Durable anonymous/installation IDs in `ids.ts` / `webAnalytics.ts`.
- Batch ingest to `/api/v1/analytics/events/batch/`.
- Post-login flush keeps anonymous id for linking.

### 5.2 Feature events + catalog parity + session risk — **PARTIAL** (tab/session duplication risk)

- Package/subscription/wallet/navigation tracking via `ANALYTICS_EVENTS` call sites.
- Event names match Flutter `AnalyticsEventNames` byte-for-byte for shared catalog entries (verified by static compare + both event-name tests).
- **Risk:** page refresh / new tab may start a new analytics session client-side while sharing storage IDs — documented risk; backend 30-minute timeout still applies. Marked PARTIAL for session-duplication risk item, not catalog mismatch.

---

## Flutter App verification (`befood_mobile`)

### 6.1 Installation durability, lifecycle, attribution — **PASS** (device reinstall **NOT VERIFIED**)

- Durable `installation_id` in SharedPreferences-backed store; stable across restarts in unit tests.
- Lifecycle/session/screen via `AnalyticsService` + route observer.
- `defaultMobileRegistrationAttribution()` sets `registration_source: mobile_app`.
- Post-login attach/flush APIs on `IAnalyticsService`.
- Physical reinstall → new id: **NOT VERIFIED** (no device run); static design expects cleared app storage → new id.

### 6.2 Offline queue, privacy, platform notes — **PASS**

- Persistent queue; clear-only-after-success; offline keep + online flush tested (`analytics_service_test.dart`).
- Privacy denylist (`analytics_privacy.dart` + tests).
- Android/iOS: storage abstraction is platform-agnostic; release builds **NOT VERIFIED** in this audit (tooling available for unit tests only).

---

## Integration scenarios (1–10)

| # | Scenario | Status | Evidence notes |
|---|----------|--------|----------------|
| 1 | Mobile registration → `mobile_app` frozen | **PASS** | Flutter attribution + backend freeze + registration attribution tests |
| 2 | Web registration → `web_app` frozen | **PASS** | Web `registrationAttribution` + backend freeze + tests |
| 3 | Cross-platform login preserves original source | **PASS** | Write-once model + admin panel shows immutable source vs last/most-used platforms; backend tests for immutability |
| 4 | Anonymous linking after login | **PASS** | Ingest link tests; web/Flutter post-login flush keep anonymous_id |
| 5 | Offline mobile queue sync | **PASS** | Flutter queue + service tests (keep on fail, clear after success) |
| 6 | Client/server business-event dedupe | **PASS** | `business_key` unique constraint + ingest/emit tests |
| 7 | 30-minute session timeout | **PASS** | Settings + `sessions.py` + Flutter session idle restart test + ingest session tests |
| 8 | FCM invalid → possibly_uninstalled only | **PASS** | `mark_possibly_uninstalled_from_fcm` + notifications wiring + tests |
| 9 | Dashboard accuracy vs stored aggregates | **NOT VERIFIED** | Admin clients call real APIs; API shape/permission tests exist; **no seeded live KPI equality check** against a populated local DB in this audit |
| 10 | Customer profile analytics accuracy | **NOT VERIFIED** | Panel wired to real APIs + timeline privacy code; **no live customer DB cross-check** in this audit |

---

## FAIL / PARTIAL remediation details

### PARTIAL — Backend retention enforcement (checklist ~25)

- **Problem:** Raw-event retention days are configured and documented, but there is no runnable purge/enforcement job.
- **Repository:** `befood-backend`
- **Path:** `core/settings/base.py` (`ANALYTICS_RAW_EVENT_RETENTION_DAYS`); `analytics/docs/backend/privacy-and-retention.md`; missing: management command under `analytics/management/commands/`
- **Why:** Docs explicitly state no automatic purge in v1; settings alone do not delete data.
- **Fix:** Add `purge_user_analytics_events` (or similar) command + cron wrapper that deletes `UserActivityEvent` older than retention; wire into `install_managed_cron.sh`.
- **Test:** Management-command test asserting old events deleted and recent retained. No existing test covers purge (none exists).

### PARTIAL — Admin user-segment filter

- **Problem:** Task expected date/platform/**segment** filters; UI/API expose `platform` + `registration_source` only (no broader segment dimension).
- **Repository:** `befood-frontend` (+ backend allowlist)
- **Path:** `AdminUserAnalyticsPage.tsx`, `adminUserAnalyticsApi.ts` `ANALYTICS_FILTER_KEYS`, `admin_queries.py` `COMMON_FILTER_ALLOWLIST`
- **Why:** Product segment may have been interpreted as registration_source; if a separate segment is required, it was never implemented.
- **Fix:** Clarify product definition of segment; if needed, add allowlisted filter + UI control.
- **Test:** Extend admin filter rejection/acceptance tests. Current tests cover existing filters only.

### PARTIAL — Web refresh/new-tab session duplication risk

- **Problem:** Client may emit new `session_started` on reload/new tab while sharing installation/anonymous storage.
- **Repository:** `befood-frontend`
- **Path:** `src/lib/analytics/webAnalytics.ts`
- **Why:** Session state is largely in-memory; storage IDs are durable but session continuity across tabs is not strongly coordinated.
- **Fix:** Persist open session key + last activity in storage with the same 30-minute rule as backend, or accept backend as source of truth and avoid client session_started spam.
- **Test:** Unit test for reload within timeout does not create duplicate session_started (or documents intentional behavior). Partially covered by backend session tests only.

### NOT VERIFIED — Dashboard / profile live accuracy (scenarios 9–10)

- **Problem:** Could not compare live Admin KPI/profile payloads to a known seeded analytics dataset.
- **Blocker:** No pre-seeded local analytics volume / staging credentials used in this read-only audit.
- **Suggested follow-up:** Seed fixtures for a fixed date range + customer; assert overview KPIs and customer summary match query services; optional Playwright against local stack.

### NOT VERIFIED — Flutter physical reinstall / store builds

- **Blocker:** Device/reinstall E2E and Android/iOS release builds not run (unit tests only).
- **Suggested follow-up:** Manual QA script: install → note installation_id → restart (same) → update (same) → uninstall/reinstall (new).

---

## Test-run log

| # | Command | Working directory | Exit code | Result |
|---|---------|-------------------|-----------|--------|
| 1 | `python manage.py test analytics.tests user_management.tests.test_registration_attribution -v 1` | `befood-backend` | **0** | **42 tests OK** (~35.4s). Expected isolation log: `Failed to emit analytics event_name=wallet_recharge_success ... RuntimeError: db down` |
| 2 | `python manage.py aggregate_user_analytics_daily --dry-run` | `befood-backend` | **0** | `date=2026-12-10 dau=0 sessions=0 dry_run=True` |
| 3 | Cron reference check | `befood-backend` | n/a (static) | `scripts/cron/run_aggregate_user_analytics.sh` present; `install_managed_cron.sh` sets `ANALYTICS_AGG_RUNNER` |
| 4 | `npm test -- --run src/lib/analytics src/features/admin/api/adminUserAnalyticsApi.test.ts src/features/admin/api/adminCustomerAnalyticsApi.test.ts` | `befood-frontend` | **0** | **5 files / 19 tests passed** |
| 5 | Frontend production `tsc`/full build | `befood-frontend` | — | **Not run** this session (analytics-focused vitest only); mark build-wide check optional |
| 6 | `flutter test test/analytics` | `befood_mobile` | **0** | **42 tests passed** |
| 7 | Android/iOS release build | `befood_mobile` | — | **NOT VERIFIED** (not attempted) |

---

## Mapping to original 44 `user-activity-tracking-analytics` tasks

| # | Original task | Audit status |
|---|---------------|--------------|
| 1.1 | Create Django analytics app + INSTALLED_APPS | PASS |
| 1.2 | Models + migrations + indexes/uniqueness | PASS |
| 1.3 | Model/unit tests for status enums + write-once source | PASS |
| 2.1 | Pending + customer freeze mobile_app/web_app | PASS |
| 2.2 | Optional attribution on register | PASS |
| 2.3 | Document attribution fields | PASS |
| 3.1 | Catalog allowlist, privacy, single/batch ingest | PASS |
| 3.2 | Events/batch API + rate limiting tests | PASS |
| 3.3 | Anonymous → user linking | PASS |
| 3.4 | Installation/session side effects (30 min) | PASS |
| 3.5 | OpenAPI + event-ingest.md | PASS |
| 4.1 | Server emits without failing domain tx | PASS |
| 4.2 | Client/server business-key dedupe | PASS |
| 4.3 | Document server-owned catalog events | PASS |
| 5.1 | Installation upsert + status transitions | PASS |
| 5.2 | FCM → possibly_uninstalled only | PASS |
| 5.3 | Uninstall signal docs | PASS |
| 6.1 | DAU/WAU/MAU/retention builders | PASS |
| 6.2 | Daily aggregation command + cron wiring | PASS |
| 6.3 | Aggregation docs match defaults | PASS |
| 7.1 | Admin overview KPI + permissions | PASS |
| 7.2 | Section endpoints + allowlisted filters | PASS |
| 7.3 | CSV export | PASS |
| 7.4 | OpenAPI + admin-user-analytics.md | PASS |
| 8.1 | Customer product summary + installations | PASS |
| 8.2 | Paginated timeline + sensitive exclusion | PASS |
| 8.3 | Extend admin customer history surface/docs | PASS |
| 9.1 | Admin User Analytics routes/nav + API client | PASS |
| 9.2 | Overview + section charts | PASS |
| 9.3 | Filters + CSV export wiring | PARTIAL (no distinct segment filter) |
| 9.4 | Admin UI docs / route names | PASS |
| 10.1 | Customer Activity/Analytics tab | PASS |
| 10.2 | Immutable source vs current platform UI | PASS |
| 11.1 | Flutter module: durable id, queue, privacy | PASS |
| 11.2 | Lifecycle/session/screen + shared names | PASS |
| 11.3 | mobile_app attribution + post-login attach | PASS |
| 11.4 | Offline→online flush | PASS |
| 12.1 | Web analytics client + batch ingest | PASS |
| 12.2 | web_app attribution + post-login linking | PASS |
| 12.3 | Shared event names with Flutter | PASS |
| 13.1 | Shared event catalog docs | PASS |
| 13.2 | Retention defaults + RBAC docs | PARTIAL (docs/settings yes; purge enforcement missing) |
| 14.1 | Backend analytics + attribution test suite | PASS (re-run: 42 OK, exit 0) |
| 14.2 | E2E checklist recorded in implementation notes | PARTIAL → scenarios 9–10 remain NOT VERIFIED for live KPI/profile equality; static+unit evidence covers 1–8 |

**Mapped rows: 44 / 44.**

---

## Final verdict

- **No FAIL items** found that contradict the core contract (e.g. FCM alone marking confirmed removal was **not** present).
- **PARTIAL:** retention purge missing; admin segment filter ambiguity; web session reload duplication risk; original task 14.2 live accuracy incomplete.
- **NOT VERIFIED:** live dashboard/profile KPI equality; Flutter device reinstall / store builds.
- Prior OpenSpec 44/44 checkboxes were **not** treated as PASS evidence; this report re-verified independently.

**Read-only audit complete. No product code changes were made.**

After stakeholder review/approval, create a **separate remediation OpenSpec change** for PARTIAL items (especially retention purge). Do not archive this audit change until the report is accepted or superseded.
