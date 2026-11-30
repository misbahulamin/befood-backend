# Tasks

## 1. Scoped ensure + performance hardening

- [x] 1.1 Add `ensure_active_subscription_deliveries_for_meal(meal_id, …)` that iterates only `ACTIVE` subscriptions for that meal and verify a unit test covers package scoping (package B subs untouched when ensuring package A)
- [x] 1.2 Harden `ensure_subscription_deliveries` for bulk use: avoid per-slot address N+1 where safe, and skip `list(all deliveries)` on bulk/meal-scoped callers (flag or separate return); verify tests still pass for single-subscription callers that expect a delivery list
- [x] 1.3 Keep `ensure_all_active_subscription_deliveries` idempotent for cron and verify re-run creates no duplicate `(subscription, service_date, meal_period)` rows

## 2. Decouple publish from ensure

- [x] 2.1 Remove synchronous `ensure_all_active_subscription_deliveries()` from `publish_schedule`’s atomic block; after successful publish commit, enqueue scoped ensure via `transaction.on_commit` + daemon thread (close DB connections in the worker); verify publish API tests return published status without waiting on ensure completion (mock/patch enqueue)
- [x] 2.2 Add integration/API test with multiple ACTIVE subscriptions proving publish response stays fast / does not call ensure inline, and that enqueue targets the published meal id; verify existing publish validation failures (incomplete mains, over quota) still reject without enqueue
- [x] 2.3 Document publish vs async delivery ensure in `meals/docs/backend/` (or update the existing menu-schedule backend doc) with the new behavior and how to verify via Swagger + delivery list

## 3. Managed cron safety net

- [x] 3.1 Add `scripts/cron/run_ensure_subscription_deliveries.sh` following `_cron_env.sh` / flock / log conventions and verify a dry run invokes `manage.py ensure_subscription_deliveries` with logged `PYTHON_BIN=`
- [x] 3.2 Update `scripts/cron/install_managed_cron.sh` to `chmod +x` the new wrapper and install `0 22 * * *` (04:00 Asia/Dhaka) without removing existing jobs; verify installer idempotency (second run does not duplicate lines)
- [x] 3.3 Note the new cron job in the relevant ops/backend doc and verify the documented schedule matches the installer

## 4. Regression / smoke verification

- [x] 4.1 Run the focused test suite for menu schedule publish and subscription ensure (existing + new tests) and verify all pass
- [x] 4.2 Smoke checklist: publish a complete draft with many ACTIVE fixtures → 200 published; shortly after, matching package subscribers have missing horizon slots created; unrelated packages unchanged
