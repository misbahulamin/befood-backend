# Spec Delta

## MODIFIED Requirements

### Requirement: Meal service block below meal-stop threshold

The system SHALL set a customer-level meal-service block when a subscribed customer’s spendable wallet balance is strictly less than the configured `meal_stop_threshold`. While blocked, automated meal delivery processing for that customer MUST NOT run. After each meal period’s meal-off cutoff plus ten minutes, the automatic meal-skip cron MUST system-skip that customer’s still-`scheduled` live slots for that period while the block remains active. Manual admin mark-delivery and existing customer meal-off flows MUST remain available.

#### Scenario: Balance falls below meal-stop threshold

- **WHEN** a subscribed customer’s spendable balance is `170.00` and `meal_stop_threshold` is `200.00`
- **THEN** the system marks the customer’s meal service as blocked for low balance and excludes them from auto meal-delivery eligibility

#### Scenario: Auto-delivery skips blocked customer

- **WHEN** auto meal delivery runs for a meal period and a customer is meal-service blocked for low balance with `scheduled` slots that day
- **THEN** those slots are not auto-marked delivered by the cron path

#### Scenario: Automatic meal-skip after cutoff plus ten

- **WHEN** a customer remains meal-service blocked for low balance with a still-`scheduled` live slot after that period’s meal-off cutoff plus ten minutes
- **THEN** the automatic meal-skip cron system-skips that slot and auto-delivery still does not mark it delivered

#### Scenario: Admin can still mark delivery manually

- **WHEN** a verified admin marks a blocked customer’s scheduled delivery as delivered through the existing admin mark API
- **THEN** the mark-delivery and wallet charge path proceeds under existing meal payment rules

## ADDED Requirements

### Requirement: Cleared block before skip pass keeps scheduled meal

If a low-balance meal-service block is cleared before the automatic meal-skip pass evaluates a still-`scheduled` slot, that slot MUST remain eligible for normal cooking and auto-delivery rules and MUST NOT be system-skipped by the low-balance skip job.

#### Scenario: Recharge before skip pass preserves scheduled status

- **WHEN** a previously blocked customer’s block is cleared before the period’s automatic meal-skip pass runs and the slot is still `scheduled`
- **THEN** the skip pass leaves that slot `scheduled`
