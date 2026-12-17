# Design

## Context

See `proposal.md` for motivation. Observed baseline from code + `complete-analytics-system-audit`:

- Backend already has `analytics` app (models, ingest, emit, aggregation, admin section APIs, ~32 catalog events).
- Flutter (`befood_mobile`) has analytics infrastructure, but **feature emission is mostly route-observer inference**; `trackAnalyticsEvent` has no real call sites. That explains missing package/menu/subscribe interaction fidelity.
- `https://app.befood.com.bd` is the **Flutter Web customer app**. `befood-frontend` hosts Admin + marketing/`www` and also some legacy React customer routes that can emit duplicate lifecycle noise.
- Funnel math in `admin_queries.build_funnel_analytics` falls back to 100% when first-stage users are 0.
- PARTIAL/NOT VERIFIED leftovers: retention purge missing, web session duplication risk, segment filters thin, live KPI equality unproven, device reinstall not device-tested.

OpenSpec planning lives in `befood-backend`; implementation spans three sibling repos. Apply work MUST coordinate Flutter/frontend changes even though this change directory is backend-hosted.

## Goals / Non-Goals

**Goals:**

- Reuse the existing analytics module; expand catalog + APIs + clients rather than invent a second analytics stack.
- Make journey events real end-to-end (interaction → queue → ingest → DB → Event Explorer/dashboard).
- Fix funnel honesty, session continuity, retention purge, and admin UX (tabs + explorer + segments).
- Keep analytics failure-isolated from auth/wallet/subscription/delivery transactions.
- Prioritize Flutter native + Flutter Web as the customer truth path for `app.befood.com.bd`.

**Non-Goals:**

- Changing wallet, subscription, delivery, auth, or meal pricing/business rules.
- Session replay, screenshot capture, or keystroke recording.
- Replacing FCM/DeviceToken with analytics installations.
- Migrating marketing site traffic analytics into this product analytics system.
- Perfect real-time stream processing (batch ingest + incremental daily aggregates remain the backbone; Event Explorer reads raw rows).

## Decisions

### D1 — Extend existing `analytics` app instead of a new service
**Choice:** Expand `analytics/catalog.py`, services, admin APIs, and docs in place.  
**Why:** Audit shows solid foundation; rewrite cost and dual-write risk are unjustified.  
**Alternative:** Separate microservice/warehouse — deferred; volume and team size favor monolith module.

### D2 — Platform ownership for customer tracking
**Choice:** Treat Flutter (Android/iOS/Flutter Web) as primary customer instrumentation. Keep React customer-route tracking only where those routes remain reachable; do not treat marketing React pages as customer-journey source of truth.  
**Why:** `APP_WEB_URL` and auth CTAs already point `app.befood.com.bd` at Flutter Web.  
**Alternative:** Dual-primary Flutter + React — rejected to avoid duplicate sessions and split funnels.

### D3 — Catalog expansion strategy
**Choice:** Add snake_case journey events to Backend + Flutter `AnalyticsEventNames` + web `ANALYTICS_EVENTS` in lockstep. Keep existing names (`package_view`, `subscribe_started`, etc.). Introduce new names for clicks/impressions/funnel steps (`subscribe_clicked`, `package_card_impression`, recharge steps, …). Use aliases only if a rename is unavoidable.  
**Why:** Byte-for-byte parity already exists for the 32-name core; unknown names are rejected by ingest.  
**Alternative:** Free-form event names — rejected (privacy + query quality).

### D4 — Client instrumentation model
**Choice:** Keep route observer for baseline `screen_view` / a few path mappings, but add **explicit call sites** via `trackAnalyticsEvent` (Flutter) and `track(...)` (web) on buttons, impressions, and funnel steps. Add visibility tracker for package cards (50% × 1s + session dedupe).  
**Why:** Route-only cannot express clicks, impressions, method selection, or flow exits.  
**Alternative:** Only expand route maps — rejected; does not meet journey requirements.

### D5 — Flow attempts and abandonment
**Choice:** Clients generate UUID `flow_id` when subscription/recharge confirmation starts; attach to subsequent funnel events. Abandonment is computed server-side from incomplete flows after a documented inactivity/conversion window (e.g. 24h or session+timeout policy recorded in docs)—not a required client `abandoned_clicked` event. Resume vs new attempt: reuse `flow_id` if returning to an unfinished flow within window; otherwise mint new id.  
**Why:** Matches product requirement and avoids fake button telemetry.  
**Alternative:** Only count page views as attempts — too coarse for drop-off diagnosis.

### D6 — Funnel engine
**Choice:** Replace first-stage zero fallback with null/N/A. Support named funnel definitions (acquisition, subscription, recharge, test-meal) with required vs optional stages. Compute unique users and attempts separately; use identity + `flow_id` + conversion window for sequential membership rather than independent stage totals glued into a fake sequence.  
**Why:** Current 100%-from-first when registration=0 is incorrect.  
**Alternative:** Keep independent counts only — rejected by product.

