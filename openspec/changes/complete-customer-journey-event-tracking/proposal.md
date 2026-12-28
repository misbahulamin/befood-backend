# Proposal

## Why

BeFood already ships a first-party analytics pipeline, but critical customer-journey events (package view, menu view, subscribe started, home/wallet interactions) often never reach the Admin dashboard because clients under-instrument screens, rely on route-only inference, or emit names that never complete the full data path. At the same time, funnel math, retention purge, web session continuity, segment filters, and Event Explorer remain incomplete per the `complete-analytics-system-audit` report—so product and growth decisions cannot trust conversion or engagement numbers.

## What Changes

- Expand and enforce a **shared journey event catalog** (lifecycle, auth, home, package, subscription, wallet/recharge, meal management, test/guest meal, inbox/support, profile) across Backend, Flutter (native + Flutter Web at `app.befood.com.bd`), and any remaining React customer surfaces—with allowlisted properties, privacy redaction, and client/server ownership rules.
- Fix **end-to-end event delivery**: real UI call sites (not catalog-only), local queue → batch ingest → validation → DB → admin APIs → dashboard; add development debug logging without production noise or sensitive leakage.
- Implement **package impressions** (≥50% visible ≥1s, deduped), subscription/recharge **flow_id attempts**, scroll depth milestones, and session engagement that excludes background time (30-minute inactivity timeout preserved).
- Correct **sequential funnel calculation** (N/A/`—` when first stage users = 0; optional stages; new acquisition, subscription, recharge, and test-meal funnels; identity + flow + conversion windows).
- Upgrade Admin `/admin/user-analytics` to a **tabbed product analytics suite** (Overview, Live Activity, Acquisition, Platform, Engagement, Screens, Features, Packages, Funnels, Wallet, Meals, Retention, Customer Journey, Event Explorer) with segment filters, CSV export, and raw-event exploration without waiting for daily aggregation.
- Enrich **per-customer journey timelines** (session grouping, filters, attempt/abandon signals) without inventing events.
- Close audit PARTIALs: **raw-event retention purge** (+ cron), **web session continuity** across refresh/tabs, **Unknown/Legacy** registration attribution display, live KPI verification, installation lifecycle checks.
- Preserve existing wallet, subscription, delivery, auth, and meal **business logic**; analytics failures must never fail those flows. Prefer Development/Staging/Production analytics isolation so local tests do not pollute production reports.

## Capabilities

### New Capabilities

- `user-activity-event-collection`: Expanded allowlisted journey catalog, property schemas, client/server ownership, ingest validation, dedupe (`event_id` / `business_key`), privacy denylist, debug-safe reject reasons, and authoritative server emits for financial/subscription/meal success outcomes.
- `user-registration-attribution`: Immutable original registration source with explicit `unknown`/`legacy` display when historical evidence is missing; no invented mobile/web attribution.
- `user-device-installation-lifecycle`: Durable installation IDs, multi-device history, update/reinstall rules; FCM invalid token remains possibly-uninstalled only (never confirmed uninstall alone).
- `user-engagement-metrics`: Session continuity (30-minute timeout; no refresh/new-tab spam), active-time (exclude background), DAU/WAU/MAU uniqueness rules, incremental aggregation, and raw-event retention purge enforcement.
- `admin-product-analytics`: Tabbed User Analytics APIs/UI including live activity, event explorer, screen/navigation analytics, package performance, multi-funnel metrics, wallet/meal analytics, segment filters, CSV export, and last-aggregated timestamps.
- `admin-customer-product-activity`: Per-customer journey timeline, attempt/abandon summaries, session-grouped event views, and product KPIs on the customer detail Activity/Analytics tab.
- `user-activity-tracking-client-docs`: Cross-repo screen inventory, centralized event catalog documentation, Flutter/web integration & debug rules, and a development rule that new features update catalog + tracking together.
- `customer-journey-client-instrumentation`: Real Flutter (primary customer app including Flutter Web) and React customer-surface call sites for journey events—impressions, clicks, flow attempts, offline queue reliability, throttling/debouncing, and environment separation.

### Modified Capabilities

- `admin-customer-history`: Extend composed customer activity so product-analytics timeline/summary coexist with domain order/meal/wallet history without inventing events.
- `managed-cron-install`: Register the analytics raw-event retention purge job alongside existing managed cron jobs without changing deploy YAML.

## Impact

- **Backend (`befood-backend`)**: Expand `analytics/catalog.py` + ingest/admin query services; new Event Explorer / package / screen / multi-funnel / segment filter APIs; funnel math fix; retention purge management command + cron wrapper; OpenAPI + docs; tests. No changes to core wallet/subscription/delivery business rules beyond safe analytics hooks.
- **Admin + marketing/legacy React (`befood-frontend`)**: Rebuild `/admin/user-analytics` into tabs; Event Explorer; segment filters; funnel UI fix; customer journey timeline; keep React customer tracking only where those routes remain live (secondary to Flutter Web).
- **Flutter (`befood_mobile`, including Flutter Web for `https://app.befood.com.bd`)**: Primary client instrumentation—replace route-only inference gaps with explicit `trackAnalyticsEvent` call sites; impressions; subscription/recharge flow IDs; debug logging; queue flush/reliability.
- **Cross-cutting**: Shared event names across all three repos; Development vs Production analytics isolation; E2E verification that events appear in DB + Event Explorer + dashboards—not merely in constants.
- **Related in-flight note**: Empty scaffold `complete-customer-journey-analytics` exists; this change uses the requested name `complete-customer-journey-event-tracking` and supersedes that empty scaffold for planning.
