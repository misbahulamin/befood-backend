# Spec Delta

## Purpose

Defines BeFood product engagement sessions and active-user metrics so DAU/WAU/MAU, retention, and feature usage reflect meaningful customer activity rather than background noise.

## ADDED Requirements

### Requirement: Analytics sessions use inactivity timeout
The system SHALL create and maintain analytics sessions with a configurable inactivity timeout defaulting to 30 minutes. Session start, last activity, end, duration, platform, and optional installation identity MUST be stored. Auth token lifetime rules remain separate from analytics session timeout.

#### Scenario: Activity within timeout extends session
- **WHEN** a user has an open analytics session and sends a meaningful event before the inactivity timeout
- **THEN** the same session's last activity is updated and a new session is not started

#### Scenario: Activity after timeout starts new session
- **WHEN** meaningful activity arrives after the inactivity timeout from the previous session's last activity
- **THEN** the system ends or treats the prior session as ended and starts a new analytics session

### Requirement: Active users require meaningful activity
DAU, WAU, and MAU MUST count distinct customers (or documented identity scope) who performed allowlisted meaningful events in the period. Background-only requests, push receipt alone, and token refresh MUST NOT qualify as meaningful activity.

#### Scenario: Screen view counts toward DAU
- **WHEN** a customer records an allowlisted screen_view or equivalent meaningful event on a calendar day
- **THEN** that customer is included in DAU for that day

#### Scenario: Token refresh alone does not count
- **WHEN** a device only refreshes an FCM or auth token with no allowlisted meaningful event
- **THEN** that activity alone MUST NOT mark the user as a DAU

### Requirement: Engagement aggregates are precomputed for dashboards
The system SHALL maintain aggregated daily (and documented weekly/monthly) engagement summaries used by admin analytics. Dashboard reads MUST NOT require full raw-event scans for standard KPI cards when aggregates exist for the requested period.

#### Scenario: Daily aggregate supports DAU card
- **WHEN** the daily aggregation job has run for date D and an admin requests overview KPIs including D
- **THEN** DAU is served from aggregated data for that date (or an equivalent documented rollup)

### Requirement: Retention and returning-user definitions are explicit
The system SHALL define and expose Day-1 / Day-7 / Day-30 retention, new vs returning active users, and inactive/recently-inactive cohorts using documented Asia/Dhaka (or project-standard) calendar boundaries. Cohort retention by registration month MUST be supported for admin analytics.

#### Scenario: Day-7 retention counts returners
- **WHEN** users who registered on day R perform meaningful activity on day R+7
- **THEN** they are counted in Day-7 retention for that registration cohort per documentation

#### Scenario: Returning active user distinguished from new
- **WHEN** a previously active user returns after being inactive and performs meaningful activity
- **THEN** analytics classifies them as returning rather than new for that period's returning metric
