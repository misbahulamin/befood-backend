# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers analytics raw-event retention purge
The repository-owned managed cron installer at `scripts/cron/install_managed_cron.sh` SHALL register an analytics raw-event retention purge job on a documented schedule inside the existing `# BEGIN BEFOOD-MANAGED` / `# END BEFOOD-MANAGED` block, without removing existing managed jobs. The installer MUST remain idempotent and MUST NOT require edits to `.github/workflows/deploy.yml`.

#### Scenario: Installer adds analytics purge job
- **WHEN** an operator or deploy hook runs `scripts/cron/install_managed_cron.sh`
- **THEN** the managed crontab contains the analytics retention purge wrapper alongside existing managed entries

#### Scenario: Reinstall does not duplicate purge job
- **WHEN** the installer is run twice
- **THEN** exactly one managed block remains and the purge job line is not duplicated

### Requirement: Analytics purge wrapper uses venv and logging
A dedicated wrapper script under `scripts/cron/` SHALL activate the project virtualenv, run the analytics raw-event purge management command, and append output to a log file under the project logs directory. Non-zero exits MUST be visible in that log.

#### Scenario: Purge wrapper failure visible in logs
- **WHEN** the analytics purge management command exits non-zero
- **THEN** stderr/stdout for that run is captured in the cron log for operator diagnosis
