# Spec Delta

## ADDED Requirements

### Requirement: Required schedule periods follow package meal period

The system SHALL derive the set of required `meal_period` values for a monthly menu schedule from the linked cycle plan’s package `meal_period`: `lunch` → lunch only; `dinner` → dinner only; `both` → lunch and dinner. Publish and incomplete-slot checks MUST evaluate only that set. The system MUST NOT require mains for periods outside the package allowlist.

#### Scenario: Lunch-only package publish ignores dinner

- **WHEN** a verified admin publishes a schedule whose package `meal_period` is `lunch` and every lunch slot in the cycle month has exactly one main
- **THEN** the system accepts publish even when dinner slots are empty or absent

#### Scenario: Dinner-only package publish ignores lunch

- **WHEN** a verified admin publishes a schedule whose package `meal_period` is `dinner` and every dinner slot in the cycle month has exactly one main
- **THEN** the system accepts publish even when lunch slots are empty or absent

#### Scenario: Both package still requires lunch and dinner

- **WHEN** a verified admin publishes a schedule whose package `meal_period` is `both` and any lunch or dinner slot lacks a main
- **THEN** the system rejects publish with a validation error listing the incomplete slots

### Requirement: Out-of-period slot assignments are rejected for single-period packages

When the linked package `meal_period` is `lunch` or `dinner`, assignment saves MUST reject (or omit with explicit validation) any slot whose `meal_period` is not in the package allowlist. Packages with `meal_period=both` MUST continue to accept both lunch and dinner slots under existing quota and main rules.

#### Scenario: Dinner assignment rejected on lunch-only package

- **WHEN** a verified admin submits an assignment matrix that includes a dinner slot for a lunch-only package schedule
- **THEN** the system rejects the save with a validation error identifying the out-of-period slot

#### Scenario: Both package accepts lunch and dinner assignments

- **WHEN** a verified admin submits a valid matrix with lunch and dinner slots for a `both` package schedule
- **THEN** the system accepts the save under existing quota and main rules

### Requirement: Schedule detail exposes package meal period

Admin monthly menu schedule detail responses MUST include the linked package’s `meal_period` (`lunch`, `dinner`, or `both`) so clients can render and validate the same period allowlist as the server.

#### Scenario: Lunch package schedule detail includes meal_period

- **WHEN** a verified admin retrieves schedule detail for a plan whose package `meal_period` is `lunch`
- **THEN** the response includes `meal_period` as `lunch` (or an equivalent documented field on the schedule/plan payload)

## MODIFIED Requirements

### Requirement: Monthly menu schedule binds to a finalized cycle plan

The system SHALL allow a verified admin to create exactly one monthly menu schedule per `MealCyclePlan`. Creation MUST require that plan’s status to be `finalized`. The schedule MUST cover the cycle’s calendar month using slots of `(service_date, meal_period)` where `meal_period` is `lunch` or `dinner`, limited to the periods required by the linked package’s `meal_period`.

#### Scenario: Create schedule from finalized plan

- **WHEN** a verified admin creates a monthly menu schedule for a finalized cycle plan whose package `meal_period` is `both`
- **THEN** the system creates a draft schedule linked to that plan and exposes empty or editable slots for every calendar day in the cycle month for both lunch and dinner

#### Scenario: Create schedule for lunch-only package

- **WHEN** a verified admin creates a monthly menu schedule for a finalized cycle plan whose package `meal_period` is `lunch`
- **THEN** the system creates a draft schedule and exposes empty or editable lunch slots for every calendar day in the cycle month without requiring dinner slots

#### Scenario: Reject schedule for draft plan

- **WHEN** a verified admin attempts to create a monthly menu schedule for a draft cycle plan
- **THEN** the system rejects the request with a validation error

#### Scenario: One schedule per plan

- **WHEN** a verified admin attempts to create a second monthly menu schedule for the same cycle plan
- **THEN** the system rejects the request with a conflict or validation error

### Requirement: Main protein slot fill and period balance rules

The system SHALL treat each required `(service_date, meal_period)` slot as requiring at most one ingredient with `product_role=main`. Publishing a schedule MUST require that every **required** slot (per package `meal_period`) has exactly one main assignment, and that the total main assignments equals the package’s expected servings for that cycle month (not unconditionally the cycle’s days × 2 `total_meals`). The system MUST expose remaining quota and lunch/dinner usage counts per ingredient for periods in the allowlist, with recommended remaining splits as even as possible across available periods and any odd remainder preferring lunch when lunch is in the allowlist unless an admin supplies an explicit preference.

#### Scenario: Publish blocked when a slot lacks a main

- **WHEN** any required slot for the package’s meal period allowlist has no `main` ingredient assigned and the admin publishes
- **THEN** the system rejects publish with a validation error listing incomplete slots

#### Scenario: Lunch-only main count matches calendar days

- **WHEN** a lunch-only monthly package schedule for a 31-day month has exactly 31 lunch mains filled and no dinner requirements
- **THEN** publish is not blocked for main-count reasons and the expected main total is `31`, not `62`

#### Scenario: Duplicate main on one slot rejected

- **WHEN** an admin tries to assign two `main` ingredients to the same date and meal period
- **THEN** the system rejects the assignment

#### Scenario: Quota usage shows lunch and dinner split

- **WHEN** an admin requests schedule quota summary after assigning Chicken 8 times to lunch and 4 times to dinner on a `both` package
- **THEN** the response reports Chicken usage `12` with `lunch=8`, `dinner=4`, and remaining based on the plan line

#### Scenario: Odd remaining quota prefers lunch

- **WHEN** an ingredient has `3` unplaced servings left and empty slots exist in both periods on a `both` package
- **THEN** the suggestion places `2` on lunch and `1` on dinner (or documents the configured preference equivalently)
