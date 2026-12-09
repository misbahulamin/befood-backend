# Spec Delta

## Purpose

Defines the Admin Frontend Settings page Support Auto Reply section so operators can enable, time, delay, and edit auto-reply templates without code changes.

## ADDED Requirements

### Requirement: Support Auto Reply section on admin settings

The Admin Frontend Settings page at `/admin/settings` SHALL include a **Support Auto Reply** section with: enable/disable toggle; support opening time; support closing time; auto-reply delay in minutes; during-hours message template; outside-hours message template; and a save action. Defaults shown on first load MUST match API defaults (10:00 AM, 10:00 PM, 5 minutes, documented BeFood copy).

#### Scenario: Section loads current settings

- **WHEN** a verified admin opens `/admin/settings` and the Support Auto Reply section mounts
- **THEN** the UI requests the verified-admin auto-reply settings GET and displays returned values

#### Scenario: Admin saves settings

- **WHEN** the admin edits valid fields and clicks Save
- **THEN** the UI PATCHes the settings API and shows success feedback on `200`

### Requirement: Client validation and error feedback

The Support Auto Reply UI MUST prevent saving empty templates or clearly invalid delay/time values before treating the request as success, and MUST surface API validation or permission errors without silently discarding the form.

#### Scenario: Empty template blocked or rejected visibly

- **WHEN** the admin clears a required template and attempts to save
- **THEN** the UI blocks submit or shows a validation/API error and does not treat the save as successful

#### Scenario: Permission or network error shown

- **WHEN** the PATCH fails with an error response
- **THEN** the UI shows an error message and retains editable field values for correction
