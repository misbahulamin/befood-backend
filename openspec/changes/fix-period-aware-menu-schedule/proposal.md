# Proposal

## Why

Lunch-only (and dinner-only) subscription packages already finalize cycle plans and generate subscription deliveries from `MealCategory.meal_period`, but monthly menu schedule create/edit/publish still hardcodes every calendar day × lunch + dinner. Admins who fill only the package’s period hit client and server “still need a main” errors on the unused period (e.g. all dinner dates for a lunch package), so single-period packages cannot publish without breaking or bloating quotas.

## What Changes

- Make monthly menu schedule **required slots** follow the linked plan’s package `meal_period` (`lunch` → lunch only; `dinner` → dinner only; `both` → lunch and dinner — unchanged).
- Align publish readiness, incomplete-slot listing, and main-count expectations with `plan_expected_servings` / `periods_for_meal_period`, not `MealCycle.total_meals` (always days × 2).
- Align cross-package menu sync suggestion/divergence to the same period allowlist per target (and source) package.
- Update admin menu-schedule UI (calendar, weekly template, fill-month, progress, publish modal) to show and validate only active periods for that plan.
- Optionally reject or ignore out-of-period slot assignments for single-period packages so leftover dinner/lunch data cannot block publish.
- **No BREAKING** API shape change expected for `both` packages; single-period packages gain correct publish behavior. Response may expose `meal_period` (or equivalent) on schedule detail if missing today so clients do not guess.

## Capabilities

### New Capabilities

- `admin-menu-schedule-period-ui`: Admin menu schedule editor (progress, day calendar, weekly template, fill-month, publish readiness) filters editable/required periods from the cycle plan’s package `meal_period` so lunch-only and dinner-only packages match backend rules without changing the both-period UX.

### Modified Capabilities

- `monthly-menu-schedule`: Required `(service_date, meal_period)` slots, publish main-fill rules, and related admin schedule contracts must use the linked `MealCategory.meal_period` allowlist instead of always requiring both lunch and dinner; main count target must match package expected servings.
- `cross-package-menu-sync`: Sync suggestions and divergence warnings must only consider periods required by each package’s `meal_period` (both packages keep today’s lunch+dinner coverage).

## Impact

- **Backend** (`befood-backend`): `meals/services/menu_schedule.py` (`expected_slot_keys`, `find_incomplete_main_slots`, publish validation, assignment validation); `meals/services/menu_sync.py`; schedule serializers/views; tests under `meals/tests/`; docs `meals/docs/backend/monthly-meal-menu-schedule.md`. Reuse existing `periods_for_meal_period` / `plan_expected_servings` from pricing/cycle helpers. Subscription ensure paths already period-aware — leave behavior intact.
- **Frontend** (`F:\befood\Software\befood-frontend`): `AdminMenuSchedulePage`, `AdminMenuScheduleCalendar`, `AdminMenuWeeklyTemplatePanel`, `menuScheduleProgress`, `applyWeeklyMenuPattern`, related types/copy. Period source: `plan.meal_category_detail.meal_period` (already loaded).
- **Unaffected by design**: Package create/edit, cycle finalize servings math, order/subscription delivery generation for both/lunch/dinner (already correct). No new period field on `MealCyclePlan` / `MonthlyMenuSchedule`.
