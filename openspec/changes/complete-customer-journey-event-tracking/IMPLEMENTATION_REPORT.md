# Implementation Report — complete-customer-journey-event-tracking

Date: 2026-12-12

## Summary

End-to-end journey analytics are implemented across backend (`befood-backend`), Flutter (`befood_mobile`), and admin/web (`befood-frontend`): expanded allowlist + privacy, `flow_id`/`environment`, named funnels with null-safe conversion, Event Explorer / packages / screens APIs, retention purge cron, Flutter instrumentation + queue/session hardening, admin tabbed dashboard, React session continuity, and docs/rules.

## Problems fixed

| Issue | Fix |
|-------|-----|
| Funnel showed 100% when first stage had 0 users | `conversion_pct_from_first` is `null`; UI renders `—` |
| Incomplete journey catalog | Expanded `analytics/catalog.py` + Flutter/React name mirrors |
| No attempt correlation | Optional `flow_id` / `environment` on ingest + models |
| No raw event browsing | Paginated Event Explorer + Live Activity admin tabs |
| No retention delete path | `purge_user_analytics_events` + managed cron wrapper |
| Web refresh spam `session_started` | Storage-backed 30-minute session continuity (Flutter + React) |
| Attribution invented mobile/web | Unknown / Legacy display labels when evidence missing |

## Catalog & ownership

- Allowlisted events: **62** definitions in `EVENT_DEFINITIONS` (lifecycle, auth, home, packages, subscription, wallet/recharge, meals, test/guest, inbox/support, profile, engagement).
- Server-authoritative: **13** events (e.g. `registration_completed`, `login_success`, `subscription_completed`/`cancelled`, wallet recharge outcomes, payments, `meal_delivered`, `first_meal_payment`, `guest_meal_ordered`, `test_meal_completed`).
- Client-owned journey steps use explicit call sites + route maps; server events must not be emitted as client-owned commerce events.

## Funnels

Named funnels: `acquisition`, `subscription`, `recharge`, `test_meal` (+ `legacy`). Conversion window default **24h**. Zero-first stage → null conversion (verified).

## API / model changes (backend)

- `UserActivityEvent.flow_id`, `environment` (+ migration `0002`)
- Ingest serializers accept optional correlation fields
- Admin: explorer, packages, screens, multi-funnel, expanded segments, CSV datasets
- Commands: `aggregate_user_analytics_daily`, `purge_user_analytics_events` (`--dry-run`)

## Client instrumentation

### Flutter (`befood_mobile`)

- Catalog parity, debug lifecycle logs, queue ack/backoff/offline→online, session persistence
- Impression tracker (≥50% × 1s, session dedupe) + scroll milestones
- Call sites: home/package/subscribe, wallet/recharge, tap-for-balance, meal on/off, test meal start/submit, payment_number_copied (label only, no number), route-mapped inbox/support/profile

### Admin + React (`befood-frontend`)

- `/admin/user-analytics` tabs (overview, live activity, acquisition, platform, engagement, screens, features, packages, funnels, wallet, meals, retention, customer journey, event explorer)
- Customer product panel: Unknown/Legacy registration source
- `WebAnalyticsClient` session continuity; shared `ANALYTICS_EVENTS` / `SERVER_OWNED_EVENTS`
- Docs: Flutter Web primary at `app.befood.com.bd`; React customer routes legacy

## Docs / rule

- `analytics/docs/frontend/event-catalog.md`, `event-catalog-status.md`, `screen-feature-inventory.md`, `client-integration.md`, `admin-user-analytics.md`
- `.cursor/rules/analytics-tracking-checklist.mdc`

## Tests run (exit codes)

| Suite | Result |
|-------|--------|
| `python manage.py test analytics.tests user_management.tests.test_registration_attribution -v 1` | **59 tests, exit 0** |
| `python manage.py aggregate_user_analytics_daily --dry-run` | **exit 0** (`dau=0 sessions=1 dry_run=True`) |
| `python manage.py purge_user_analytics_events --dry-run` | **exit 0** (`eligible=0 dry_run=True`) |
| `flutter test test/analytics` | **46 tests, exit 0** |
| Frontend vitest: `src/lib/analytics` + `adminUserAnalyticsApi.test.ts` | **21 tests, exit 0** |

## E2E evidence (local seed)

Seeded anonymous journey via ingest (`scripts/_tmp_seed_analytics_journey.py`):

- Created: `session_started`, `home_viewed`, `tap_for_balance`, `package_card_impression`, `package_view`, `package_menu_viewed`, `subscribe_clicked`, `subscribe_started`, `recharge_started`, `recharge_submitted` (10/10 `created=True`)
- `flow_id` attached on subscribe/recharge stages
- `sensitive_props=0` on stored rows
- Empty-range funnel stages return `conversion_pct_from_first=None` (zero-first safe)

### PARTIAL / NOT VERIFIED

- Full interactive UI path on a logged-in customer (register→subscribe complete→admin customer timeline) not exercised in a browser this session; covered by API unit tests + ingest seed.
- Funnel unique-user counts for anonymous-only seeds may stay 0 depending on identity semantics (authenticated customer linkage); authenticated journey still required for production KPI confidence.
- Guest-meal / some profile CTAs remain route-map or secondary; see `event-catalog-status.md`.
- Production purge first run still requires dry-run impact review + explicit approval.

## Remaining follow-up

1. Archive this change after stakeholder review (`/opsx-archive`).
2. Optionally supersede empty scaffold `complete-customer-journey-analytics`.
3. Run production purge only after dry-run approval.
