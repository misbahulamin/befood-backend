# Spec Delta

## Purpose

Admin monthly menu schedule editor UX that shows, fills, and validates only the meal periods required by the linked subscription package, while keeping the existing lunch+dinner experience for `both` packages.

## ADDED Requirements

### Requirement: Editor periods follow package meal period

The admin menu schedule page MUST derive active periods from the cycle plan’s package `meal_period` (`lunch`, `dinner`, or `both`) and MUST render day editors, progress totals, and readiness checks only for those periods. Packages with `meal_period=both` MUST continue to show lunch and dinner for every day.

#### Scenario: Lunch-only hides dinner editor

- **WHEN** an admin opens menu schedule for a plan whose package `meal_period` is `lunch`
- **THEN** the day calendar shows lunch editors only and does not present dinner as a required “Needs main” slot

#### Scenario: Both package shows lunch and dinner

- **WHEN** an admin opens menu schedule for a plan whose package `meal_period` is `both`
- **THEN** the day calendar shows both lunch and dinner editors as today

### Requirement: Weekly template and fill-month respect active periods

The weekly template grid and Fill month action MUST include only active periods for the package. For lunch-only packages the template MUST NOT require dinner rows; for dinner-only packages it MUST NOT require lunch rows; for `both` it MUST keep Saturday–Friday lunch and dinner rows.

#### Scenario: Lunch-only weekly template

- **WHEN** an admin opens the weekly template for a lunch-only package schedule
- **THEN** each weekday exposes a lunch row only (no dinner row required)

#### Scenario: Fill month for lunch-only does not create dinner requirements

- **WHEN** an admin fills the month from a lunch-only weekly template
- **THEN** the resulting matrix updates lunch slots for matching weekdays and does not introduce required empty dinner slots that block publish

### Requirement: Client publish gate matches server period allowlist

Before calling publish, the admin UI MUST count missing mains only among active periods. The “Schedule not ready to publish” modal MUST list incomplete required slots only (e.g. missing lunch dates for a lunch package) and MUST NOT list unused periods such as dinner for a lunch-only package.

#### Scenario: Lunch-only publish gate ignores dinner

- **WHEN** every lunch slot has a main on a lunch-only schedule and dinner is empty
- **THEN** the client publish readiness check allows publish and does not show dinner dates in the incomplete-slot modal

#### Scenario: Both package still blocks on missing dinner

- **WHEN** lunch is complete but any dinner slot lacks a main on a `both` package schedule
- **THEN** the client blocks publish and lists the incomplete dinner slots
