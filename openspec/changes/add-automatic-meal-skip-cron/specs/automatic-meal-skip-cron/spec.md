# Spec Delta

## Purpose

Automatically system-skip still-scheduled meal slots for customers who remain low-balance meal-blocked shortly after each meal-off cutoff, without charging wallets or interfering with customer meal-off or auto-delivery.

## ADDED Requirements

### Requirement: Skip eligible low-balance blocked scheduled meals

For a target `service_date` and `meal_period` (`lunch` or `dinner`), the automatic meal-skip job SHALL select live deliveries that are still `scheduled` and whose customer has `meal_service_blocked_low_balance=true`. Each selected delivery MUST become `skipped` with `skip_source=system` and note exactly `Meal skipped due to low balance.`

#### Scenario: Blocked scheduled lunch is system-skipped

- **WHEN** the lunch skip job runs for business date `D` and a live lunch delivery on `D` is `scheduled` for a customer with `meal_service_blocked_low_balance=true`
- **THEN** that delivery becomes `skipped` with `skip_source=system` and note `Meal skipped due to low balance.`

#### Scenario: Blocked scheduled dinner is system-skipped

- **WHEN** the dinner skip job runs for business date `D` and a live dinner delivery on `D` is `scheduled` for a customer with `meal_service_blocked_low_balance=true`
- **THEN** that delivery becomes `skipped` with `skip_source=system` and note `Meal skipped due to low balance.`

### Requirement: Non-eligible slots are left unchanged

The job MUST NOT change deliveries that are already `delivered`, `skipped`, or `missed`; MUST NOT treat customer meal-off (`skip_source=customer`) as a low-balance skip target; MUST NOT skip when the customer’s low-balance block was cleared before the job evaluates the slot; and MUST NOT skip non-live / cancelled-parent deliveries.

#### Scenario: Customer meal-off is not retagged as low-balance skip

- **WHEN** a delivery is already `skipped` with `skip_source=customer` and the skip job runs for that period
- **THEN** the delivery remains customer-skipped and its note / skip source are not overwritten by the low-balance skip note

#### Scenario: Cleared block before run is not skipped

- **WHEN** a customer recharges and `meal_service_blocked_low_balance` becomes `false` before the skip job evaluates their still-`scheduled` slot
- **THEN** that slot remains `scheduled`

#### Scenario: Terminal statuses are immutable

- **WHEN** a delivery for the period is already `delivered`, `skipped`, or `missed`
- **THEN** the skip job leaves its status unchanged

### Requirement: No meal payment or delivery fee on auto-skip

System-skipping a meal via this job MUST NOT create a meal-payment wallet debit and MUST NOT deduct a delivery fee for that slot.

#### Scenario: Skip does not charge meal payment

- **WHEN** a blocked `scheduled` delivery is system-skipped by the automatic meal-skip job
- **THEN** no completed meal-payment debit exists for that delivery and wallet spendable balance is unchanged by the skip

#### Scenario: Skip does not deduct delivery fee

- **WHEN** a blocked `scheduled` delivery is system-skipped by the automatic meal-skip job
- **THEN** no delivery-fee deduction is created for that skip action

### Requirement: Cutoff-plus-ten schedule uses meal-off settings

The job SHALL become due for lunch at lunch meal-off cutoff plus exactly ten minutes, and for dinner at dinner meal-off cutoff plus exactly ten minutes, using `MealOffSettings` timezone and cutoff times (default timezone `Asia/Dhaka`). Changing admin cutoff times MUST move the effective due time without requiring a new deploy or manual crontab hour edit.

#### Scenario: Lunch runs ten minutes after lunch cutoff

- **WHEN** `lunch_off_time` is `02:00` in `Asia/Dhaka` and business time reaches `02:10` on the lunch service date
- **THEN** the lunch automatic meal-skip pass becomes due for that service date

#### Scenario: Dinner runs ten minutes after dinner cutoff

- **WHEN** `dinner_off_time` is `16:00` in `Asia/Dhaka` and business time reaches `16:10` on the dinner service date
- **THEN** the dinner automatic meal-skip pass becomes due for that service date

#### Scenario: Admin cutoff change moves due time

- **WHEN** an admin changes `dinner_off_time` from `16:00` to `17:00`
- **THEN** the dinner skip pass becomes due at `17:10` in the settings timezone without rewriting host crontab hours from the web process

#### Scenario: Before cutoff-plus-ten the pass does not mutate

- **WHEN** business time is still before the period’s cutoff plus ten minutes
- **THEN** the automatic meal-skip pass for that period MUST NOT skip deliveries

### Requirement: Idempotent execution and overlap safety

Repeating the same period pass for the same service date MUST NOT double-update already skipped rows. Concurrent overlapping runs MUST NOT corrupt status transitions. Auto-delivery MUST continue to exclude low-balance blocked customers and MUST NOT mark an already `skipped` slot as `delivered`.

#### Scenario: Second run is a no-op for already skipped rows

- **WHEN** the lunch skip pass successfully skipped eligible rows and runs again for the same service date
- **THEN** those rows remain a single `skipped` system skip and are not updated again with conflicting state

#### Scenario: Auto-delivery ignores skipped low-balance meals

- **WHEN** a delivery was system-skipped for low balance and auto-delivery later runs for that meal period
- **THEN** auto-delivery does not mark that delivery `delivered` and does not charge the wallet for it

### Requirement: Per-run operational counters

Each execution MUST record total checked candidates, total successfully skipped, and error count for operator logs.

#### Scenario: Summary counters logged

- **WHEN** a skip pass finishes processing a meal period
- **THEN** logs include checked count, skipped count, and error count for that run

### Requirement: History surfaces skipped status and reason

Admin and mobile meal-history representations that already expose delivery `status`, `skip_source`, and `note` MUST reflect the system-skipped low-balance rows after the job runs.

#### Scenario: History shows low-balance skip reason

- **WHEN** a delivery was system-skipped with note `Meal skipped due to low balance.`
- **THEN** admin and customer meal-history payloads for that delivery include `status=skipped` and the same note text
