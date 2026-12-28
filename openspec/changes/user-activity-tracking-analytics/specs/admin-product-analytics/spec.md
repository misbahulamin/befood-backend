# Spec Delta

## Purpose

Verified-admin APIs that power BeFood User Analytics dashboards: registration, platform, installation, engagement, feature usage, conversion funnels, retention, filters, and CSV export.

## ADDED Requirements

### Requirement: Overview KPIs with period comparison
The system SHALL provide a verified-admin overview endpoint returning documented KPIs including total registered users, mobile vs web registrations, installations, active users today, DAU, WAU, MAU, returning users, inactive users, and possibly uninstalled users. Each KPI MUST include percentage change versus the previous comparable period when prior data exists.

#### Scenario: Admin loads overview for last 7 days
- **WHEN** a verified admin requests overview analytics for the last 7 days
- **THEN** the response includes the documented KPI set with previous-period comparison fields

#### Scenario: Non-admin denied
- **WHEN** a non-verified-admin caller requests overview analytics
- **THEN** the system returns `401` or `403`

### Requirement: Registration and platform analytics endpoints
The system SHALL expose verified-admin endpoints for registration trends and source distribution, and for platform breakdowns (Android, iOS, web, cross-platform), session counts/durations, and app version / OS / device-type distributions over an allowlisted date range.

#### Scenario: Mobile vs web registration distribution
- **WHEN** a verified admin requests registration analytics for a period with both sources
- **THEN** the response includes counts (or series) for `mobile_app` and `web_app`

#### Scenario: Unsupported filter rejected
- **WHEN** a verified admin supplies an unsupported analytics filter key or operator
- **THEN** the system returns `400` and does not apply arbitrary field filters

### Requirement: Installation and uninstall analytics distinguish signal strength
Installation analytics MUST report first opens, active/inactive/possibly uninstalled/confirmed removal counts, trends, and version distribution. Confirmed removal and probable/possible uninstall metrics MUST be separate fields so admins cannot confuse them.

#### Scenario: Possibly uninstalled separate from confirmed
- **WHEN** installations exist in both `possibly_uninstalled` and `confirmed_removal` states
- **THEN** admin installation analytics exposes both counts distinctly

### Requirement: Feature usage and conversion funnel analytics
The system SHALL provide feature-usage aggregates (users, events, trends) for allowlisted features and a conversion funnel covering at least: registration → first login → package view → subscribe started → subscription completed → first meal payment → first meal delivered, plus documented conversion rates and drop-off visibility.

#### Scenario: Funnel shows drop-off stage
- **WHEN** many users view packages but fewer complete subscription in the period
- **THEN** funnel analytics shows smaller counts at later stages so drop-off is visible

### Requirement: Retention analytics and CSV export
The system SHALL provide retention/cohort analytics endpoints and CSV export for allowlisted analytics datasets. Exports MUST respect the same authorization and filter allowlist as interactive queries and MUST NOT include secrets or raw PII beyond documented admin fields.

#### Scenario: CSV export for filtered registration series
- **WHEN** a verified admin requests CSV export for registration analytics with a valid date range and platform filter
- **THEN** the system returns a CSV downloadable representation of the allowlisted columns

#### Scenario: Date presets and custom range
- **WHEN** a verified admin selects today, last 7 days, last 30 days, this month, previous month, or a custom range
- **THEN** analytics endpoints apply the resolved Asia/Dhaka (or documented) period consistently across KPIs and charts
