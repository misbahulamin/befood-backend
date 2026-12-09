# Spec Delta

## Purpose

Cancel active subscriptions that have stayed on a low-balance meal block longer than the admin-configured maximum, after checking the live delivery-fee method and package free-delivery flag, and email admins only the monthly customers who still owe that fee.

## ADDED Requirements

### Requirement: Only an over-long current block is eligible
The system MUST select a customer only when they have an active subscription, are currently low-balance meal-blocked with a block start, and the inclusive business-calendar days from that start through the run date are strictly greater than the configured maximum meal-block days.

#### Scenario: Exact maximum stays subscribed
- **WHEN** the configured maximum is 45 and the current block is 45 inclusive days
- **THEN** the subscription remains active

#### Scenario: One day over the maximum is eligible
- **WHEN** the configured maximum is 45 and the current block on an active subscription is 46 inclusive days
- **THEN** the customer is evaluated by the delivery-fee rules

#### Scenario: Not currently blocked
- **WHEN** the customer is not currently meal-blocked or the block start is missing
- **THEN** this job does not cancel the subscription

### Requirement: The pass runs one hour before dinner off
The system MUST run the pass only when local time in the meal-off settings timezone is at or after that business date's dinner off time minus one hour, and at most once for that target. Changing dinner off time MUST move the gate by the same amount. A missed earlier date MUST NOT be backfilled before the current date's gate.

#### Scenario: Before the gate
- **WHEN** dinner off time is 16:00 and local time is 14:59
- **THEN** no subscription is cancelled and no admin email is sent

#### Scenario: At the gate
- **WHEN** dinner off time is 16:00, local time is 15:00, and this target has not completed
- **THEN** eligible customers are evaluated once

#### Scenario: Dinner off time change
- **WHEN** dinner off time changes from 16:00 to 18:30 before 17:30 local time
- **THEN** the pass is not due at 15:00 and becomes due at 17:30

#### Scenario: No backfill of a missed date
- **WHEN** a previous target date never ran and local time is still before today's gate
- **THEN** that missed date does not cancel subscriptions

### Requirement: Free delivery cancels without a fee check
When the subscribed package has free delivery enabled, the system MUST cancel an otherwise eligible active subscription without checking delivery-fee payment, and MUST NOT include that customer in the due email.

#### Scenario: Free-delivery package
- **WHEN** an eligible customer's current package has free delivery, whether the method is per meal or monthly
- **THEN** the subscription is cancelled and the customer is absent from the due email

### Requirement: Per-meal customers skip the monthly fee check
When the package does not have free delivery and the subscription delivery-fee method is per meal, the system MUST cancel an eligible active subscription without requiring a monthly delivery-fee payment, and MUST NOT include that customer in the due email.

#### Scenario: Long block on per meal
- **WHEN** an eligible per-meal customer is not on a free-delivery package
- **THEN** the subscription is cancelled and the due email does not list them

### Requirement: Monthly cancel requires the latest fee to be paid
When the package does not have free delivery and the method is monthly, the system MUST cancel only if that customer's latest non-reversed delivery-fee payment is paid. A pending, processing, failed, or requires-review status MUST leave the subscription active and MUST include the customer in the due email for that pass.

#### Scenario: Latest payment is paid
- **WHEN** the latest non-reversed delivery-fee payment is paid
- **THEN** the subscription is cancelled and the customer is not in the due email

#### Scenario: Latest payment is unpaid
- **WHEN** the latest non-reversed delivery-fee payment is pending, processing, failed, or requires review and has an amount
- **THEN** the subscription stays active and the customer is included in the due email

### Requirement: Unresolved fee data is held for review
The system MUST NOT cancel, and MUST NOT add a due-email row, when the delivery-fee method is blank or unrecognized, the package free-delivery flag cannot be read, a monthly customer has no non-reversed delivery-fee payment, or that payment has no amount. It MUST record each such customer for manual review.

#### Scenario: Blank delivery-fee method
- **WHEN** an eligible customer has no delivery-fee method
- **THEN** the subscription stays active, the customer is not in the due email, and a manual-review record exists

#### Scenario: Monthly customer with no payment row
- **WHEN** an eligible monthly customer has no non-reversed delivery-fee payment
- **THEN** the subscription stays active and the customer is not listed as due

### Requirement: One due email or none
When the pass has at least one unpaid monthly customer, the system MUST send one HTML email to the existing verified-admin recipients. When it has none, the system MUST NOT send that email.

#### Scenario: Two unpaid monthly customers
- **WHEN** the pass finds two unpaid monthly customers with amounts
- **THEN** one email is sent and it contains both customers

#### Scenario: Nobody is due
- **WHEN** the pass cancels or holds customers and finds no unpaid monthly due
- **THEN** no admin email is sent

### Requirement: Due email rows show the billing facts
Each due-email row MUST include the customer name, mobile number, delivery-fee method, package name, last payment amount and date, payment month, delivered-meal count in that month, wallet balance, due amount, and payment status. The message MUST include a summary and the total due amount. Per-meal and free-delivery customers MUST NOT appear.

#### Scenario: Row contents and total
- **WHEN** an unpaid monthly customer is included in the email
- **THEN** that row shows the fields above and the message total equals the sum of the due amounts

#### Scenario: Excluded customers
- **WHEN** a per-meal or free-delivery customer is cancelled in the same pass
- **THEN** the email does not contain a row for that customer

### Requirement: Repeating the same target does not duplicate effects
A completed pass for a target date MUST NOT cancel the same subscription again and MUST NOT send a second due email. A resumed incomplete pass MUST NOT repeat a cancellation or email already recorded for that date.

#### Scenario: Second run the same day
- **WHEN** the job runs again after a completed pass for the same target date
- **THEN** no further cancellation occurs and no second email is sent

### Requirement: Cancellation reuses the existing system cancel outcome
Each automatic cancellation MUST use the existing system subscription cancellation, including scheduled-slot handling, a cancellation audit record, and clearing the low-balance meal block. This job MUST NOT debit the wallet and MUST NOT change per-meal fee deduction or monthly billing.

#### Scenario: System cancel audit
- **WHEN** the job cancels an eligible subscription
- **THEN** the subscription is system-cancelled, a cancellation audit record exists, and the meal block is cleared by that cancel path

#### Scenario: Wallet and billing stay untouched
- **WHEN** the job cancels or holds a customer
- **THEN** the wallet balance is unchanged by this job and per-meal and monthly billing behavior is unchanged

### Requirement: Each pass is traceable
Each pass MUST record the target time, how many customers were cancelled, held as due, or held for manual review, whether email was sent, and any errors. A failure for one customer MUST NOT stop processing of the others.

#### Scenario: One customer fails
- **WHEN** one eligible customer fails during the pass and others are valid
- **THEN** the valid customers are still processed and the failure is recorded
