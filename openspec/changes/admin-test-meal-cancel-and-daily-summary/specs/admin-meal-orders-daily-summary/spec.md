# Spec Delta

## Purpose

Provides verified admins a lightweight current-period daily order-count summary so the admin Operations sidebar can show Test Meal and Guest Meal badges, including zero.

## ADDED Requirements

### Requirement: Daily summary endpoint exists under web orders
The system SHALL expose `GET /api/v1/web/orders/meal-orders-daily-summary/` for verified admins only. Unauthenticated or non-admin callers MUST receive `401` or `403`.

#### Scenario: Verified admin receives summary
- **WHEN** a verified admin GETs the daily summary path
- **THEN** the response is `200`
- **AND** the JSON includes `date`, `current_meal_period`, `test_meal_count`, and `guest_meal_count`

#### Scenario: Non-admin denied
- **WHEN** a customer or anonymous client GETs the daily summary path
- **THEN** the request is rejected with `401` or `403`

### Requirement: Summary reports server date and current meal period
`date` MUST be the server business date used for the counts (meal-off timezone). `current_meal_period` MUST be `lunch` or `dinner` selected by backend rules from meal-off settings (not client clocks). The response MAY include `meal_period_ends_at` as an ISO timestamp for when the returned period selection changes.

#### Scenario: Lunch period selected
- **WHEN** backend period rules select lunch for the business now
- **THEN** `current_meal_period` is `lunch`
- **AND** counts are for that `date` + lunch

#### Scenario: Dinner period selected
- **WHEN** backend period rules select dinner for the business now
- **THEN** `current_meal_period` is `dinner`
- **AND** counts are for that `date` + dinner

### Requirement: Counts are order counts for Test and Guest Meals
`test_meal_count` SHALL equal the number of Test Meal orders for `date` + `current_meal_period` excluding `cancelled` and `failed`. `guest_meal_count` SHALL equal the number of Guest Meal orders for the same date + period excluding `cancelled`. Counts MUST be order rows, not box quantities and not Kitchen Today cook headcounts. A true empty set MUST return `0` (not omit the field and not 404).

#### Scenario: Zero counts still return success
- **WHEN** there are no qualifying Test Meal or Guest Meal orders for the current period
- **THEN** the response is `200`
- **AND** `test_meal_count` is `0`
- **AND** `guest_meal_count` is `0`

#### Scenario: Distinct non-zero counts
- **WHEN** two qualifying Test Meal orders and one qualifying Guest Meal order exist for the current period
- **THEN** `test_meal_count` is `2`
- **AND** `guest_meal_count` is `1`

#### Scenario: Cancelled orders excluded
- **WHEN** a Test Meal or Guest Meal for the current period is cancelled
- **THEN** that order is not included in the corresponding count
- **AND** when the API includes `cancelled_orders_excluded`, it is `true`

### Requirement: Summary is independent of Kitchen Today payload
The daily summary SHALL be a dedicated contract for sidebar order badges. It MUST NOT require clients to call kitchen today-meal-requirement or walk paginated Test/Guest list endpoints to obtain these counts.

#### Scenario: Endpoint works without kitchen request
- **WHEN** an admin requests only the daily summary endpoint
- **THEN** the response alone is sufficient to populate both badge values
