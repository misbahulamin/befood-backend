# Automatic meal-skip cron (low-balance)

## Quick summary

After each meal-off cutoff **plus ten minutes**, system-skip still-`scheduled` live
slots whose customer remains `meal_service_blocked_low_balance=true`. Does **not**
charge meal payment or delivery fee. Complements auto-delivery (which excludes
blocked customers so slots would otherwise linger as scheduled).

| Piece | Detail |
|-------|--------|
| Flag | `AUTO_MEAL_SKIP_ENABLED` (default True; env override) |
| Command | `manage.py auto_skip_low_balance_meals` |
| Wrapper | `scripts/cron/run_auto_skip_low_balance_meals.sh` |
| Log | `logs/cron-auto-skip-low-balance-meals.log` |
| Host schedule | Every minute UTC inside BeFood managed block |
| Gate | `meal_off_deadline(service_date, period) + 10 minutes` in `MealOffSettings` TZ |
| Ledger | `AutoMealSkipRun` unique on `(service_date, meal_period)` |
| Service | `orders.services.auto_meal_skip` |

## Eligibility

Candidates are `OrderDelivery` rows that are all of:

1. `service_date` / `meal_period` matching the pass
2. `status=scheduled`
3. `live_delivery_q(service_date)` (active parent / still-serving cancel window / etc.)
4. Customer has `meal_service_blocked_low_balance=true` (`low_balance_blocked_q`)

Per row under `select_for_update(of=('self',))`:

- Still `scheduled` and still blocked → set `skipped`, `skip_source=system`,
  note exactly `Meal skipped due to low balance.`, `marked_at=now`
- Block cleared before evaluation → leave `scheduled` (preserved)
- Already `delivered` / `skipped` / `missed` → leave unchanged

Customer meal-off rows are already non-`scheduled`, so they are never retagged.

## Schedule gate

- Host cron is UTC every minute; the command decides.
- Lunch due at lunch cutoff + 10m; dinner due at dinner cutoff + 10m (independent).
- Before gate → no mutations, no ledger claim for that period.
- At/after gate → at most one **completed** pass per `(service_date, meal_period)`.
- Changing admin cutoff times moves the effective due time without rewriting crontab.
- `--force` bypasses the gate (ops / tests).

## CLI

```bash
python manage.py auto_skip_low_balance_meals
python manage.py auto_skip_low_balance_meals --meal-period lunch --date 2026-08-05
python manage.py auto_skip_low_balance_meals --force --dry-run --no-lock
```

| Flag | Meaning |
|------|---------|
| `--meal-period` | `lunch` or `dinner`; omit to evaluate both |
| `--date` | Service date `YYYY-MM-DD` (default business today) |
| `--dry-run` | Count candidates; no row or ledger writes |
| `--force` | Bypass cutoff+10 gate |
| `--no-lock` | Skip Python process lock (tests / emergency) |

Stdout includes `checked` / `skipped` / `preserved` / `failed` plus gate/lock/disabled flags.

## Locks

1. Shell flock: `tmp/locks/cron-wrapper-auto-skip-low-balance-meals.lock` (busy → exit 0)
2. Python lock: `tmp/locks/auto_meal_skip_{period}.lock` (busy → `lock_busy`, no mutate)
3. Ledger: completed `AutoMealSkipRun` → subsequent minutes exit as `already_completed`

## Interaction with other jobs

| Job | Interaction |
|-----|-------------|
| Auto-delivery | Continues to **exclude** low-balance blocked customers; after skip, terminal status blocks deliver+charge |
| Customer meal ON/OFF | Untouched; customer skips keep `skip_source=customer` |
| Resume cutoff-skip | Complementary: resume path uses note `cutoff_passed` when block clears after cutoff; this cron handles customers who **remain** blocked after cutoff+10 |
| Wallet / per-meal delivery fee | Never called on this path |

## History / clients

No new API. Existing admin and mobile delivery serializers already expose
`status`, `skip_source`, and `note`. After a successful pass those fields show
`skipped` / `system` / `Meal skipped due to low balance.`

## Ops

- Installer: `scripts/cron/install_managed_cron.sh` (idempotent managed block)
- Disable without removing cron: set `AUTO_MEAL_SKIP_ENABLED=False`
- First windows: check wrapper log for `checked` / `skipped` / `already_completed`
