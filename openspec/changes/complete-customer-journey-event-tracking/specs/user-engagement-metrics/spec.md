# Spec Delta

## Purpose

Engagement sessions, unique active-user metrics, incremental aggregates, and enforceable raw-event retention so product analytics stay trustworthy and storage-bounded.

## ADDED Requirements

### Requirement: Sessions honor a thirty-minute inactivity timeout
The system SHALL continue an analytics session while activity occurs within the configured inactivity window (default 30 minutes) and MUST start a new session after that window expires. Background time MUST NOT count as active usage duration.

#### Scenario: Activity within timeout continues session
- **WHEN** a customer interacts again within 30 minutes of the last activity on the same installation
- **THEN** analytics continues the same session rather than inventing a new session

#### Scenario: Timeout starts a new session
- **WHEN** more than 30 minutes pass without activity and the customer returns
- **THEN** a new session is started

### Requirement: Web refresh and new tabs do not spam sessions
Within the inactivity window, browser refresh or an additional tab for the same browser installation MUST preserve session continuity rather than emitting redundant `session_started` spam for each load.

#### Scenario: Refresh within timeout reuses session
- **WHEN** a Flutter Web or web client refreshes within the inactivity window for the same installation
- **THEN** analytics does not create an unnecessary duplicate session start for that refresh

#### Scenario: Logout then different customer starts fresh identity
- **WHEN** customer A logs out and customer B logs in on the same browser installation
- **THEN** subsequent events attribute to customer B without permanently mixing A and B identities

### Requirement: DAU WAU and MAU count unique users
DAU, WAU, and MAU MUST count unique users for the period. A customer active on both mobile and web MUST count once in overall unique metrics. Summing daily DAU values MUST NOT be presented as unique active users; user-days MAY be exposed separately when needed.

#### Scenario: Cross-platform user counted once for MAU
- **WHEN** the same customer is active on Android and Web in the same month
- **THEN** overall MAU increments by one for that customer

#### Scenario: Zero first-day DAU does not invent users
- **WHEN** no unique users were active on a day
- **THEN** DAU for that day is zero

### Requirement: Aggregations are incremental and idempotent
Daily aggregation jobs MUST be safe to re-run for the same date without double-counting. Dashboards that depend on aggregates MUST expose last aggregated time when metrics are aggregate-backed.

#### Scenario: Re-run aggregation for same date
- **WHEN** the daily aggregation command is executed twice for the same date
- **THEN** stored aggregate metrics remain correct without duplication

### Requirement: Raw events older than retention are purgeable
The system SHALL provide a management command that deletes raw analytics events older than `ANALYTICS_RAW_EVENT_RETENTION_DAYS`, supports dry-run mode, deletes in batches, and MUST NOT delete required historical aggregates or non-analytics business transaction history.

#### Scenario: Dry-run reports purge candidates
- **WHEN** an operator runs the purge command in dry-run mode
- **THEN** the command reports how many raw events would be deleted without deleting them

#### Scenario: Purge deletes only expired raw events
- **WHEN** purge runs for real against events older than retention
- **THEN** expired raw events are deleted while newer raw events and aggregates remain
