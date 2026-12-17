# Design

## Context

See `proposal.md` for motivation. Today’s digest lives in `delivery_zones/services/unassigned_digest.py`, command `send_unassigned_delivery_digest`, wrapper `scripts/cron/run_unassigned_delivery_digest.sh`, and fixed UTC slots `0 12` / `0 16` with `--slot evening|night` (label only). Unassigned means `CustomerProfile.delivery_sub_location IS NULL`. Recipients use `resolve_funding_admin_emails()`. Empty lists skip SMTP (post `skip-empty-unassigned-delivery-digest`).

Meal cutoffs already live on singleton `MealOffSettings` with helpers `meal_off_deadline` / `meal_off_business_now` in `orders/services/meal_off.py`. Production already has the **minute cron + runtime gate + per-(date, period) ledger** pattern in `orders/services/auto_meal_skip.py` (`AutoMealSkipRun`, gate = deadline + 10m) and long meal-block cancel (dinner_off − 1h). This change reuses that architecture with offset **+ 5 minutes**.

Test Meal eligibility is owned by `orders/services/test_meal.eligibility_for_customer` (blocks active subscribers; requires remaining lifetime quota). Quota-counting orders use `QUOTA_STATUSES` / `lifetime_quota_used`. Admin Customer 360 path documented as `/admin/customers/:publicId`; assignment is via detail + `PATCH …/delivery-location/`. `FRONTEND_URL` is already in settings. Frontend SPA source is not in this repo.

## Goals / Non-Goals

**Goals:**

- Gate lunch/dinner digests on `meal_off_deadline + 5m` with independent idempotent completion.
- Union active-subscriber and Test Meal candidate sets; dedupe by customer; keep empty-skip and admin recipient helpers.
- Absolute clickable name deep links into assignment tab; preserve existing branding shell.
- Switch managed cron from fixed evening/night to every-minute wrapper.

**Non-Goals:**

- Dynamic crontab rewriting when MealOffSettings change (runtime gate is enough).
- New notification product / alternate recipient system.
- Authorizing assignment via email tokens or weakening admin permissions.
- Implementing Admin SPA tab routing in this backend repo (document FE contract; call out required FE work).
- Changing meal-off deadline math or Test Meal quota rules themselves.

## Decisions

### 1. Minute cron + runtime gate (not dynamic crontab)

- **Choice:** Replace `0 12` / `0 16` + `--slot evening|night` with `* * * * * run_unassigned_delivery_digest.sh` calling a command that evaluates **both** lunch and dinner (same shape as `auto_skip_low_balance_meals` / `run_auto_meal_skip_all_periods`).
- **Gate:** `meal_off_deadline(service_date, meal_period) + timedelta(minutes=5)` in MealOffSettings timezone; before gate → `skipped_before_gate`, no send.
- **Why:** Matches existing production architecture; MealOffSettings edits take effect without reinstalling crontab.
- **Alternatives considered:** Celery Beat / APScheduler dynamic jobs (new dependency); regenerating crontab from settings (fragile on deploy hosts).

### 2. Idempotency via small run ledger

- **Choice:** Add `UnassignedDeliveryDigestRun` (or equivalent under `delivery_zones`) with unique `(service_date, meal_period)` and statuses `running|completed|failed`, mirroring `AutoMealSkipRun`. Claim row before send; on empty candidates still mark **completed** (no email) so the same period is not re-sent later. Failed claim after completed → `already_completed`, no mail. `--force` / `--dry-run` bypass ledger completion rules as with auto-skip.
- **Why:** Spec requires no duplicate send across retries and restarts; flock alone is insufficient across minutes.
- **Alternatives:** Cache/redis keys (less durable); only flock (misses next-minute retry after crash mid-send).

### 3. Candidate query composition

- **Unassigned predicate (unchanged):** `delivery_sub_location__isnull=True` (zone is derived; location-only ≠ assigned).
- **Category A:** `CustomerSubscription.status=ACTIVE` + unassigned.
- **Category B:** unassigned **and** (`lifetime_quota_used > 0` via quota-counting TestMealOrder statuses **or** eligibility equivalent: no active subscription and `quota_remaining > 0`). Reuse Test Meal helpers; do not invent new eligibility.
- **Dedupe:** Key by `customer_id`. If in A and B → one row, `user_type=Active Subscriber`.
- **Ordering:** Stable by earliest relevant timestamp then id (subscriber `created_at` or latest test-meal / customer id).
- **Why:** Matches stated Category A/B rules and existing Test Meal domain definitions.
- **Assumption recorded:** Category B includes currently eligible users who have never ordered yet (ops may assign proactively). If product later wants “booked Test Meal only,” narrow Category B to quota-counting / live orders without changing the gate/ledger.

### 4. Email deep link contract

- **Choice:** Absolute URL `{FRONTEND_URL.rstrip('/')}/admin/customers/{customer.public_id}?tab=delivery` (document tab key; adjust only if FE already uses a different known key—confirm during apply against Admin SPA if available). HTML name cell is `<a href="...">escaped name</a>`; plain-text body includes the same URL on its own line.
- **Auth:** Link is navigation only. Existing admin session + API permissions enforce assign. FE must redirect unauthenticated users to login and return to the intended URL (standard SPA behavior; document as FE requirement).
- **Why:** Docs already use `/admin/customers/:publicId`; `FRONTEND_URL` is the project email origin setting.
- **Alternatives:** API-hosted redirect endpoints (unnecessary); signed magic links (authorization via email—explicitly forbidden).

### 5. Command / wrapper surface

- **Choice:** Evolve `send_unassigned_delivery_digest` to accept `--meal-period lunch|dinner` (optional; omit = both), `--force`, `--dry-run`, `--date`; deprecate `--slot evening|night` (accept but ignore or map to period only if needed for one release). Wrapper drops slot args.
- **Email subject:** include meal period, e.g. `[BeFood] Unassigned delivery subscribers — lunch (N)`.
- **Docs path:** Update existing `delivery_zones/docs/backend/unassigned-delivery-digest.md` (user-mentioned `docs/backend/...` maps to app docs convention).

## Risks / Trade-offs

- **[Risk] FE tab query `?tab=delivery` not implemented** → Mitigation: backend still links to customer detail; document required FE tab deep-link + login return; call out in apply report / frontend doc section.
- **[Risk] Eligible-but-never-ordered Test Meal users inflate digests** → Mitigation: recorded assumption; easy to narrow Category B later; empty-skip still applies when none unassigned.
- **[Risk] Crash after SMTP send but before ledger complete** → Mitigation: claim `running` first; on restart treat completed-or-running carefully—prefer mark completed only after successful `send`, and treat stale `running` with reclaim window like auto-skip (follow that helper’s claim/resume pattern).
- **[Risk] Minute cron load** → Mitigation: before-gate path is cheap; after completion path is single indexed lookup; flock prevents overlap.
- **[Trade-off] Spec lists zone status columns while DB SoT is sub-location** → Show derived zone as Unassigned/Assigned from sub-location hierarchy helpers already used in admin serializers.

## Migration Plan

1. Ship model migration + service/command changes behind same deploy as installer update.
2. Redeploy / re-run `install_managed_cron.sh` so fixed evening/night lines are removed and minute job is installed.
3. Smoke: `--dry-run --force --meal-period lunch` then watch first gated production send; verify log `skipped_before_gate` / `already_completed` / `email_sent`.
4. Rollback: restore previous installer lines and prior command behavior from git; ledger table can remain unused.

## Open Questions

- Confirm Admin SPA’s exact assignment-tab query/hash key if it already differs from `tab=delivery` (resolve during apply by reading FE when available; default documented above).
