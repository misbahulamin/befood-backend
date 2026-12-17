# Spec Delta

## Purpose

Centralized first-party product analytics event collection for BeFood customers across mobile, web, and authoritative backend business flows, with safe ingest and deduplication.

## ADDED Requirements

### Requirement: Clients can submit single and batch analytics events
The system SHALL provide authenticated and anonymous-capable HTTP endpoints for submitting one analytics event or a batch of events. Each event MUST include a client-generated unique `event_id`, `event_name`, `platform`, and `occurred_at`. Batch requests MUST accept a documented maximum size and reject oversized batches with `400` or `422`.

#### Scenario: Single event accepted
- **WHEN** a client posts a valid analytics event with a new `event_id`
- **THEN** the system persists the event and returns a success acknowledgement

#### Scenario: Batch event accepted
- **WHEN** a client posts a valid batch of analytics events within the documented size limit
- **THEN** the system persists each new event and returns per-event or aggregate acceptance results as documented

#### Scenario: Oversized batch rejected
- **WHEN** a client posts more events than the documented batch maximum
- **THEN** the system rejects the request without partially inventing undocumented acceptance

### Requirement: Event ingest is idempotent by event_id
The system SHALL treat `event_id` as an idempotency key scoped to analytics ingest. Replaying the same `event_id` with the same payload MUST NOT create a duplicate analytics row. Reusing an `event_id` with a conflicting payload MUST return `409` or a documented conflict result without corrupting the original event.

#### Scenario: Duplicate submission ignored safely
- **WHEN** a client resubmits an event with an `event_id` already stored and matching payload fingerprint
- **THEN** the system does not create a second analytics record and returns a success or duplicate-acknowledged response

#### Scenario: Conflicting event_id rejected
- **WHEN** a client submits an existing `event_id` with a different payload fingerprint
- **THEN** the system returns a conflict-style response and keeps the original event unchanged

### Requirement: Invalid events are rejected without silent accept
The system SHALL validate event name against an allowlisted catalog (or documented category rules), required fields, platform enum, and timestamp sanity (not absurdly far in the future). Invalid events MUST be rejected with `400`/`422` field errors. Unknown filter-like properties that violate privacy policy MUST be stripped or rejected per documentation.

#### Scenario: Unknown event name rejected
- **WHEN** a client submits an event with an undocumented `event_name`
- **THEN** the system rejects the event and does not persist it as a successful analytics record

#### Scenario: Future timestamp beyond tolerance rejected
- **WHEN** a client submits `occurred_at` beyond the documented future skew tolerance
- **THEN** the system rejects the event

### Requirement: Sensitive fields are never stored in analytics events
The system MUST NOT persist passwords, OTPs, auth tokens, payment credentials, raw chat message content, raw email, raw phone, or delivery street address inside analytics event properties. Device identifiers MUST be random installation UUIDs, not IMEI or hardware serial numbers.

#### Scenario: Password property rejected or redacted
- **WHEN** a client includes a password-like field in event properties
- **THEN** the system rejects the event or strips the sensitive field per documented policy and never stores the secret

#### Scenario: Chat content not stored
- **WHEN** a client attempts to send chat message body content as an analytics property
- **THEN** the system does not persist the message body in analytics storage

### Requirement: Authoritative server events do not duplicate client business events
Registration completed, subscription completed, wallet recharge success/failure, payment success/failure, and meal delivered MUST be emit-able as authoritative server-side analytics events. When both client and server emit the same business outcome, the system MUST deduplicate so only one analytics record exists for that business fact (via shared idempotency key or documented business-key dedupe).

#### Scenario: Server subscription completed is authoritative
- **WHEN** subscription completion succeeds in the domain service and a client also later sends a matching subscription-completed client event
- **THEN** analytics stores a single logical completion record for that subscription outcome

#### Scenario: Analytics failure does not roll back business transaction
- **WHEN** a wallet recharge succeeds but analytics emission fails
- **THEN** the recharge remains committed and analytics failure is logged/handled without failing the customer-facing transaction

### Requirement: Anonymous events can be linked after login
The system SHALL accept events with `anonymous_id` and nullable `user_id`. After a customer authenticates, the system SHALL support linking prior anonymous analytics identity to that customer without creating a duplicate customer account.

#### Scenario: Anonymous then login links history
- **WHEN** events were stored under an `anonymous_id` and the same client later authenticates as customer A with that anonymous identity presented
- **THEN** subsequent queries for customer A can attribute those linked events to customer A

#### Scenario: Linking does not create second customer
- **WHEN** anonymous analytics are linked to an existing customer
- **THEN** the system does not create another `User`/`CustomerProfile`

### Requirement: Event ingest is rate limited
Anonymous and authenticated analytics ingest endpoints MUST be rate limited. Exceeding limits MUST return `429` with retry guidance when available. Rate limiting MUST NOT disable unrelated core business APIs.

#### Scenario: Burst anonymous ingest throttled
- **WHEN** an anonymous client exceeds the documented ingest rate
- **THEN** the system returns `429` for further analytics submissions in that window
