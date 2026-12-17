# Spec Delta

## MODIFIED Requirements

### Requirement: Meal-off deadline settings singleton

The system SHALL store a single meal-off settings record with:

- `timezone` (IANA string, default `Asia/Dhaka`)
- `lunch_off_time` (time of day on the **same** calendar day as the lunch service date; default aligned by migration to same-day cutoff policy)
- `dinner_off_time` (time of day on the **same** calendar day as the dinner service date)

Missing settings MUST be created with documented defaults on first load. The system MUST NOT introduce a second deadline store for Test Meal or Guest Meal ordering/cancellation.

#### Scenario: Defaults applied on first load

- **WHEN** a verified admin loads meal-off settings and no row exists yet
- **THEN** the response uses timezone `Asia/Dhaka` and the configured default lunch/dinner off times

#### Scenario: No duplicate test/guest deadline settings

- **WHEN** product needs order and cancel deadlines for Test Meal or Guest Meal
- **THEN** those flows read `lunch_off_time` / `dinner_off_time` from this singleton rather than a separate settings model

### Requirement: Verified admin can update meal-off deadlines

The system SHALL allow a verified admin to view and update meal-off settings. Invalid timezone values MUST be rejected. Updated values MUST apply to subsequent meal-off and meal-on eligibility checks, and MUST also apply to Test Meal and Guest Meal order-window and cancellation eligibility without requiring a mobile app rebuild.

#### Scenario: Admin updates dinner off time

- **WHEN** a verified admin patches `dinner_off_time` to `15:00:00`
- **THEN** subsequent dinner meal-off checks use `15:00` on the service date in the settings timezone

#### Scenario: Admin update affects guest meal order window

- **WHEN** a verified admin patches `dinner_off_time` and a customer refreshes Guest Meal or Test Meal eligibility
- **THEN** the new dinner deadline is used for period availability without a new app build

#### Scenario: Non-admin cannot update settings

- **WHEN** an unauthenticated or non-admin client attempts to update meal-off settings
- **THEN** the system rejects the request with `401` or `403`

#### Scenario: Invalid timezone rejected

- **WHEN** an admin submits a timezone that is not a valid IANA name
- **THEN** the system returns a validation error on `timezone`

### Requirement: Deadline math uses configured times

The system MUST compute lunch and dinner meal-off deadlines from the settings as:

- lunch on `D` → `D + lunch_off_time`
- dinner on `D` → `D + dinner_off_time`

in the configured timezone, and MUST compare against the current time in that timezone. The same computed deadline MUST gate customer meal-off and customer meal-on eligibility for that slot, and MUST also gate Test Meal / Guest Meal ordering and cancellation windows for that slot’s period.

#### Scenario: Custom lunch off time moves deadline

- **WHEN** `lunch_off_time` is `02:00:00` and a customer meal-offs lunch for `2026-07-24` at business time `2026-07-24 02:30`
- **THEN** the system rejects the request because the lunch deadline has passed

#### Scenario: Same deadline blocks meal-on after cutoff

- **WHEN** `dinner_off_time` is `21:00:00`, dinner for `2026-08-05` was meal-offed earlier, and business time is `2026-08-05 21:01` in the settings timezone
- **THEN** meal-on for that dinner is rejected because the dinner deadline has passed

#### Scenario: Before configured dinner time meal-on remains allowed

- **WHEN** `dinner_off_time` is `21:00:00`, dinner for `2026-08-05` is customer-skipped, and business time is `2026-08-05 20:59`
- **THEN** meal-on for that dinner is allowed by the deadline check

#### Scenario: Same dinner deadline gates guest meal cancel

- **WHEN** `dinner_off_time` is `15:00:00` and a customer attempts to cancel a Dinner Guest Meal for `D` at `15:00` Asia/Dhaka
- **THEN** cancellation is rejected because the dinner deadline has been reached
