# Spec Delta

## Purpose

Retries eligible pending monthly delivery-fee billings after wallet recharge and on subsequent scheduled runs without duplicate debits or duplicate customer notifications.

## ADDED Requirements

### Requirement: Insufficient balance leaves billing pending for retry
When a monthly billing attempt fails solely due to insufficient wallet funds or insufficient residual for the next meal, the system SHALL keep a pending billing record (or equivalent pending state) for that customer/subscription/month instead of permanently skipping collection.

#### Scenario: Balance too low during window
- **WHEN** an eligible monthly customer fails the minimum or residual balance check inside the billing window
- **THEN** billing status is pending with a machine-readable reason and no completed debit is created

### Requirement: Successful recharge schedules eligibility recheck
After a customer wallet recharge completes successfully, the system SHALL schedule or enqueue a recheck of that customer’s eligible pending monthly billing after the configured retry delay (default 10 minutes).

#### Scenario: Recharge then successful retry
- **WHEN** a pending monthly billing exists and a recharge later makes balance and residual checks pass
- **THEN** the system debits the fee once, marks the billing paid, and sends at most one success notification for that billing

### Requirement: Retry never double-charges or spam-notifies
Retry paths MUST re-validate eligibility, MUST NOT create a second wallet debit for an already paid billing month, and MUST NOT resend the same success notification for repeated retries of a paid billing.

#### Scenario: Retry after already paid
- **WHEN** a retry runs for a billing month that is already paid
- **THEN** the system performs no additional debit and sends no additional success notification

### Requirement: Overdue pending policy remains visible to admins
When the billing window ends with a still-pending monthly billing, the system SHALL retain an overdue/pending status visible to admins and MUST continue to apply the documented overdue policy for later retries or manual override without silent deletion.

#### Scenario: Window ends with pending
- **WHEN** day-of-month passes the configured billing end day and a customer still has pending monthly fee for that month
- **THEN** admin billing views show the pending/overdue state with the last failure reason
