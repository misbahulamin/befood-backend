# Spec Delta

## MODIFIED Requirements

### Requirement: Wrappers preserve project root, flock, and logging

Each wrapper MUST `cd` to the resolved project root (directory containing `manage.py`), append run output to the existing log path under `logs/`, and use non-blocking flock on the existing lock file under `tmp/locks/` when `flock` is available. Locking and logging MUST NOT be removed. Management command names and flags MUST remain unchanged for existing jobs (`check_wallet_balance_thresholds`; `auto_deliver_meals --meal-period lunch|dinner`). The delivery-ensure wrapper MUST run `ensure_subscription_deliveries` with the same project-root, flock, and logging conventions.

#### Scenario: Wallet threshold wrapper keeps behavior

- **WHEN** `bash scripts/cron/run_wallet_threshold_check.sh` runs successfully with a valid venv
- **THEN** the process MUST append to `logs/cron-wallet-threshold-check.log` and run `manage.py check_wallet_balance_thresholds` from the project root

#### Scenario: Auto-deliver wrapper keeps meal period behavior

- **WHEN** `bash scripts/cron/run_auto_deliver.sh lunch` runs successfully with a valid venv
- **THEN** the process MUST append to `logs/cron-auto-deliver-lunch.log` and run `manage.py auto_deliver_meals --meal-period lunch`

#### Scenario: Dinner auto-deliver log path preserved

- **WHEN** `bash scripts/cron/run_auto_deliver.sh dinner` runs successfully with a valid venv
- **THEN** the process MUST append to `logs/cron-auto-deliver-dinner.log`

#### Scenario: Delivery-ensure wrapper keeps conventions

- **WHEN** `bash scripts/cron/run_ensure_subscription_deliveries.sh` runs successfully with a valid venv
- **THEN** the process MUST append to `logs/cron-ensure-subscription-deliveries.log` and run `manage.py ensure_subscription_deliveries` from the project root

### Requirement: Managed installer emits UTC schedules without CRON_TZ

`install_managed_cron.sh` MUST remain the sole crontab installer invoked by deploy, MUST NOT require deploy YAML changes, MUST NOT emit `CRON_TZ`, MUST `chmod +x` wrapper scripts, and MUST install absolute-path jobs inside `# BEGIN BEFOOD-MANAGED` … `# END BEFOOD-MANAGED` with comments stating host cron timezone is UTC and business timezone is Asia/Dhaka, using these UTC schedules:

- `0 9 * * *` → `run_auto_deliver.sh lunch` (15:00 Asia/Dhaka)
- `0 17 * * *` → `run_auto_deliver.sh dinner` (23:00 Asia/Dhaka)
- `0 2 * * *` → `run_wallet_threshold_check.sh` (08:00 Asia/Dhaka)
- `0 14 * * *` → `run_wallet_threshold_check.sh` (20:00 Asia/Dhaka)
- `0 22 * * *` → `run_ensure_subscription_deliveries.sh` (04:00 Asia/Dhaka)

Existing unassigned-digest managed entries MUST be preserved when present. The installer MUST replace any previous managed block (including old `CRON_TZ` and Bangladesh-hour schedules) and MUST remain idempotent (running twice MUST NOT duplicate jobs).

#### Scenario: Idempotent install yields UTC jobs only

- **WHEN** `bash scripts/cron/install_managed_cron.sh` runs on a host whose system timezone is UTC
- **THEN** `crontab -l` MUST contain exactly one managed block with the auto-deliver, wallet-threshold, and delivery-ensure UTC schedules above (plus preserved unassigned-digest entries when present), MUST include host/business timezone comments, MUST NOT contain `CRON_TZ`, and MUST NOT retain prior Asia/Dhaka hour fields (`15`, `23`, `8`, `20`) inside the managed block

#### Scenario: Re-run replaces old CRON_TZ block

- **WHEN** the existing crontab still has a managed block with `CRON_TZ=Asia/Dhaka` and Bangladesh-hour schedules
- **THEN** re-running the installer MUST replace that block with the UTC schedules and MUST leave no duplicate auto-deliver, wallet-threshold, or delivery-ensure lines outside the markers
