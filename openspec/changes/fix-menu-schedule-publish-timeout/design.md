# Design

## Context

See proposal.md — Why. Observed path today:

1. `MonthlyMenuScheduleViewSet.publish` → `publish_schedule` (`meals/services/menu_schedule.py`).
2. Inside one `@transaction.atomic` + `select_for_update(schedule)`: validate mains/quotas → `snapshot_prices_for_schedule` → set `published` → **synchronously** call `ensure_all_active_subscription_deliveries()`.
3. That iterates **all** `ACTIVE` subscriptions (every package), and each `ensure_subscription_deliveries` walks today→end-of-next-month, resolving address snapshots per new slot (N+1 preference/override queries) then `bulk_create`, then `list(all deliveries)`.

There is no Celery usage in-app. Admin push already uses `transaction.on_commit` + daemon `threading.Thread` (`notifications/services/notification_sender.py`). Managed cron exists but does **not** install `ensure_subscription_deliveries` yet; the management command already exists.

## Goals / Non-Goals

**Goals:**

- Make admin publish return within normal HTTP SLA regardless of active subscriber count.
- Still create missing subscription deliveries for the published package soon after publish.
- Keep ensure idempotent; add daily cron as a safety net.
- Reduce per-subscription ensure cost (address resolution / return payload) enough that background work and cron stay reliable.

**Non-Goals:**

- Introducing Celery/RQ/Redis workers for this change.
- Changing menu assignment rules, quota validation, or dual-pricing snapshot math (beyond keeping them on the publish critical path).
- Frontend rewrite of the Publish button (backend contract stays compatible).
- Guaranteeing deliveries exist in the same millisecond as the publish 200 (eventual consistency within seconds + daily cron).
- Reworking Nginx/Gunicorn host timeouts (document verification only).

## Decisions

### 1. Split publish transaction from ensure

**Choice:** `publish_schedule` ends after status/`published_at` save (still atomic with validation + price snapshot). Register `transaction.on_commit(lambda: enqueue_ensure_for_meal(...))` before returning. Ensure never runs inside the publish `select_for_update` transaction.

**Why:** Long ensure currently holds the schedule row lock and inflates rollback risk; timeouts kill the worker while the client sees Network Error.

**Alternatives:** Keep sync ensure but raise Gunicorn/Nginx timeouts — masks the bug and still risks OOM/worker hogging. Sync ensure only for the published package — helps but still O(subscribers × days × queries) on the HTTP thread.

### 2. Async via existing thread pattern (not Celery)

**Choice:** Small `enqueue_ensure_for_meal(meal_id, …)` helper starts a daemon thread (same pattern as `enqueue_dispatch`), closes/opens DB connections appropriately in the worker (`django.db.close_old_connections` at start/end).

**Why:** Matches production-proven admin push approach; no new infra. Celery is listed in deps but unused — out of scope to operationalize it here.

**Alternatives:** Only rely on cron (slots may be missing until next day — bad for same-day kitchen/ops). True job queue — better long-term, larger change.

### 3. Scope post-publish ensure to published meal

**Choice:** Add `ensure_active_subscription_deliveries_for_meal(meal_id, today=…)` filtering `CustomerSubscription` by `meal_id` + `ACTIVE`. Publish enqueue uses that. Cron continues to call full `ensure_all_active_subscription_deliveries` (all packages) as the catch-all.

**Why:** Publishing Student Package should not pay for every other package’s subscribers on the hot path after publish.

### 4. Address resolution and return-value hardening

**Choice:**

- Prefetch or cache per-subscription delivery preference / day overrides / fallback place once before the date loop (or resolve once and reuse snapshot fields across new slots for the same customer when overrides do not differ by date — if day overrides exist, resolve only for dates that need distinct lookup).
- Change ensure-all / meal-scoped ensure callers to not require `list(all deliveries)`; keep a return list for single-subscription API callers that already depend on it, or add a `return_deliveries: bool = True` flag defaulting to current behavior for those callers and `False` for bulk paths.

**Why:** Per-slot `resolve_delivery_address` is the dominant query multiplier after subscriber count.

### 5. Cron schedule

**Choice:** Daily `0 22 * * *` UTC (= 04:00 Asia/Dhaka) via `run_ensure_subscription_deliveries.sh`, flock + log under `logs/cron-ensure-subscription-deliveries.log`, wired in `install_managed_cron.sh` without touching deploy YAML.

**Why:** Quiet hour before morning ops; complements async post-publish.

### 6. API contract

**Choice:** Keep `200` + `MonthlyMenuScheduleSerializer` body. Do not require frontend changes. Optional additive `delivery_ensure: "queued"` is allowed but not required for acceptance.

**Why:** UI already treats success as published; Network Error is the failure mode to eliminate.

## Risks / Trade-offs

- **[Risk] Brief window where schedule is published but some subscribers lack slots** → Mitigation: async ensure starts immediately after commit; daily cron backfills; subscription start / guest-meal paths already call ensure for a single subscription when needed.
- **[Risk] Daemon thread dies on Gunicorn worker recycle mid-job** → Mitigation: idempotent ensure + daily cron; prefer enqueue after commit so publish itself is durable even if the thread never runs.
- **[Risk] Concurrent publishes / overlapping ensure threads** → Mitigation: ensure remains idempotent (`existing` set + no status mutation); optional lightweight flock or “one ensure at a time” lock can be added if logs show contention (not required for first ship).
- **[Risk] Thread + Django ORM connection leaks** → Mitigation: `close_old_connections()` in thread entry/exit; mirror notification sender practices.
- **[Trade-off] No progress UI for ensure** → Acceptable; kitchen/ops already use published menu and delivery boards that refresh; document eventual consistency in backend docs.

## Migration Plan

1. Ship code: decouple publish, add scoped ensure + enqueue, harden ensure, add cron wrapper + installer lines.
2. Deploy as usual; existing deploy hook runs `install_managed_cron.sh` → new job appears.
3. Verify: publish Student Package (or load-test fixture with many ACTIVE subs) returns quickly; deliveries appear within seconds; cron log shows nightly ensure.
4. Rollback: revert app release; remove ensure cron lines by reinstalling prior installer if needed. Published schedules already committed remain published (safe).

## Open Questions

None that block implementation. Host Nginx/Gunicorn timeout values stay on the server; after ship, compare publish latency in app logs vs prior Network Error timestamps for confirmation only.
