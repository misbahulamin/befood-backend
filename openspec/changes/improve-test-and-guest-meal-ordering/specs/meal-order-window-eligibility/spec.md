# Spec Delta

## Purpose

Defines backend-authoritative Lunch/Dinner order windows for Test Meal and Guest Meal so clients select dates and periods from Admin Meal ON/OFF deadlines and published menus, never from device-local or hardcoded clock rules.

## ADDED Requirements

### Requirement: Shared order-window eligibility for Test and Guest Meal

The system MUST expose a shared eligibility contract used by both Test Meal and Guest Meal that, for a requested package (when applicable) and business “now”, returns orderable service dates, per-period availability, default date, default meal period, and human-readable reasons when a period is closed. Clients MUST NOT hardcode Lunch/Dinner OFF clock times.

#### Scenario: Same rules for both product flows

- **WHEN** a customer opens Test Meal ordering or Guest Meal ordering
- **THEN** both flows obtain period open/closed state from the same backend eligibility rules driven by Meal OFF settings

### Requirement: Business time uses MealOffSettings timezone

All default-date and deadline comparisons for Test/Guest Meal ordering MUST use `MealOffSettings.timezone` (production default `Asia/Dhaka`). Device local timezone MUST NOT change which calendar date or meal period is considered open.

#### Scenario: Device timezone does not shift default date

- **WHEN** business time in Asia/Dhaka is still on service date `D` before both period deadlines and the device timezone is UTC or another offset
- **THEN** the default service date remains `D`

### Requirement: Closed at or after the Meal OFF deadline

For Test Meal and Guest Meal ordering, a meal period on service date `D` MUST be treated as closed when business time is greater than or equal to that period’s Meal OFF deadline for `D`. Orders for a closed period MUST be rejected on create/confirm even if the client UI was stale.

#### Scenario: Exact lunch deadline rejects lunch order

- **WHEN** Lunch OFF time is `02:00:00` Asia/Dhaka and business time is exactly `02:00:00` on date `D`
- **THEN** Lunch for `D` is not orderable and a create/confirm attempt for Lunch `D` is rejected

#### Scenario: Before dinner deadline dinner remains orderable

- **WHEN** Dinner OFF time is `15:00:00` Asia/Dhaka and business time is `14:59:00` on date `D`
- **THEN** Dinner for `D` remains orderable

### Requirement: Default date prefers today while any period remains open

When at least one meal period for business-today `D` is still open and has a published orderable menu for the selected package, the default service date MUST be `D`. When Lunch is closed and Dinner is still open, default meal period MUST be Dinner. When both periods for `D` are closed, the system MUST select the next future date that has at least one published orderable period, if any.

#### Scenario: Just after midnight both periods open

- **WHEN** Lunch OFF is `02:00`, Dinner OFF is `15:00`, business time is `D 00:10`, and menus for `D` are published
- **THEN** default date is `D`, Lunch is active, Dinner is active, and default period is the first open period (Lunch)

#### Scenario: After lunch deadline only dinner remains

- **WHEN** business time is `D 02:10` with the same deadlines and published menus
- **THEN** default date is `D`, Lunch is disabled with a deadline-passed reason, Dinner is active, and default period is Dinner

#### Scenario: After both deadlines advance to next published day

- **WHEN** business time is at or after Dinner OFF on `D` and date `D+1` has a published orderable menu
- **THEN** default date becomes `D+1` with its first open period selected

#### Scenario: No future published menu yields empty state

- **WHEN** both periods for today are closed and no future published orderable date exists for the package
- **THEN** the eligibility response indicates an empty/unavailable state suitable for client empty UI

### Requirement: Past dates and unpublished menus are not selectable

Past service dates MUST NOT be orderable. A date or meal period without a published menu for the selected package MUST NOT be selectable. Changing package or date MUST recompute period availability.

#### Scenario: Unpublished period disabled

- **WHEN** Lunch menu for package `P` on date `D` is not published and Dinner is published and still open
- **THEN** Lunch is not selectable and Dinner remains selectable

#### Scenario: Past date rejected

- **WHEN** a client requests ordering for a service date before business-today
- **THEN** the system rejects the request

### Requirement: Eligibility payload includes deadlines for live UI refresh

The eligibility contract MUST include each period’s OFF deadline (or equivalent machine-readable cutoff instant) so clients can disable buttons when a deadline elapses while the app stays open, without requiring a new app build after Admin changes Meal OFF times.

#### Scenario: Admin changes dinner off time

- **WHEN** an admin updates Dinner OFF time in settings and a customer refreshes eligibility
- **THEN** the new Dinner OFF deadline is reflected in the eligibility response without a mobile app rebuild
