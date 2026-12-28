# Proposal

## Why

The OpenSpec change `user-activity-tracking-analytics` shows **44/44 tasks complete**, but checklist completion is not evidence that Backend, Admin Panel, Customer Web, and Flutter actually satisfy the product-analytics contract end-to-end. Stakeholders need an independent, **read-only verification** that each claimed feature works in code, tests, API wiring, and cross-repo data flow—before any remediation begins.

## What Changes

- Conduct a **complete cross-repository audit** of the User Activity Tracking & Product Analytics system across:
  - `befood-backend` (`analytics/` app, registration attribution, cron aggregation, admin APIs)
  - `befood-frontend` (Admin User Analytics + customer web analytics client)
  - `befood_mobile` (Flutter analytics module, offline queue, attribution)
- Verify every Backend checklist item, Admin Panel surface, Flutter client behavior, Customer Web client behavior, and the **10 end-to-end business scenarios** against real implementation—not documentation or checked boxes alone.
- Run available automated tests (Django analytics suite, frontend analytics tests/build where feasible, Flutter analytics unit tests) and record command, exit code, and result.
- Produce a **Final Audit Report** with PASS / PARTIAL / FAIL / NOT VERIFIED status per checklist item, a summary table by area, failure/partial remediation notes (file paths + root cause + suggested fix), and a side-by-side mapping to all **44** original OpenSpec tasks.
- **No application code, migrations, schema, production data, refactors, or new feature implementation in this change.** Fixes start only after report review/approval via a separate apply change.

## Capabilities

### New Capabilities

- `analytics-system-audit-report`: Durable audit deliverable contract—status taxonomy, evidence rules, summary tables, and mapping of findings to the original 44 `user-activity-tracking-analytics` tasks.
- `analytics-cross-repo-verification`: Requirements for verifying Backend → Admin/Web/Flutter data flows, detecting mock/hardcoded data, and marking UI-only or disconnected features as incomplete.
- `analytics-e2e-scenario-evidence`: Requirements for evidence against the ten cross-platform scenarios (registration attribution, anonymous linking, offline sync, duplicate suppression, session timeout, uninstall signal strength, dashboard/profile accuracy).

### Modified Capabilities

- (none — verification/analysis only; product analytics behavior requirements remain those defined by `user-activity-tracking-analytics` delta specs until archive/sync)

## Impact

- **Planning + report artifacts** under `openspec/changes/complete-analytics-system-audit/` (and optionally a report path such as `analytics/docs/backend/complete-system-audit-report.md` if written during apply).
- **Read scope (no writes outside this change’s artifacts):**
  - Backend: `analytics/`, related `user_management` attribution paths, business emit hooks, cron scripts, tests
  - Frontend: `src/features/admin/*UserAnalytics*`, `src/lib/analytics/`, customer auth attribution wiring, routes/nav
  - Mobile: `lib/analytics/`, `test/analytics/`, auth/registration attribution call sites
- **Constraint:** production databases and production services must not be mutated; local/dev test DBs and unit/widget tests only.
- **Downstream:** a future remediation OpenSpec change may fix FAIL/PARTIAL items after this report is approved.