### D7 — Admin UI information architecture
**Choice:** Tabbed `/admin/user-analytics` with dedicated hooks/APIs per tab (Overview, Live, Acquisition, Platform, Engagement, Screens, Features, Packages, Funnels, Wallet, Meals, Retention, Journey, Event Explorer). Reuse BeFood admin design tokens (`#FFD100` / `#1C1A17` / `#FDFCF8`) and existing chart/filter/CSV patterns.  
**Why:** Single stacked page cannot scale to the required surfaces.  
**Alternative:** Multiple top-level admin routes — more nav noise; tabs keep one product area.

### D8 — Event Explorer vs aggregates
**Choice:** New paginated raw-event admin endpoint querying `UserActivityEvent` with allowlisted filters + indexes. Aggregate-backed KPIs continue via daily job; UI shows `last_aggregated_at` where relevant. Live Activity can poll explorer with limited auto-refresh.  
**Why:** Developers need immediate proof that client events arrived.  
**Alternative:** Force all UI through aggregates — fails debugging and live needs.

### D9 — Retention purge
**Choice:** Add `purge_user_analytics_events` management command (`--dry-run`, batched deletes by `received_at`/`occurred_at` cutoff from `ANALYTICS_RAW_EVENT_RETENTION_DAYS`). Wire cron wrapper into `install_managed_cron.sh`. Production first run requires operator impact review (dry-run counts). Preserve aggregates and non-analytics ledgers.  
**Why:** Settings exist but enforcement does not (audit PARTIAL).  
**Alternative:** DB partition dropping — heavier ops change; batch delete is enough for v1 volumes.

### D10 — Web/Flutter Web session continuity
**Choice:** Persist `session_key` + `last_activity_at` in durable client storage; resume if within 30 minutes; coordinate multi-tab via storage events or single-writer heartbeat. On logout, end session and clear customer linkage while keeping installation id. Align with backend `ANALYTICS_SESSION_TIMEOUT_MINUTES`.  
**Why:** Fixes refresh/new-tab duplication PARTIAL.  
**Alternative:** Backend-only session truth ignoring client `session_started` — still need client session ids for journey grouping.

### D11 — Environment isolation
**Choice:** Require clients to send environment (`development`/`staging`/`production`) and default admin dashboards to production (or current deploy env). Local/dev events must be filterable out of business reports.  
**Why:** Local testing currently risks polluting shared backends if pointed at prod.  
**Alternative:** Separate physical analytics DB per env — preferred ops-wise when available; filter is minimum contract.

### D12 — Cross-repo delivery sequencing
**Choice:** Implement in layers: (1) backend catalog + funnel fix + explorer/purge APIs, (2) Flutter instrumentation + debug/queue hardening, (3) admin tabs/filters/UI, (4) React legacy parity + docs, (5) E2E verification report.  
**Why:** Clients cannot emit new names until backend allowlists them; dashboards need data path first.  
**Alternative:** UI-first mock dashboards — explicitly forbidden by product.

## Risks / Trade-offs

- **[High event volume / perf]** → Milestone scroll, impression dedupe, batch ingest, throttles, indexes on `(occurred_at)`, `(event_name, occurred_at)`, `(user/customer, occurred_at)`, `(session_id)`, `(flow_id)`.
- **[Catalog drift across 3 repos]** → Shared catalog doc + CI/name parity tests; reject unknown names server-side.
- **[Duplicate React + Flutter Web sessions]** → Prioritize Flutter Web; reduce/disable redundant React customer lifecycle emits where routes are legacy.
- **[Funnel complexity / false precision]** → Document required vs optional stages and conversion windows; show unique users and attempts separately.
- **[Retention purge deletes needed debug history]** → Dry-run, staged rollout, keep aggregates; production approval gate before first destructive run.
- **[OpenSpec apply root is backend-only]** → Tasks explicitly mark Flutter/frontend repo paths; implementers must edit sibling repos in the same change delivery even if CLI edit roots are backend-scoped.
- **[Privacy regressions with richer properties]** → Expand denylist; property allowlists per event; admin timeline redaction tests.

## Migration Plan

1. Deploy backend catalog expansion + funnel fix + new read APIs (backward compatible; additive event names).
2. Deploy Flutter build that emits new events (old clients continue with subset).
3. Deploy admin tabbed UI consuming new endpoints; keep old section hooks until tabs stable.
4. Enable session-continuity client change (low risk; reduces duplicate sessions).
5. Install retention purge cron; run dry-run in production; after approval, enable delete mode.
6. Rollback: feature-flag new admin tabs if needed; clients can disable verbose tracking; purge cron can be removed from managed block without data restore (deletes are irreversible—retain backups/ops policy).

## Open Questions

- Exact conversion-window length for abandonment (default proposal: 24 hours unless product picks session-bound)—confirm during apply if stakeholders care; does not block catalog work.
- Whether legacy React customer routes should hard-disable analytics emits once Flutter Web is confirmed sole production customer app on all environments.
