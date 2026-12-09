# Spec Delta

## Purpose

Adds an idempotent per-meal delivery fee to wallet charges for delivered meals when the customer’s subscription uses the per-meal delivery fee method.

## ADDED Requirements

### Requirement: Per-meal fee is charged with eligible delivered meals
When a subscription’s delivery fee method is `per_meal` and per-meal charging is enabled, the system SHALL debit the configured per-meal delivery fee for each successfully charged delivered meal in addition to the meal price, using the wallet ledger path.

#### Scenario: Lunch delivery charges meal plus fee
- **WHEN** a `per_meal` subscriber’s lunch delivery is charged with meal price 78.00 and configured per-meal fee 10.00
- **THEN** the wallet is debited for the meal payment and a distinct delivery-fee debit of 10.00 for that delivery, totaling 88.00 reduction

#### Scenario: Monthly method excludes per-meal fee
- **WHEN** a `monthly` subscriber’s delivered meal is charged
- **THEN** the system charges the meal price only and MUST NOT add a per-meal delivery fee debit

### Requirement: Per-meal fee is idempotent per delivery
The system MUST ensure at most one successful per-meal delivery fee debit exists per charged delivery.

#### Scenario: Retry after delivered charge
- **WHEN** the same delivered meal charge path is retried after a successful meal and per-meal fee debit
- **THEN** neither the meal payment nor the per-meal delivery fee is debited a second time

### Requirement: Per-meal fee is identifiable in accounting
The system SHALL record per-meal delivery fee debits so wallet history and admin reports can distinguish them from meal payments and monthly delivery fees.

#### Scenario: History separates meal and fee
- **WHEN** a customer views wallet history after a per-meal charge
- **THEN** meal payment and per-meal delivery fee appear as separately identifiable entries or structured components with delivery references
