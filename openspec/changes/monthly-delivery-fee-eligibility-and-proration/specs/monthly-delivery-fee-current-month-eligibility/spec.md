# Spec Delta

## Purpose

Ensures automatic monthly delivery-fee billing only charges customers who have at least one successful meal payment or consumption in the Asia/Dhaka billing month, and keeps unpaid skips retryable without marking the month paid.

## ADDED Requirements

### Requirement: Current-month meal success is required for automatic monthly fee deduction
Automatic monthly delivery-fee billing MUST debit a customer for a billing month only when that customer has at least one eligible successful meal payment or meal consumption whose business timestamp falls within that calendar month in the billing timezone (default Asia/Dhaka).

#### Scenario: Prior-month meal only
- **GIVEN** the billing month is December
- **AND** the customer’s last successful meal payment occurred on 12 November
- **AND** the customer has no successful meal payment in December
- **WHEN** automatic monthly delivery-fee billing runs for December
- **THEN** the system MUST NOT deduct December delivery fee from the wallet
- **AND** MUST NOT create a successful paid delivery-fee transaction for December
- **AND** MUST NOT send a delivery-fee success notification

#### Scenario: Current-month meal payment present
- **GIVEN** the billing month is December
- **AND** the customer has a successful meal payment on 8 December
- **WHEN** automatic monthly delivery-fee billing runs for December and other existing eligibility conditions pass
- **THEN** the system MAY deduct the December monthly delivery fee according to existing billing rules

### Requirement: Recharge and non-meal ledger activity do not satisfy meal eligibility
Wallet recharge credits and non-meal wallet activity MUST NOT count as successful meal payment or consumption for monthly delivery-fee eligibility.

#### Scenario: December recharge without meal payment
- **GIVEN** the customer’s last meal payment was in November
- **AND** the customer completed a wallet recharge in December
- **AND** the customer has no successful meal payment in December
- **WHEN** automatic monthly delivery-fee billing runs for December
- **THEN** the system MUST NOT deduct the December monthly delivery fee solely because of the recharge

### Requirement: Only successful meal payment sources count
Eligibility MUST use the system’s reliable meal payment or consumption source of truth. Failed, reversed, or refunded meal payments and delivery-fee transactions MUST NOT count as successful meal payment.

#### Scenario: Failed or refunded meal payment ignored
- **GIVEN** the only December meal-related payment for the customer is failed, reversed, or refunded
- **WHEN** automatic monthly delivery-fee billing evaluates December eligibility
- **THEN** the customer MUST be treated as having no successful December meal payment

### Requirement: Missing current-month meal leaves billing unpaid and retryable
When automatic billing skips a customer solely for lacking a successful current-month meal payment, the system MUST NOT mark that customer’s monthly delivery-fee record as paid for the billing month, MUST NOT send a success notification, and MUST leave the customer eligible for re-evaluation on a later automatic billing run in the same month after a successful meal payment occurs.

#### Scenario: Later meal unlocks same-month billing
- **GIVEN** a December automatic run skipped the customer for no December meal payment without marking paid
- **AND** the customer later has a successful meal payment in December
- **WHEN** a later automatic billing run processes December
- **THEN** the customer MUST be re-evaluated for December monthly delivery fee under existing eligibility rules

### Requirement: Per-meal delivery fee logic is unchanged
The current-month meal eligibility gate applies only to automatic monthly delivery-fee billing and MUST NOT change per-meal delivery-fee deduction behavior.

#### Scenario: Per-meal subscriber unaffected
- **GIVEN** a customer uses the per-meal delivery fee method
- **WHEN** an eligible meal is charged
- **THEN** per-meal delivery fee deduction continues under existing per-meal rules regardless of this monthly current-month gate
