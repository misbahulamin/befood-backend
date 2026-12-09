# Spec Delta

## Purpose

Owns Support Auto Reply configuration: enablement, Asia/Dhaka support hours, delay minutes, and versioned during/outside-hours message templates exposed to verified admins.

## ADDED Requirements

### Requirement: Singleton auto-reply settings with defaults

The system SHALL persist a single Support Auto Reply settings record with: `is_enabled` (default false or true per seed docs), support opening time default `10:00`, closing time default `22:00` (Asia/Dhaka wall clock), `delay_minutes` default `5`, and two template bodies for during-hours and outside-hours using the documented BeFood default copy when first created.

#### Scenario: First load creates defaults

- **WHEN** a verified admin loads auto-reply settings and no row exists yet
- **THEN** the system returns defaults including 10:00–22:00 Asia/Dhaka, delay 5 minutes, and the documented during/outside default templates

### Requirement: Verified-admin settings GET and PATCH

The system SHALL expose verified-admin web endpoints to read and update Support Auto Reply settings (path under `/api/v1/web/support/` documented in frontend docs). Unauthenticated callers MUST receive `401`. Authenticated non-admins MUST receive `403`. PATCH MUST validate delay minutes as a positive integer within a documented max, times as valid HH:MM, and non-empty templates when provided.

#### Scenario: Admin updates delay and templates

- **WHEN** a verified admin PATCHes valid delay minutes and template text
- **THEN** the system responds `200` with the updated settings values

#### Scenario: Non-admin denied

- **WHEN** an authenticated customer requests the auto-reply settings endpoint
- **THEN** the system responds `403 Forbidden`

#### Scenario: Invalid delay rejected

- **WHEN** a verified admin PATCHes `delay_minutes` as zero, negative, or above the documented maximum
- **THEN** the system rejects with a validation error and does not change stored settings

### Requirement: Template versioning on content change

The system SHALL store during-hours and outside-hours templates as versioned records. When an admin changes template text, the system MUST create a new template version rather than rewriting prior versions. Historical support messages that referenced an older version MUST keep their stored message body unchanged.

#### Scenario: Edit creates new version

- **WHEN** a verified admin saves a changed during-hours template body
- **THEN** a new template version becomes current and previously sent auto-reply message bodies remain unchanged

#### Scenario: Unchanged template reuses version

- **WHEN** a verified admin saves settings without changing a template body
- **THEN** the system MUST NOT create a redundant new version for that unchanged template
