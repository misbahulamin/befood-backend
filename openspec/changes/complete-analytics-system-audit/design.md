# Design

## Context

See proposal.md for motivation. Observed baseline before apply:

- Backend: Django app `analytics` is in `INSTALLED_APPS`; models/services/API/tests and docs exist under `analytics/`; settings include `ANALYTICS_SESSION_TIMEOUT_MINUTES`, retention day configs, and project `TIME_ZONE = Asia/Dhaka`.
- Frontend: Admin User Analytics page/API client/hooks and `src/lib/analytics/` (web client + attribution) exist in `befood-frontend`.
- Mobile: `befood_mobile/lib/analytics/` + `test/analytics/` exist with queue, identity, privacy, and ingest client modules.
- Prior change `user-activity-tracking-analytics` is marked 44/44 complete and already recorded E2E notes claiming many scenarios are “covered by tests.” This audit must **re-verify independently** and must not treat those notes or checkboxes as PASS evidence.
- OpenSpec `actionContext` scopes artifact writes to `befood-backend`; frontend/mobile are **read-only inspection + local test execution** during apply. The deliverable report lives in the backend change (and optional `analytics/docs/backend/` path).

## Goals / Non-Goals

**Goals:**

- Define a repeatable, evidence-first audit method across three repos.
- Produce one Final Audit Report matching `analytics-system-audit-report` requirements.
- Re-run safe automated tests and record real command/exit/result.
- Map every Backend/Admin/Flutter/Web/Integration checklist item and all 44 original tasks to PASS/PARTIAL/FAIL/NOT VERIFIED.

**Non-Goals:**

- Fixing FAIL/PARTIAL findings in this change.
- Production DB writes, live FCM sends, or mutating production services.
- Archiving/syncing `user-activity-tracking-analytics` specs into main specs.
- Expanding product analytics scope beyond verifying the claimed implementation.

## Decisions

### Decision: Report-first apply, zero product code edits

- **Choice:** Apply only writes the audit report (+ checkbox progress on this change’s `tasks.md`).
- **Why:** User explicitly forbids code/migration/feature work until report approval.
- **Alternatives considered:** Fix-as-you-go during audit — rejected (contaminates evidence and mixes remediation into verification).

### Decision: Evidence hierarchy

- **Choice:** Prefer (1) automated tests with recorded exit codes, (2) static code/data-flow tracing, (3) local dry-run commands (e.g. aggregation `--dry-run`), (4) prior docs/notes as hints only.
- **Why:** Checklist claims and `implementation-notes-e2e.md` are biased toward “done.”
- **Alternatives considered:** Trust prior E2E notes — rejected by audit rules.

### Decision: Status assignment rules

- **PASS:** Required behavior exists and is confirmed by tests and/or unambiguous code path end-to-end.
- **PARTIAL:** Substantial implementation exists but missing wiring, enforcement, tests, or cross-repo parity.
- **FAIL:** Missing, broken, mocked-as-live, or contradicts specs (e.g. FCM → confirmed uninstall).
- **NOT VERIFIED:** Tooling/device/credentials/production-safe access blocks verification.
- **Why:** Matches stakeholder status taxonomy and prevents false PASS.

### Decision: Cross-repo inspection without multi-root OpenSpec edits

- **Choice:** Keep change artifacts in `befood-backend/openspec/changes/complete-analytics-system-audit/`; read frontend/mobile via absolute sibling paths; run their tests in those working directories; cite external paths in the report.
- **Why:** OpenSpec root and allowed edit roots are backend-local.
- **Alternatives considered:** Separate OpenSpec changes per repo — rejected as fragmented for a single cross-stack audit report.

### Decision: Report location

- **Choice:** Primary deliverable at `openspec/changes/complete-analytics-system-audit/AUDIT_REPORT.md`. Optionally mirror a stable copy to `analytics/docs/backend/complete-system-audit-report.md` if apply needs an app-docs path.
- **Why:** Keeps evidence next to the change; app docs remain optional for discoverability.
- **Alternatives considered:** Chat-only report — rejected (not durable/reviewable).

### Decision: Scenario verification strategy

- **Choice:** Prefer reconstructing each of the 10 E2E scenarios from automated tests + static flow traces. Use live multi-device or production-like E2E only if a safe local stack is available; otherwise mark NOT VERIFIED with blocker.
- **Why:** Avoids production mutation; unit/API tests already encode many contracts.
- **Alternatives considered:** Mandatory physical device E2E for every scenario — deferred when tooling missing.

### Decision: Retention “docs vs enforcement”

- **Choice:** PASS only if retention settings **and** an actual purge/enforcement path (command/cron/job) exist and are referenced; docs-only → PARTIAL/FAIL.
- **Why:** User checklist item 25 explicitly requires real enforcement beyond documentation.
- **Alternatives considered:** Settings constants alone as PASS — rejected.

## Risks / Trade-offs

- **[Risk] Prior “42 tests OK” notes may no longer match the tree** → Re-run suites; record fresh results.
- **[Risk] Frontend/mobile tooling (Node, Flutter SDK, Android SDK) may be missing** → Mark affected items NOT VERIFIED; still complete static code audit.
- **[Risk] No seeded local DB with realistic analytics volume** → Dashboard accuracy scenarios may rely on API response shape + query service logic + fixtures rather than live KPI equality; document limitation.
- **[Risk] False confidence from render tests with mocked APIs** → Explicitly separate “component renders with mocks” from “production client calls real endpoints.”
- **[Trade-off] Deep static audit without full device E2E** → Faster and production-safe, but some lifecycle/uninstall paths stay NOT VERIFIED.

## Migration Plan

Not applicable for product runtime. Apply sequence:

1. Backend static audit + Django tests + dry-run aggregation/cron reference checks.
2. Admin Panel + Customer Web static audit + frontend analytics tests/build if available.
3. Flutter static audit + `flutter test test/analytics` if available.
4. Score 10 E2E scenarios from combined evidence.
5. Write `AUDIT_REPORT.md` with summary table, FAIL/PARTIAL details, and 44-task mapping.
6. Stop for human review; remediation is a **new** change after approval.

Rollback: delete/ignore the report artifact; no runtime rollback needed.

## Open Questions

- Whether a safe local/staging stack with sample analytics data is available for stronger dashboard KPI equality checks (does not block static + unit verification).
