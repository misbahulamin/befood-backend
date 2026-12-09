# Proposal

## Why

Low-balance meal-blocked customers keep `scheduled` lunch/dinner slots because auto-delivery correctly excludes them. Ops and customers then see slots that will never cook or deliver, and kitchen/board counts stay noisy until a later resume path system-skips past-cutoff meals. We need a dedicated cron, mirroring the auto-delivery architecture, that system-skips those blocked scheduled slots shortly after each meal-off cutoff so history, delivery, and charging stay consistent.

## What Changes

- Add an **Automatic Meal Skip** batch service + management command that, for a given `service_date` + `meal_period`, system-skips live `scheduled` deliveries whose customer still has `meal_service_blocked_low_balance=true`.
- Persist skip as `status=skipped`, `skip_source=system`, and note exactly `Meal skipped due to low balance.` Do not treat customer meal-off as low-balance skip; do not mutate delivered / skipped / missed / non-live slots; do not debit meal payment or delivery fee.
- Schedule execution **10 minutes after** each period’s meal-off cutoff from `MealOffSettings` (`lunch_off_time` / `dinner_off_time`) in the settings timezone (default `Asia/Dhaka`). Admin cutoff edits MUST move the effective run time without rewriting crontab from the web process.
- Register a managed cron wrapper + installer entry following the existing every-minute self-gating pattern used by long meal-block cancel (host cron stays UTC; gate reads settings at runtime).
- Keep auto-delivery’s low-balance exclude so a skipped slot can never be auto-marked delivered; log checked / skipped / error counts per run; cover with tests and a short backend ops note.

## Capabilities

### New Capabilities

- `automatic-meal-skip-cron`: Eligibility, idempotent system skip for low-balance blocked scheduled meals, cutoff+10 self-gating schedule, run logging, and safety vs auto-delivery / meal-off / wallet charge paths.

### Modified Capabilities

- `managed-cron-install`: Installer registers the new automatic meal-skip wrapper inside the existing BeFood managed block without dropping current jobs or requiring deploy YAML edits.
- `managed-cron-runtime`: New wrapper follows venv discovery, flock, project-root, and logging conventions; every-minute host schedule with in-process cutoff+10 gate.
- `wallet-meal-stop`: Clarify that blocked customers remain excluded from auto-delivery, and that still-`scheduled` blocked slots for a period are system-skipped by the automatic meal-skip cron after that period’s cutoff + 10 minutes (unless already terminal or block cleared).

## Impact

- **Backend:** New service (mirror `orders.services.auto_meal_delivery`), management command, optional run-ledger/gate helpers, `scripts/cron/run_auto_skip_low_balance_meals.sh` (name TBD at apply), `install_managed_cron.sh` update, settings feature flag if matching auto-delivery, tests, short `orders/docs/backend/` note.
- **Reuse:** `MealOffSettings` / `meal_off_business_now` / `meal_off_deadline`, `low_balance_blocked_q` / `meal_service_blocked_low_balance`, `live_delivery_q`, `OrderDelivery.SkipSource.SYSTEM`, existing history serializers that already expose `status` / `skip_source` / `note`.
- **Unchanged:** Customer meal ON/OFF, auto-delivery mark+charge path, wallet threshold block/resume, per-meal delivery-fee deduct on delivered meals, subscription cancel logic, admin override mark-delivered.
- **Clients:** No new API required; Admin/Mobile meal history already surfaces skip status and note once rows are updated.
