# Tasks

## 1. Domain service and run ledger

- [x] 1.1 Add an `AutoMealSkipRun` (or equivalent) ledger model + migration keyed by `(service_date, meal_period)` with completion/idempotency fields, and verify `makemigrations`/`migrate` apply cleanly on a local DB
- [x] 1.2 Implement `orders.services.auto_meal_skip` with cutoff+10 gate helpers (from `MealOffSettings`), candidate queryset (`scheduled` + `live_delivery_q` + `low_balance_blocked_q`), process lock, per-row `select_for_update` system-skip (`skip_source=system`, exact note `Meal skipped due to low balance.`), and result counters; verify unit/service tests cover skip, no-op before gate, cleared-block preserve, customer-skip untouched, terminal status untouched, and no wallet/delivery-fee side effects
- [x] 1.3 Add settings flag `AUTO_MEAL_SKIP_ENABLED` (default True in prod-like settings, False in tests as needed) and verify disabled runs log and mutate nothing

## 2. Management command

- [x] 2.1 Add `manage.py` command (e.g. `auto_skip_low_balance_meals`) with `--meal-period`, optional `--date`, `--dry-run`, `--force` (bypass schedule gate), and `--no-lock`; verify CLI summary prints checked/skipped/error counts and lock-busy / disabled paths behave safely
- [x] 2.2 Add command-level tests (force/dry-run/idempotent second run) and verify they pass via `python manage.py test` for the new test module

## 3. Managed cron wiring

- [x] 3.1 Add LF wrapper `scripts/cron/run_auto_skip_low_balance_meals.sh` using `_cron_env.sh`, flock, and `logs/cron-auto-skip-low-balance-meals.log`; verify the script invokes the new management command through absolute `PYTHON_BIN` (syntax check / dry host run where available)
- [x] 3.2 Update `scripts/cron/install_managed_cron.sh` to chmod the wrapper and register an every-minute UTC entry inside the BeFood managed block without removing existing jobs; verify installer comments document the cutoff+10 self-gate and a dry `crontab` render / script review shows a single non-duplicated line after conceptual reinstall
- [x] 3.3 Write `orders/docs/backend/automatic-meal-skip-cron.md` covering schedule gate, eligibility, note text, locks, logs, and interaction with auto-delivery / meal-off / resume cutoff-skip; verify the doc matches the implemented command and wrapper names

## 4. Safety and integration verification

- [x] 4.1 Add regression asserting auto-delivery still excludes low-balance blocked customers and does not mark a system-skipped low-balance meal as delivered or charge wallet; verify existing `test_auto_meal_delivery` plus new cases pass
- [x] 4.2 Add/extend API or serializer-facing tests proving admin and mobile meal-history payloads expose `status=skipped` and note `Meal skipped due to low balance.` after the job; verify those tests pass
- [x] 4.3 Run the focused test suite for meal skip, auto-delivery, meal-off, and wallet meal-stop related modules and verify all pass with no regressions to ON/OFF, auto-delivery, or wallet deduction paths

## Workflow follow-up

- Archive the change after implementation review when ready (`/opsx-archive`).
