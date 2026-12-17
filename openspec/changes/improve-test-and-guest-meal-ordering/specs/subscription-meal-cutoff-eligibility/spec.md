# Spec Delta

## ADDED Requirements

### Requirement: Subscription cutoff comparison remains distinct unless unified explicitly

Subscription delivery creation MUST continue to treat a slot as still eligible while business time is at or before `meal_off_deadline` for that slot, as already specified. Test Meal and Guest Meal order/cancel closed-at-or-after semantics MUST NOT silently change this subscription comparison. If a shared helper is introduced, it MUST expose explicit modes so subscription and Test/Guest product rules cannot accidentally swap.

#### Scenario: Exact lunch deadline still schedules subscription lunch

- **WHEN** lunch off time is `02:00:00` Asia/Dhaka and a verified customer subscribes to a plan that includes lunch at business time exactly `02:00:00` on service date `D`
- **THEN** the lunch delivery for `D` remains eligible to be created as `scheduled` under existing subscription cutoff rules

#### Scenario: Exact lunch deadline rejects test meal lunch order

- **WHEN** the same settings and instant are used for a Test Meal Lunch create for `D`
- **THEN** the Test Meal Lunch create is rejected under Test/Guest closed-at-or-after rules
