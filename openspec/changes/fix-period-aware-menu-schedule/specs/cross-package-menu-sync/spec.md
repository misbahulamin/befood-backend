# Spec Delta

## ADDED Requirements

### Requirement: Sync and divergence respect package meal periods

Cross-package sync suggestions and divergence warnings MUST only consider `(service_date, meal_period)` pairs that are required for the target package’s `meal_period`. When comparing across packages, a divergence on a period that only one package requires MUST NOT block or warn the package that does not require that period. Packages with `meal_period=both` MUST keep today’s lunch and dinner coverage.

#### Scenario: Lunch-only target ignores dinner source slots

- **WHEN** a sync suggestion is built for a lunch-only target package and a `both` source package has mains on lunch and dinner
- **THEN** the suggestion includes eligible lunch mirrors only and does not require filling dinner on the target

#### Scenario: No divergence warning for unused period

- **WHEN** a `both` package has a dinner main on date D and a lunch-only package in the same cycle has no dinner slot
- **THEN** divergence output for the lunch-only package does not warn about missing or different dinner on date D

## MODIFIED Requirements

### Requirement: Lunch and dinner balance guidance

The system SHALL include lunch/dinner balance metrics in sync and quota views for periods in the package allowlist: per ingredient, count of lunch vs dinner assignments among required periods, and a recommended balanced split for remaining quota across those periods (preferring as even a split as possible, with any remainder preferring lunch when lunch is available and counts are odd, unless the admin supplies an explicit preference). Auto-suggestion of unplaced remaining mains MUST use that balance heuristic when placing into empty **required** slots. Single-period packages MUST place remaining mains only into that period.

#### Scenario: Odd remaining prefers lunch

- **WHEN** an ingredient has `3` unplaced servings left and empty slots exist in both periods on a `both` package
- **THEN** the suggestion places `2` on lunch and `1` on dinner (or documents the configured preference equivalently)

#### Scenario: Lunch-only remaining stays on lunch

- **WHEN** a lunch-only package has `3` unplaced main servings and empty lunch slots remain
- **THEN** the suggestion places all `3` on lunch and does not invent dinner placements

#### Scenario: Divergence warning across packages

- **WHEN** two published or draft schedules in the same cycle assign different main ingredients on the same date and a meal period required by both packages
- **THEN** the sync or schedule comparison response includes a divergence warning for that slot
