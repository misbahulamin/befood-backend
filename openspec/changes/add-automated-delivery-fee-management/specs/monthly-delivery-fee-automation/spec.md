# Spec Delta

## Purpose

Automates monthly delivery-fee collection for eligible monthly-method subscribers inside the admin billing window with eligibility checks, pricing snapshots, idempotent ledger debits, and auditable billing records.

## ADDED Requirements

### Requirement: Billing runs only inside the configured window when automation is enabled
The system SHALL process automatic monthly delivery-fee attempts only when automated billing is enabled and the current date in the billing timezone falls between the configured start and end day-of-month inclusive.

#### Scenario: Outside billing window
- **WHEN** the billing job runs on day 20 and the configured window is days 5–15
- **THEN** the job MUST NOT create new paid monthly fee debits for that run’s target month

#### Scenario: Inside billing window
- **WHEN** the billing job runs on day 7 with automation enabled
- **THEN** eligible monthly-method customers for the billing month are considered for deduction

### Requirement: Monthly fee amount follows meal period and subscriber-count tiers
For lunch-only or dinner-only monthly subscriptions, the system SHALL charge the configured monthly lunch or dinner fee. For Both, the system SHALL count distinct active eligible subscribers in the customer’s sub-location once per customer and apply the matching active pricing tier.

#### Scenario: Both with three active subscribers
- **WHEN** a Both monthly customer’s sub-location has three distinct active eligible subscribers and an active tier covers count 3
- **THEN** the billing amount equals that tier’s fee and the billing record stores the subscriber count and tier snapshot

#### Scenario: Lunch-only ignores Both tiers
- **WHEN** a lunch-only monthly customer is billed
- **THEN** the amount equals the configured monthly lunch fee regardless of sub-location subscriber count

### Requirement: Eligibility gates prevent unsafe or duplicate monthly charges
Before debiting, the system MUST verify active monthly-method subscription for the billing month, valid sub-location (for Both pricing), no successful paid record for the same customer/subscription/month, wallet not frozen, balance ≥ configured minimum, and residual balance after fee ≥ the customer’s next eligible scheduled meal charge amount.

#### Scenario: Insufficient residual for next meal
- **WHEN** wallet balance is 400.00, monthly fee is 350.00, and next scheduled meal price is 75.00
- **THEN** the system MUST NOT debit the fee and MUST leave or set billing status pending/failed with a reason that upcoming meal funds would be insufficient

#### Scenario: Already paid same month
- **WHEN** a paid monthly billing record already exists for the customer, subscription, and billing month
- **THEN** a second automatic or concurrent attempt MUST NOT create another completed debit

### Requirement: Successful monthly debit writes snapshot billing record and ledger link
On success the system SHALL create or finalize a billing record with customer, subscription, billing month/year, fee type, meal period, sub-location, subscriber count used, applied tier, amount, deduction timestamp, wallet transaction reference, and status `paid`, all inside a database transaction with the wallet debit.

#### Scenario: Paid record retains historical amount after admin changes tiers
- **WHEN** admin later changes Both tier fees after a paid December billing of 350.00
- **THEN** the December billing record amount remains 350.00 and is not rewritten

### Requirement: Missing method or sub-location requires review
Customers who are otherwise active but lack a stored fee method, lack a valid sub-location when required for pricing, or cannot be priced safely MUST be marked `requires_review` (or equivalent) and MUST NOT be charged automatically with a guessed amount.

#### Scenario: No sub-location for Both
- **WHEN** a Both monthly subscriber has no assigned sub-location during billing
- **THEN** billing status becomes requires review and no wallet debit occurs

### Requirement: Billing job is batched and duplicate-safe
The automatic billing worker MUST process customers in batches without loading the entire eligible set into a single unbounded query result for mutation, MUST use locking or unique constraints so concurrent workers cannot double-charge the same billing key, and MUST NOT run the full billing process inside ordinary customer API requests.

#### Scenario: Concurrent job runs
- **WHEN** two billing workers attempt the same customer/subscription/month concurrently
- **THEN** at most one completed paid debit and one paid billing record result
