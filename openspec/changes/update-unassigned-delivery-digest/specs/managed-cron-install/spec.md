# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers gated unassigned-delivery digest job

The managed cron installer at `scripts/cron/install_managed_cron.sh` SHALL register the unassigned-delivery digest wrapper on an every-minute UTC schedule inside the `# BEGIN BEFOOD-MANAGED` / `# END BEFOOD-MANAGED` block so runtime gating can follow MealOffSettings. The installer MUST remove any prior fixed evening/night unassigned-digest crontab lines (`0 12` / `0 16` UTC with evening/night slots) when replacing the managed block. The installer MUST remain idempotent and MUST NOT require edits to `.github/workflows/deploy.yml`.

#### Scenario: Installer adds minute unassigned digest job

- **WHEN** an operator or deploy hook runs `scripts/cron/install_managed_cron.sh`
- **THEN** the managed crontab contains an every-minute absolute-path invocation of the unassigned-delivery digest wrapper and does not retain the previous fixed 12:00/16:00 UTC evening/night digest lines

#### Scenario: Reinstall does not duplicate digest jobs

- **WHEN** the installer is run twice after the digest schedule change
- **THEN** exactly one managed block remains and the unassigned-digest minute job line is not duplicated
