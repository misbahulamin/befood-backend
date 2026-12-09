# Spec Delta

## ADDED Requirements

### Requirement: Delivery-fee billing wrapper follows shared runtime rules
The monthly delivery-fee billing wrapper MUST resolve absolute venv Python, `cd` to the project root, append to its dedicated log under `logs/`, and use non-blocking flock under `tmp/locks/` when available, matching existing managed cron wrappers.

#### Scenario: Billing wrapper records interpreter path
- **WHEN** `bash scripts/cron/run_monthly_delivery_fee_billing.sh` starts a successful management-command invocation
- **THEN** the wrapper log includes `PYTHON_BIN=` with an absolute interpreter path and runs the billing management command from the project root

## MODIFIED Requirements

### Requirement: Managed installer emits UTC schedules without CRON_TZ

`install_managed_cron.sh` MUST remain the sole crontab installer invoked by deploy, MUST NOT require deploy YAML changes, MUST NOT emit `CRON_TZ`, MUST `chmod +x` wrapper scripts, and MUST install absolute-path jobs inside `# BEGIN BEFOOD-MANAGED` … `# END BEFOOD-MANAGED` with comments stating host cron timezone is UTC and business timezone is Asia/Dhaka, using these UTC schedules:

- `0 9 * * *` → `run_auto_deliver.sh lunch` (15:00 Asia/Dhaka)
- `0 17 * * *` → `run_auto_deliver.sh dinner` (23:00 Asia/Dhaka)
- `0 2 * * *` → `run_wallet_threshold_check.sh` (08:00 Asia/Dhaka)
- `0 14 * * *` → `run_wallet_threshold_check.sh` (20:00 Asia/Dhaka)
- `30 2 * * *` → `run_monthly_delivery_fee_billing.sh` (08:30 Asia/Dhaka)
- `30 8 * * *` → `run_monthly_delivery_fee_billing.sh` (14:30 Asia/Dhaka)
- `30 12 * * *` → `run_monthly_delivery_fee_billing.sh` (18:30 Asia/Dhaka)

The installer MUST replace any previous managed block (including old `CRON_TZ` and Bangladesh-hour schedules) and MUST remain idempotent (running twice MUST NOT duplicate jobs). Existing non-billing managed jobs already present in the installer MUST remain registered.

#### Scenario: Idempotent install yields UTC jobs only

- **WHEN** `bash scripts/cron/install_managed_cron.sh` runs on a host whose system timezone is UTC
- **THEN** `crontab -l` MUST contain exactly one managed block including the auto-deliver, wallet-threshold, and monthly delivery-fee billing UTC schedules above, MUST include host/business timezone comments, MUST NOT contain `CRON_TZ`, and MUST NOT retain prior Asia/Dhaka hour fields (`15`, `23`, `8`, `20`) as Bangladesh-local cron hours inside the managed block

#### Scenario: Re-run replaces old CRON_TZ block

- **WHEN** the existing crontab still has a managed block with `CRON_TZ=Asia/Dhaka` and Bangladesh-hour schedules
- **THEN** re-running the installer MUST replace that block with the UTC schedules and MUST leave no duplicate auto-deliver, wallet-threshold, or delivery-fee billing lines outside the markers

#### Scenario: Delivery-fee billing schedules installed
- **WHEN** the installer runs successfully
- **THEN** the managed block contains three UTC invocations of `run_monthly_delivery_fee_billing.sh` at `30 2`, `30 8`, and `30 12`
