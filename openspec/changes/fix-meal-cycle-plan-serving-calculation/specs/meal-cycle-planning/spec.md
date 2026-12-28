# Spec Delta

## ADDED Requirements

### Requirement: Summary exposes service days used for expected servings

The system SHALL include on every cycle plan summary the integer `service_days` used when computing `expected_servings` for the linked package’s `meal_type` and the cycle’s year/month. Clients MUST be able to distinguish package service days from cycle calendar `cycle_days` / `total_meals` capacity.

#### Scenario: Monthly both January summary includes service days

- **WHEN** a verified admin requests summary for a January plan linked to a `monthly` + `both` package
- **THEN** `service_days` is `31`, `expected_servings` and `main_servings_expected` are `62`, and cycle `cycle_days` remains `31` with `total_meals` `62`

#### Scenario: Daily both January summary does not use month length as service days

- **WHEN** a verified admin requests summary for a January plan linked to a `daily` + `both` package
- **THEN** `service_days` is `1`, `expected_servings` and `main_servings_expected` are `2`, even when cycle `cycle_days` is `31` and `total_meals` is `62`

### Requirement: Correcting package duration on a draft plan preserves servings

When a verified admin updates `meal_type` and/or `meal_period` on a meal package that is linked only to draft cycle plans, the system MUST recalculate `expected_servings` and related live costing on subsequent summary/finalize using the new package fields, and MUST NOT delete existing cycle plan lines or their `servings_count` values as a side effect of that package update.

#### Scenario: Draft plan keeps matrix after meal_type corrected to monthly

- **WHEN** a draft January plan for a package incorrectly stored as `daily` + `both` already has main-ingredient servings summing to `62`, and an admin updates that package to `meal_type=monthly` without changing plan lines
- **THEN** the next summary shows `expected_servings` `62` and the existing plan lines remain with the same `servings_count` values

#### Scenario: Finalize succeeds after correcting meal_type without rewriting lines

- **WHEN** after correcting the package to `monthly` + `both` for a January cycle, main servings still sum to `62`, operational cost for that month resolves, and the admin finalizes
- **THEN** the plan becomes `finalized` with `expected_servings` `62`

### Requirement: Published cycle pricing and subscriptions stay isolated

This change MUST NOT rewrite finalized cycle plan snapshots, already published `MealCategory.total_price` values, customer subscriptions, or wallet transactions as part of fixing draft expected-servings mismatches. Correction workflows apply only through explicit admin package/plan edits on draft (or reopen) paths already defined by the system.

#### Scenario: Finalized plan snapshots unchanged by package create default fixes

- **WHEN** admin create defaults or documentation for new packages are corrected
- **THEN** existing finalized plans keep their stored snapshot totals and published meal prices until an admin explicitly reopens and re-finalizes those plans
