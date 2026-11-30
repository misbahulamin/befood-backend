# Spec Delta

## Purpose

Defines controlled MCP write actions that call existing BeFood domain services under least-privilege scopes, with risk classification, preview/confirm gates, idempotency, and explicit prohibition of unsafe money-moving operations.

## ADDED Requirements

### Requirement: Actions call existing authoritative services
Consequential MCP actions MUST execute through existing domain service functions (subscription cancel, meal-off, funding review wrappers only where explicitly allowed, push campaign create/dispatch, support updates) and MUST NOT duplicate business mutation logic in the MCP layer.

#### Scenario: Meal-off uses existing meal-off service
- **WHEN** an authorized principal confirms a meal-off action for a delivery slot
- **THEN** the system invokes the existing meal-off service and preserves cutoff and guest-meal rules

### Requirement: Risk classification gates
The system SHALL classify each action tool as LOW, MEDIUM, HIGH, or PROHIBITED, and MUST refuse PROHIBITED tools; HIGH and MEDIUM tools MUST require preview plus backend confirmation before mutation.

#### Scenario: Prohibited wallet adjustment refused
- **WHEN** a client attempts an unrestricted wallet balance adjustment via MCP
- **THEN** the server rejects the operation as prohibited

### Requirement: Preview before irreversible mutations
For MEDIUM and HIGH risk actions, the system SHALL provide a preview payload describing intended side effects, and MUST bind confirmation to that preview fingerprint and expiry.

#### Scenario: Subscription cancel preview then confirm
- **WHEN** a principal requests cancel preview and later confirms with the matching confirmation artifact before expiry
- **THEN** the subscription cancel service runs once with the previewed parameters

### Requirement: Idempotency for non-idempotent writes
Action tools that may be retried MUST accept an idempotency key scoped to principal and operation, and MUST return the original result on safe replay with the same payload fingerprint.

#### Scenario: Duplicate campaign create with same key
- **WHEN** a principal retries push campaign creation with the same idempotency key and identical payload
- **THEN** the server returns the original campaign result without creating a second campaign

### Requirement: Prohibited money-moving operations
The system MUST NOT expose MCP tools that initiate bank/mobile-wallet payouts, unrestricted wallet credits/debits, or bypass admin funding review authorization rules.

#### Scenario: Direct payout tool not offered
- **WHEN** an AI client lists action tools
- **THEN** no tool initiates external money transfer or bypasses funding approval controls

### Requirement: Audit and recovery metadata on actions
Every executed action MUST write an audit record including before/after summary where available, actor, confirmation id, and recovery guidance reference for supported rollback paths.

#### Scenario: Support status update audited
- **WHEN** an authorized principal updates a support conversation status via MCP
- **THEN** the audit log stores actor, conversation id, prior status, new status, and confirmation id when required
