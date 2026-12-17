# Spec Delta

## Purpose

Secure first-party product analytics event collection for BeFood customer journeys across Flutter, web, and authoritative backend business flows, with allowlisted catalogs, privacy protection, and deduplication.

## ADDED Requirements

### Requirement: Clients can submit single and batch analytics events
The system SHALL provide HTTP endpoints for submitting one analytics event or a batch of events. Each event MUST include a client-generated unique `event_id`, `event_name`, `platform`, and `occurred_at`. Batch requests MUST enforce a documented maximum size.

#### Scenario: Single event accepted
- **WHEN** a client posts a valid analytics event with a new `event_id`
- **THEN** the system persists the event and returns a success acknowledgement

#### Scenario: Batch event accepted
- **WHEN** a client posts a valid batch within the documented size limit
- **THEN** the system persists each new event and returns acceptance results as documented

#### Scenario: Oversized batch rejected
- **WHEN** a client posts more events than the documented batch maximum
- **THEN** the system rejects the request without inventing undocumented partial acceptance

### Requirement: Event ingest is idempotent by event_id
The system SHALL treat `event_id` as an idempotency key. Replaying the same `event_id` with the same fingerprint MUST NOT create a duplicate row. Conflicting reuse MUST return conflict without corrupting the original.

#### Scenario: Duplicate submission ignored safely
- **WHEN** a client resubmits an `event_id` already stored with matching fingerprint
- **THEN** the system does not create a second record and acknowledges duplicate/success

#### Scenario: Conflicting event_id rejected
- **WHEN** a client submits an existing `event_id` with a different fingerprint
- **THEN** the system returns conflict and keeps the original event unchanged

### Requirement: Only allowlisted journey event names are accepted
The system SHALL reject unknown `event_name` values. The allowlist MUST cover lifecycle, session, navigation, auth funnel, home interactions, package funnel, subscription funnel, wallet/recharge funnel, meal management, test/guest meal, inbox/support, profile/settings, and engagement milestones required by the product journey catalog.

#### Scenario: Unknown event name rejected
- **WHEN** a client submits an undocumented `event_name`
- **THEN** the system rejects the event and does not persist it as successful analytics

#### Scenario: Documented package impression accepted
- **WHEN** a client submits `package_card_impression` with allowlisted properties
- **THEN** the system accepts and persists the event

### Requirement: Event properties are allowlisted and privacy-safe
The system MUST NOT persist passwords, OTPs, auth tokens, payment credentials, private chat content, personal form free-text, full delivery street addresses, payment numbers, or keystroke streams. Properties MUST be stripped or rejected per documented policy.

#### Scenario: Sensitive property blocked
- **WHEN** a client includes a password or OTP field in event properties
- **THEN** the system rejects or strips the sensitive field and never stores the secret

#### Scenario: Copied payment number not stored
- **WHEN** a client emits `payment_number_copied`
- **THEN** the system MUST NOT store the copied payment number value in analytics properties

### Requirement: Authoritative server events own business outcomes
Registration completed, login success, subscription completed/cancelled, recharge success/failure/rejection, payment success, withdrawal outcomes, and meal delivered MUST be emit-able server-side. Client UI clicks MUST NOT be the sole source for financial or subscription success counts. Client/server duplicates MUST collapse via `business_key` or documented dedupe.

#### Scenario: Subscription completed is server authoritative
- **WHEN** subscription completion succeeds in the domain service and a client later sends a matching completion event
- **THEN** analytics stores a single logical completion for that business outcome

#### Scenario: Analytics failure does not roll back business transaction
- **WHEN** a wallet recharge succeeds but analytics emission fails
- **THEN** the recharge remains committed and analytics failure is logged without failing the customer transaction

### Requirement: Anonymous events can be linked after login
The system SHALL accept events with `anonymous_id` and nullable authenticated identity. After authentication, prior anonymous history MUST be linkable to that customer without creating a duplicate account.

#### Scenario: Anonymous then login links history
- **WHEN** events were stored under an `anonymous_id` and the same client later authenticates presenting that anonymous identity
- **THEN** customer analytics queries can attribute those linked events to that customer

### Requirement: Flow attempts carry stable flow identifiers
Subscription and recharge attempt flows MUST support a client-supplied `flow_id` (or equivalent) so repeated attempts by the same customer are distinguishable. Abandonment MUST be derived from attempt history and inactivity windows, not invented click events alone.

#### Scenario: Two subscription attempts remain distinct
- **WHEN** the same customer starts two subscription flows with different `flow_id` values
- **THEN** analytics can analyze each attempt separately

#### Scenario: Abandonment inferred from incomplete attempt
- **WHEN** a subscription `flow_id` has start events but no successful completion within the documented conversion window
- **THEN** funnel analytics may count the attempt as abandoned without requiring a dedicated abandon button event

### Requirement: Event ingest is rate limited
Anonymous and authenticated analytics ingest endpoints MUST be rate limited. Exceeding limits MUST return `429` with retry guidance when available without disabling unrelated core APIs.

#### Scenario: Rate limit exceeded
- **WHEN** a client exceeds the documented analytics ingest rate
- **THEN** the system returns `429` and does not accept the excess events
