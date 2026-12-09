# Spec Delta

## Purpose

Defines admin-facing APIs and UI contracts for delivery fee settings, sub-location billing preview, delivery-zone fee context, customer delivery-fee tab enrichment, and authorized manual override through the shared billing service.

## ADDED Requirements

### Requirement: Admin settings API manages delivery fee configuration
Authorized admins SHALL be able to read and update delivery fee methods, amounts, Both tiers, billing schedule, and automation flags through authenticated admin web APIs with validation errors for invalid ranges or windows.

#### Scenario: Save configuration
- **WHEN** a verified admin submits a valid delivery fee configuration payload
- **THEN** the system persists the settings and subsequent estimate/billing reads use the new values

#### Scenario: Unauthorized update rejected
- **WHEN** a non-admin customer attempts to update global delivery fee settings
- **THEN** the system rejects the request with 401 or 403

### Requirement: Billing preview is read-only
The system SHALL provide an admin billing preview for a selected sub-location that returns active subscriber totals by lunch/dinner/both, matched tier, fee amount, and projected collection without performing any wallet debit.

#### Scenario: Preview does not charge
- **WHEN** an admin requests billing preview for a sub-location with eligible subscribers
- **THEN** the response includes counts and projected amounts and wallet balances remain unchanged

### Requirement: Delivery zones expose fee context per sub-location
Admin delivery-zone views/APIs SHALL expose per sub-location active subscriber counts by meal period, matched monthly pricing tier, fee amount, and billing progress summary without creating a duplicate location hierarchy.

#### Scenario: Sub-location fee metrics
- **WHEN** an admin opens delivery zone details that include a sub-location with active subscribers
- **THEN** the sub-location payload includes the fee context fields needed to explain how monthly fees are determined

### Requirement: Customer delivery tab shows fee context and history
Admin customer delivery-fee context SHALL include wallet balance, active subscription, meal period, fee method, sub-location, current billing month status/reason, applicable amount, next-meal reserve requirement, and paginated payment history with subscriber-count and wallet transaction references when present.

#### Scenario: Pending reason shown
- **WHEN** a customer’s current month monthly fee is pending due to insufficient residual balance
- **THEN** the admin delivery tab shows pending status and that reason

### Requirement: Manual override uses shared billing protections
Authorized admins MAY collect a pending monthly delivery fee manually, but the override MUST use the same billing service, eligibility/idempotency protections, and unique month constraints so a second collection for an already paid month is rejected.

#### Scenario: Manual deduct after automatic paid rejected
- **WHEN** an admin attempts manual monthly fee deduction for a month already paid automatically
- **THEN** the system rejects the duplicate and does not create another debit
