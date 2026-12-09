# Spec Delta

## ADDED Requirements

### Requirement: Managed installer registers the long meal-block job
The managed cron installer MUST add one every-minute invocation of the long meal-block wrapper inside the existing managed crontab block. It MUST NOT remove existing managed jobs and MUST NOT require a deploy workflow edit. Running the installer again MUST NOT duplicate that line.

#### Scenario: Installer adds the minute job
- **WHEN** an operator or deploy hook runs the managed cron installer
- **THEN** the managed block contains one every-minute invocation of the long meal-block wrapper

#### Scenario: Reinstall does not duplicate the job
- **WHEN** the installer runs twice
- **THEN** the long meal-block wrapper appears once in the managed block
