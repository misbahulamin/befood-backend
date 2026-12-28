# Spec Delta

## Purpose

Gives verified admins a per-customer product analytics profile—registration attribution, usage, devices, business activity summary, and chronological product timeline—inside customer CRM.

## ADDED Requirements

### Requirement: Admin can view customer product analytics summary
The system SHALL provide a verified-admin endpoint for a customer `public_id` returning registration source/date, first login/first activity when known, last active date, total active days, total sessions, average session duration, most-used and last-used platforms, and installation summaries. Unknown customer MUST return `404`. Non-admins MUST be denied.

#### Scenario: Summary for active multi-platform customer
- **WHEN** a verified admin requests product analytics summary for a customer who registered on web and later used mobile
- **THEN** the response shows immutable web registration source, last/most-used platforms, and session/activity totals

#### Scenario: Unknown customer
- **WHEN** a verified admin requests product analytics for an unknown `public_id`
- **THEN** the system returns `404`

### Requirement: Admin can list customer installations
The system SHALL provide a verified-admin list of the customer's device installations including platform, device type, OS, app version, first seen, last seen, and installation status. Confirmed removal timestamps MUST appear only when a reliable signal was stored.

#### Scenario: Multiple devices listed
- **WHEN** a customer has two installations with different `installation_id` values
- **THEN** both appear in the admin installation list for that customer

### Requirement: Admin can view customer product activity timeline
The system SHALL provide a paginated chronological timeline of allowlisted product analytics events for the customer (registration, app open, screen/feature usage, subscription/recharge milestones when present). Timeline items MUST include event name/category, occurred_at, platform, and safe property summaries. The timeline MUST NOT invent events and MUST NOT expose chat bodies or payment credentials.

#### Scenario: Timeline ordered by time
- **WHEN** a verified admin requests the product activity timeline for a customer with registration and later subscription events
- **THEN** items are returned in chronological order with occurred_at and event identity

#### Scenario: Sensitive content excluded
- **WHEN** timeline items are returned for wallet or support-related events
- **THEN** responses omit passwords, OTPs, tokens, chat message bodies, and raw payment credentials
