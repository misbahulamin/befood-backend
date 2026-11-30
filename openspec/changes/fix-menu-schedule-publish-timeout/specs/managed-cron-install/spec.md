# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers subscription delivery-ensure job

The repository-owned managed cron installer at `scripts/cron/install_managed_cron.sh` SHALL register a daily subscription delivery-ensure job inside the existing `# BEGIN BEFOOD-MANAGED` / `# END BEFOOD-MANAGED` block, without removing existing auto-delivery, wallet-threshold, or unassigned-digest jobs. The installer MUST remain idempotent and MUST NOT require edits to `.github/workflows/deploy.yml`.

#### Scenario: Installer adds daily delivery-ensure job

- **WHEN** an operator or deploy hook runs `scripts/cron/install_managed_cron.sh`
- **THEN** the managed crontab contains a subscription delivery-ensure wrapper invocation on the documented daily UTC schedule alongside existing managed jobs

#### Scenario: Reinstall does not duplicate delivery-ensure jobs

- **WHEN** the installer is run twice after a schedule or path change
- **THEN** exactly one managed block remains and delivery-ensure job lines are not duplicated

### Requirement: Delivery-ensure wrapper uses venv and logging

A dedicated wrapper script under `scripts/cron/` SHALL resolve the project virtualenv Python, run the `ensure_subscription_deliveries` management command, and append output to a log file under the project logs directory. Non-zero exits MUST be visible in that log.

#### Scenario: Delivery-ensure wrapper failure visible in logs

- **WHEN** the delivery-ensure management command exits non-zero
- **THEN** stderr/stdout for that run is captured in the cron log for operator diagnosis
