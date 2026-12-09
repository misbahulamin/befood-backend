# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers monthly delivery-fee billing jobs
The managed cron installer SHALL register the monthly delivery-fee billing wrapper at least twice per Asia/Dhaka day inside the existing `# BEGIN BEFOOD-MANAGED` / `# END BEFOOD-MANAGED` block, without removing existing auto-delivery, wallet-threshold, or other managed jobs, and without requiring deploy YAML edits.

#### Scenario: Installer adds delivery-fee billing entries
- **WHEN** an operator or deploy hook runs `scripts/cron/install_managed_cron.sh`
- **THEN** the managed crontab contains absolute-path invocations of the monthly delivery-fee billing wrapper on the configured UTC schedules

#### Scenario: Reinstall does not duplicate billing jobs
- **WHEN** the installer is run twice after a schedule or path change
- **THEN** exactly one managed block remains and delivery-fee billing job lines are not duplicated

### Requirement: Delivery-fee billing wrapper uses venv and logging
A dedicated wrapper script under `scripts/cron/` SHALL resolve the project venv Python, run the monthly delivery-fee billing management command, append output to a project log file, and use non-blocking flock when available.

#### Scenario: Wrapper failure visible in logs
- **WHEN** the monthly delivery-fee billing management command exits non-zero
- **THEN** stderr/stdout for that run is captured in the cron log for operator diagnosis
