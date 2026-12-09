# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers automatic meal-skip job

The repository-owned managed cron installer at `scripts/cron/install_managed_cron.sh` SHALL register the automatic low-balance meal-skip wrapper inside the existing `# BEGIN BEFOOD-MANAGED` / `# END BEFOOD-MANAGED` block without removing existing auto-delivery, wallet-threshold, or other managed jobs. The installer MUST remain idempotent and MUST NOT require edits to `.github/workflows/deploy.yml`.

#### Scenario: Installer adds meal-skip wrapper

- **WHEN** an operator or deploy hook runs `scripts/cron/install_managed_cron.sh`
- **THEN** the managed crontab contains the automatic meal-skip wrapper invocation alongside existing managed entries

#### Scenario: Reinstall does not duplicate meal-skip jobs

- **WHEN** the installer is run twice after a path or comment change
- **THEN** exactly one managed block remains and the meal-skip job line is not duplicated

### Requirement: Meal-skip schedule follows settings without CRON_TZ

The installed meal-skip host schedule MUST use UTC cron (no `CRON_TZ`) and MUST rely on runtime gating against `MealOffSettings` cutoffs plus ten minutes so admin cutoff edits move effective execution without baking Bangladesh wall-clock hours into the installer for that job.

#### Scenario: Host line stays every-minute UTC

- **WHEN** the installer writes the meal-skip managed entry
- **THEN** the host crontab uses an every-minute UTC schedule for that wrapper and does not introduce `CRON_TZ`
