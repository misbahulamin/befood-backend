# Tasks

## 1. Audit harness and evidence baseline

- [x] 1.1 Create `AUDIT_REPORT.md` skeleton under this change with status legend, area summary table placeholders, Backend/Admin/Flutter/Web/Integration sections, FAIL/PARTIAL detail template, test-run log section, and 44-task mapping table; verify the file exists with those section headings
- [x] 1.2 Inventory key paths across repos (`analytics/`, frontend admin/web analytics modules, Flutter `lib/analytics/`) and record observed vs missing modules in the report; verify the inventory lists concrete file paths for each area

## 2. Backend static verification (checklist 1–25)

- [x] 2.1 Verify Django `analytics` app registration, models, migrations, indexes, and unique constraints; record PASS/PARTIAL/FAIL with paths and verify findings cite `INSTALLED_APPS`, models, and migration files
- [x] 2.2 Verify registration attribution write-once behavior, pending→customer copy-on-verify, and mobile vs web source distinction; record statuses and verify findings cite attribution service/model/tests paths
- [x] 2.3 Verify single/batch ingest, anonymous linking, duplicate/`event_id` prevention, privacy allowlist/denylist, and 30-minute session timeout; record statuses and verify each cites ingest/session code or tests
- [x] 2.4 Verify installation unique ID persistence, multi-device tracking, and FCM invalid → possibly_uninstalled only (never confirmed alone); record statuses and verify signal-strength code paths are cited
- [x] 2.5 Verify server-authoritative business emits (registration/subscription/wallet/delivery), client/server dedupe, and analytics failure isolation from domain transactions; record statuses and verify emit hooks plus try/log isolation evidence
- [x] 2.6 Verify DAU/WAU/MAU/retention logic, Asia/Dhaka period handling, daily aggregation command, cron installer wiring, and re-run idempotency (no duplicate aggregates); record statuses and verify command/cron script references
- [x] 2.7 Verify admin analytics APIs: verified-admin permission, filter allowlist, CSV export correctness, timeline sensitive-field exclusion, and retention enforcement beyond docs; record statuses and verify permission/filter/export/retention evidence paths

## 3. Backend automated tests

- [x] 3.1 Run Django analytics + registration attribution tests (`python manage.py test analytics.tests user_management.tests.test_registration_attribution -v 1` or equivalent) and record command, exit code, and result in `AUDIT_REPORT.md`; verify the report test-log section contains a non-empty exit code
- [x] 3.2 Run aggregation dry-run (`aggregate_user_analytics_daily --dry-run`) and confirm managed cron wrapper/installer references; record outcomes and verify dry-run output and cron script paths are cited

## 4. Admin Panel verification (`befood-frontend`)

- [x] 4.1 Verify User Analytics navigation/routes and that dashboard/section clients call real Backend APIs (not hardcoded live KPIs); record statuses and verify route + API client paths are cited
- [x] 4.2 Verify registration/platform/install/engagement/feature/funnel/retention sections, filters (date/platform/segment), filter-driven refetch, and CSV export wiring; record statuses and verify hook/API usage evidence
- [x] 4.3 Verify customer Activity/Analytics tab: original registration source vs current platform, devices, timeline, and loading/empty/error states; record statuses and verify panel component paths and mock/hardcoded scan results

## 5. Customer Web App verification (`befood-frontend`)

- [x] 5.1 Verify `web_app` registration attribution, anonymous id persistence, page/session tracking, post-login linking identifiers, and real ingest API integration; record statuses and verify `src/lib/analytics/` + auth attribution call sites
- [x] 5.2 Verify package/subscription/wallet/navigation event tracking, shared event-name parity with Flutter, and refresh/new-tab session duplication risk; record statuses and verify event name constants comparison notes

## 6. Flutter Customer App verification (`befood_mobile`)

- [x] 6.1 Verify durable installation id across restart/update vs new id on reinstall, lifecycle/session/screen tracking, and `mobile_app` registration attribution + post-login identity attach; record statuses and verify identity/storage/attribution paths
- [x] 6.2 Verify offline persistent queue, reconnect auto-sync, retry, clear-only-after-success, duplicate prevention, privacy denylist, and Android/iOS compatibility notes; record statuses and verify queue/service/privacy evidence

## 7. Client automated tests and builds

- [x] 7.1 Run frontend analytics-related tests and TypeScript/production build checks where tooling allows; record command/exit/result or NOT VERIFIED blockers in the report and verify the test-log section is updated
- [x] 7.2 Run Flutter `flutter test test/analytics` (and note Android build verification if SDK available); record command/exit/result or NOT VERIFIED blockers and verify the test-log section is updated

## 8. End-to-end scenario scoring

- [x] 8.1 Score Scenarios 1–5 (mobile registration, web registration, cross-platform login, anonymous linking, offline tracking) using tests + static flow evidence; record status per scenario in the report and verify each scenario has evidence notes
- [x] 8.2 Score Scenarios 6–10 (duplicate prevention, session timeout, uninstall detection, dashboard accuracy, customer profile accuracy); record status per scenario and verify each scenario has evidence notes including any NOT VERIFIED blockers

## 9. Final report assembly

- [x] 9.1 Fill area summary table (Backend, Admin Panel, Flutter App, Web App, Integration) with totals and PASS/PARTIAL/FAIL/NOT VERIFIED counts; verify counts sum correctly per area
- [x] 9.2 Complete FAIL/PARTIAL remediation sections (problem, repo, path, why, fix, test) for every non-PASS item that needs action; verify each FAIL/PARTIAL checklist item has a detail block
- [x] 9.3 Map all 44 original `user-activity-tracking-analytics` tasks to verification statuses and finalize `AUDIT_REPORT.md`; verify exactly 44 mapped rows exist and the report states read-only audit complete with no product code changes

## Workflow follow-up

- After stakeholder review/approval of `AUDIT_REPORT.md`, create a separate remediation OpenSpec change for FAIL/PARTIAL fixes.
- Do not archive this audit change until the report has been accepted or explicitly superseded.
- Archive `user-activity-tracking-analytics` only when product owners accept verification outcomes (independent of this audit change).
