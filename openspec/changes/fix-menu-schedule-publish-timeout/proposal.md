# Proposal

## Why

Admin Publish on monthly menu schedule (`POST /meals/menu-schedules/{public_id}/publish/`) currently runs `ensure_all_active_subscription_deliveries()` inside the same HTTP request and `@transaction.atomic` as the publish itself. With many active subscribers this work dominates the request (rolling-horizon `OrderDelivery` creation plus per-slot address resolution), so proxies/Gunicorn time out and the admin UI shows **Could not publish / Network Error** even when the schedule may already be valid. Admins cannot reliably publish large months (e.g. Student Package December) until publish is decoupled from subscriber fan-out.

## What Changes

- Decouple menu **publish** (validation, price snapshot, `status=published`) from **subscription delivery ensure** so the publish API returns quickly after a successful commit.
- After a successful publish, trigger delivery ensure **asynchronously** (existing daemon-thread + `transaction.on_commit` pattern used by admin push), without introducing Celery for this change.
- Scope post-publish ensure to active subscriptions for the **published meal package** (and prefer the published cycle month), instead of iterating every active subscription for every package.
- Harden `ensure_subscription_deliveries` / ensure-all paths against N+1 address resolution and avoid loading every delivery row back into memory when callers only need a count.
- Register the existing `ensure_subscription_deliveries` management command in managed cron as a daily safety net so missed or failed post-publish jobs still fill the rolling horizon.
- Add regression tests for publish latency under multi-subscriber load (ensure not on the request critical path) and for scoped, idempotent ensure behavior.
- Update backend technical docs for publish vs delivery generation.

## Capabilities

### New Capabilities

- `subscription-delivery-ensure`: Post-publish and cron-driven, scoped, idempotent generation of subscription `OrderDelivery` slots for published menu months, including async enqueue after publish and performance constraints so HTTP publish stays fast.

### Modified Capabilities

- `monthly-menu-schedule`: Publish lifecycle MUST complete (commit published status and return success) without waiting for full subscriber delivery fan-out; delivery generation is triggered after successful publish, not as a synchronous gate on the publish response.
- `managed-cron-install`: Managed installer MUST also register the subscription delivery-ensure job (wrapper + schedule) without removing existing auto-delivery / wallet-threshold jobs.
- `managed-cron-runtime`: Documented managed UTC schedules and wrapper conventions MUST include the new delivery-ensure wrapper alongside existing jobs.

## Impact

- **Code:** `meals/services/menu_schedule.py` (`publish_schedule`), `meals/api/menu_schedule_views.py`, `orders/services/subscription_service.py` (`ensure_subscription_deliveries`, `ensure_all_active_subscription_deliveries`), new small enqueue helper (likely under `orders/services/`), `orders/management/commands/ensure_subscription_deliveries.py`, `scripts/cron/*`.
- **API:** Publish path and success payload remain admin-compatible (same status/`MonthlyMenuScheduleSerializer` shape). Optional additive response field for ensure enqueue state is allowed if useful; no **BREAKING** removals.
- **Ops:** New daily managed cron entry for ensure; deploy still uses existing `install_managed_cron.sh` (no deploy YAML change required by policy).
- **Dependencies:** Reuse stdlib `threading` + Django `transaction.on_commit`; no new queue broker required for this change.
- **Frontend:** No required change if publish returns 200 quickly with the same body; slots for subscribers appear shortly after via async ensure / cron.
