# Spec Delta

## Purpose

Per-customer product analytics summaries and chronological journey timelines for verified admins investigating individual BeFood customer behavior.

## ADDED Requirements

### Requirement: Admin can view per-customer product analytics summary
The system SHALL provide a verified-admin product summary for a customer including original registration source, first/last activity, most-used platform, session counts, average session duration, active days, most-viewed screen/package, subscription and recharge attempt counts, abandoned flows, last interaction, and installation history references.

#### Scenario: Summary for active customer
- **WHEN** a verified admin opens product analytics for a customer with known sessions and package views
- **THEN** the summary includes last active time, session count, and most-viewed package when available

#### Scenario: Unknown customer returns 404
- **WHEN** a verified admin requests product analytics for an unknown customer public id
- **THEN** the system returns `404`

### Requirement: Admin can view chronological customer journey timeline
The system SHALL provide a paginated chronological product-activity timeline of persisted analytics events for a customer, filterable by date range, event category, platform, and session. Timeline entries MUST include occurred time, event name, and safe metadata. The timeline MUST NOT invent events that were never stored.

#### Scenario: Journey shows package then subscribe then recharge
- **WHEN** a customer has stored package_view, subscribe_started, and wallet_recharge_success events
- **THEN** the timeline presents those events in chronological order with safe properties

#### Scenario: Sensitive fields excluded from timeline
- **WHEN** a stored event somehow contained a sensitive property key
- **THEN** the timeline response excludes that sensitive value

### Requirement: Timeline supports session grouping
The admin journey UI/API MUST support grouping events by session with expand/collapse or equivalent grouping so admins can inspect one session at a time.

#### Scenario: Events from two sessions group separately
- **WHEN** a customer has events under two different session ids
- **THEN** the admin can view those events grouped by session

### Requirement: Attempt and abandon signals are visible per customer
Where flow_id-based subscription or recharge attempts exist, the customer product summary or timeline filters MUST allow admins to see attempt counts and abandoned attempts derived from incomplete flows within the documented window.

#### Scenario: Abandoned subscription attempt listed
- **WHEN** a customer started a subscription flow_id that never completed within the conversion window
- **THEN** admin product analytics can surface that abandoned attempt without fabricating a completion
