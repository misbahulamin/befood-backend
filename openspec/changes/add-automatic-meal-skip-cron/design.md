# Design

## Context

See proposal.md for motivation.

Observed production shape to mirror:

- Auto-delivery: `scripts/cron/run_auto_deliver.sh` → `manage.py auto_deliver_meals` → `orders.services.auto_meal_delivery.run_auto_delivery` (process lock, candidate queryset, per-slot mutations, summary counters). Auto-delivery **excludes** `low_balance_blocked_q()`, so blocked customers stay `scheduled`.
- Meal-off cutoffs: `MealOffSettings` via `get_meal_off_settings()` / `meal_off_deadline()` / `meal_off_business_now()` (default timezone `Asia/Dhaka`).
- Dynamic schedule precedent: long meal-block cancel uses every-minute managed cron + in-process gate on dinner off − 1h so admin setting changes move the gate without web-written crontab.
- Skip semantics already used elsewhere: `status=skipped`, `skip_source=system`, `note=…` (customer meal-off uses `skip_source=customer`; `mark_delivery(..., SKIPPED)` incorrectly stamps `ADMIN` and must not be reused for this cron).
- Wallet: meal charge and per-meal delivery fee run only on the delivered path; skipped slots must never call those services.

## Goals / Non-Goals

**Goals:**

- Batch system-skip for still-blocked, still-`scheduled`, live slots at cutoff + 10 minutes per period.
- Same operational envelope as other managed crons (wrapper, flock, UTC host cron, Asia/Dhaka business time).
- Idempotent, lock-safe, zero wallet side effects; auto-delivery remains safe against skipped rows.

**Non-Goals:**

- Changing customer meal ON/OFF APIs or deadlines.
- Changing auto-delivery charge/mark logic beyond relying on existing excludes + terminal-status guards.
- Rewriting auto-delivery’s fixed 15:00/23:00 installer times in this change.
- New public APIs or notification product work for skip (history fields already exist).
- Replacing resume-time `system_skip_past_cutoff_deliveries_for_customer` (complementary; different trigger and note).

## Decisions

### 1. Architecture twin of auto-delivery, not a patch inside it

- **Choice:** New service module (e.g. `orders.services.auto_meal_skip`) + management command + shell wrapper, parallel to `auto_meal_delivery` / `auto_deliver_meals` / `run_auto_deliver.sh`.
- **Why:** Different eligibility (include blocked, not exclude), different mutation (skip/system note, no charge), different schedule. Keeps auto-delivery regression surface small.
- **Alternatives:** Branch inside `run_auto_delivery` → mixes deliver and skip concerns; admin mark path reuse via `mark_delivery(SKIPPED)` → wrong `skip_source=admin`.

### 2. Dynamic schedule via every-minute self-gate (cutoff + 10)

- **Choice:** Install `* * * * *` UTC wrapper (same as support auto-reply / long meal-block cancel). Command reads `MealOffSettings`, computes `meal_off_deadline(service_date, period) + 10 minutes`, and runs a period pass only when local business now is at/after that instant. Lunch and dinner gates are independent in one invocation or via period loop.
- **Why:** Satisfies “admin changes cutoff → execution time moves” without deploy or crontab rewrite from Django.
- **Alternatives:** Hardcoded UTC lines derived at install time → stale after admin edits; rewrite crontab on settings save → unsafe on web workers / multi-host.

### 3. Once-per-(date, period) completion ledger

- **Choice:** Small durable run record (or reuse a lightweight ledger pattern like `LongMealBlockCancelRun`) keyed by `(service_date, meal_period)` so minutes after the first successful pass exit as `already_completed` without rescanning.
- **Why:** Avoids repeated full scans every minute after the window; clean ops logs.
- **Alternatives:** Rely only on “no remaining candidates” → correct but noisier/heavier; “exact minute match” → misses if cron slips a minute.

### 4. Candidate queryset and mutation

- **Choice:** Candidates = `OrderDelivery` with `service_date`, `meal_period`, `status=scheduled`, `live_delivery_q(service_date)`, **filter** `low_balance_blocked_q()` (inverse of auto-delivery). Per row: `select_for_update(of=('self',))`, re-check status still `scheduled` and customer still blocked, then set `skipped` / `SYSTEM` / exact note / `marked_at`; never call `charge_delivered_meal` or delivery-fee deduct. Materialize IDs first like auto-delivery.
- **Why:** Matches existing skip helpers and Postgres nullable-FK lock rules; customer meal-off rows are already non-`scheduled` so they are never retagged.
- **Alternatives:** Bulk `.update()` only → weaker per-row re-check under concurrent resume; use `mark_delivery` → wrong skip source.

### 5. Locks and feature flag

- **Choice:** Shell flock + Python non-blocking process lock (mirror auto-delivery lock files under `tmp/locks/`). Optional settings flag `AUTO_MEAL_SKIP_ENABLED` default True (False in tests) matching `AUTO_MEAL_DELIVERY_ENABLED`.
- **Why:** Overlap safety already proven in production cron stack.

### 6. History / clients

- **Choice:** No serializer contract change; verify existing admin/mobile history fields (`status`, `skip_source`, `note`) in tests.
- **Why:** Fields already returned by delivery serializers.

### 7. Interaction with resume cutoff-skip

- **Choice:** Keep both. Resume path continues to system-skip past-cutoff slots with `cutoff_passed` note when a block clears after cutoff. This cron handles customers who **remain blocked** after cutoff+10 so slots do not linger as `scheduled` until a later resume.
- **Why:** Different actors and notes; both are system skips and idempotent on terminal status.

## Risks / Trade-offs

- **[Risk] Cron slips past the exact +10 minute** → Mitigation: gate is `now >= cutoff + 10m` plus once-per-period ledger, not equality on the clock minute.
- **[Risk] Race: resume clears block while skip pass holds a row** → Mitigation: re-check `meal_service_blocked_low_balance` under row lock; if cleared, leave `scheduled`.
- **[Risk] Race: auto-delivery vs skip** → Mitigation: auto-delivery already excludes blocked; after skip, terminal status blocks deliver transition. Prefer skip cron at cutoff+10 well before current hardcoded auto-deliver times (15:00/23:00) for typical cutoffs; document ops expectation if cutoffs are configured unusually late.
- **[Risk] Wrong skip_source if someone reuses `mark_delivery`** → Mitigation: dedicated service path; tests assert `SYSTEM` + exact note.
- **[Risk] Every-minute load** → Mitigation: early exit before gate / already_completed ledger; cheap no-op most minutes.
- **[Trade-off] Host crontab does not show wall-clock skip times** → Acceptable; same as other self-gated jobs; document gate formula in backend ops doc.

## Migration Plan

1. Ship service + command + tests behind flag (default on in prod settings, off in test settings as needed).
2. Add wrapper (LF) and extend `install_managed_cron.sh`; deploy runs existing installer hook (no deploy YAML change).
3. Verify first production windows via wrapper logs (checked / skipped / errors / already_completed).
4. Rollback: remove/disable managed line via installer revert or set feature flag False; already skipped rows remain skipped (correct business state).

## Open Questions

None material for planning; apply phase may choose concrete model name for the run ledger (`AutoMealSkipRun` vs reusing a generic cron run table) without changing specs.
