# Spec Delta

## ADDED Requirements

### Requirement: Meal type has no silent daily server default

The system MUST require an explicit `meal_type` on meal package create and MUST NOT apply a server-side default of `daily` (or any other duration) when `meal_type` is omitted. Omitted or invalid `meal_type` MUST fail validation.

#### Scenario: Create without meal_type rejected

- **WHEN** a verified admin creates a meal package without `meal_type`
- **THEN** the system rejects the request with a validation error on `meal_type`

#### Scenario: Explicit daily package still allowed

- **WHEN** a verified admin creates a meal package with `meal_type=daily` and a valid `meal_period`
- **THEN** the system stores `meal_type` as `daily` and expected servings for planning remain `service_days=1` times periods per day

### Requirement: Subscription package create guidance uses monthly

Admin-facing create documentation and OpenAPI create examples for normal subscription meal packages MUST use `meal_type=monthly` (with an appropriate `meal_period`), not `daily`. Real daily packages remain documented as an intentional duration choice with expected servings of `1` or `2`.

#### Scenario: Primary create example is monthly

- **WHEN** a developer reads the primary OpenAPI create-meal example for subscription packages
- **THEN** the example’s `meal_type` is `monthly`

### Requirement: Monthly expected servings follow calendar days dynamically

For `meal_type=monthly`, expected servings MUST equal calendar days in the given year/month times periods per day for `meal_period`, including leap Februaries. The system MUST NOT hardcode fixed month lengths such as always `30` or a static 28–62 lookup table.

#### Scenario: January 2027 monthly both is sixty-two

- **WHEN** expected servings are computed for `meal_type=monthly`, `meal_period=both`, year `2027`, month `1`
- **THEN** the result is `62`

#### Scenario: Non-leap February monthly both is fifty-six

- **WHEN** expected servings are computed for `meal_type=monthly`, `meal_period=both`, year `2027`, month `2`
- **THEN** the result is `56`

#### Scenario: Leap February monthly lunch is twenty-nine

- **WHEN** expected servings are computed for `meal_type=monthly`, `meal_period=lunch`, year `2028`, month `2`
- **THEN** the result is `29`
