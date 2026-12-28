# Spec Delta

## ADDED Requirements

### Requirement: Unassigned digest wrapper uses absolute venv Python and flock

The unassigned-delivery digest wrapper under `scripts/cron/` MUST resolve absolute venv Python via the shared cron env helper (same discovery order as other managed wrappers), MUST NEVER invoke bare `python`, MUST `cd` to the project root, MUST append output to `logs/cron-unassigned-delivery-digest.log`, and MUST use non-blocking flock under `tmp/locks/` when `flock` is available. Successful runs MUST log `PYTHON_BIN=` with the absolute interpreter path.

#### Scenario: Wrapper invokes gated digest command

- **WHEN** `bash scripts/cron/run_unassigned_delivery_digest.sh` runs successfully with a valid venv
- **THEN** the process MUST append to `logs/cron-unassigned-delivery-digest.log` and run `manage.py send_unassigned_delivery_digest` (or the updated command entrypoint that evaluates lunch and dinner gates) from the project root using the absolute interpreter

#### Scenario: Lock busy exits without duplicate work

- **WHEN** another digest wrapper already holds the flock
- **THEN** the new invocation MUST exit zero without starting a second overlapping manage.py run

### Requirement: Unassigned digest crontab is minute-gated not fixed wall clock

Host crontab for the unassigned-delivery digest MUST be every-minute UTC (or an equivalent frequent poll) and MUST NOT encode meal-off send times as fixed 18:00/22:00 Asia/Dhaka (12:00/16:00 UTC) evening/night slots. Actual send eligibility MUST be determined at runtime from MealOffSettings meal-off deadlines plus five minutes.

#### Scenario: Managed block has no fixed evening night digest slots

- **WHEN** `bash scripts/cron/install_managed_cron.sh` completes on a UTC host
- **THEN** the managed block MUST include the minute unassigned-digest wrapper and MUST NOT contain `0 12 * * *` / `0 16 * * *` evening/night unassigned-digest lines
