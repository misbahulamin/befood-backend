# Spec Delta

## Purpose

Allows subscribed customers to cancel Guest Meal orders before the matching Lunch or Dinner Meal OFF deadline, with atomic refund, quota, kitchen demand, and rider meal-count updates.

## ADDED Requirements

### Requirement: Customer Guest Meal cancel before Meal OFF deadline

The system MUST allow a verified customer to cancel their own cancellable Guest Meal order while business time is strictly before that order’s meal-period Meal OFF deadline from MealOffSettings. Lunch orders use Lunch OFF; Dinner orders use Dinner OFF. At or after the deadline, cancel MUST be rejected by the backend.

#### Scenario: Cancel dinner guest meal before dinner off

- **WHEN** a Dinner Guest Meal for date `D` is active and business time is before Dinner OFF on `D`
- **THEN** the customer can cancel the order after a confirmation dialog

#### Scenario: Cancel at dinner off rejected

- **WHEN** business time is at or after Dinner OFF for that Dinner Guest Meal
- **THEN** the cancel request is rejected and the client disables the action with a deadline-passed reason

### Requirement: Non-cancellable Guest Meal statuses

Delivered or already cancelled Guest Meal orders MUST NOT be cancelled again. The customer app MUST hide or disable cancel for those rows, and the backend MUST reject attempts.

#### Scenario: Delivered guest meal cannot cancel

- **WHEN** a Guest Meal order status is delivered
- **THEN** cancel is rejected

### Requirement: Atomic cancel side effects

Successful Guest Meal cancellation MUST update order status, Guest Meal usage/quota counts per existing business rules, kitchen demand, and deliveryman total meal counts as applicable. If wallet debit occurred at create, refund MUST follow the existing refund policy inside the same database transaction as the cancel so partial or duplicate financial transactions cannot persist.

#### Scenario: Wallet refund on cancel

- **WHEN** a Guest Meal that debited the wallet is cancelled before deadline
- **THEN** exactly one refund transaction is recorded per policy and wallet/order histories reflect the cancel

#### Scenario: Demand counts decrease

- **WHEN** a scheduled Guest Meal is cancelled before deadline
- **THEN** kitchen demand and related meal counts no longer include that cancelled box as an active demand unit
