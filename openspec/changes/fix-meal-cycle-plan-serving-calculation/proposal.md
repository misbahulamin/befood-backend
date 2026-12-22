# Proposal

## Why

New admin-created meal packages are being saved with `meal_type=daily` (admin create form default and OpenAPI example), so cycle-plan `expected_servings` / `main_servings_expected` become `1 × periods_per_day` (e.g. January `both` → `2`) even when `cycle_days=31` and calendar `total_meals=62`. Admins then enter a full month of main servings, see `62/2`, and cannot finalize. Seeded/legacy packages use `meal_type=monthly` and calculate correctly (`31 × 2 = 62`). The backend formula is already correct; the durable fix is preventing mis-typed packages, making summary UX match the formula, and allowing safe correction of draft data without deleting servings or touching published history.

## What Changes

- Treat the root cause as **wrong package duration (`meal_type`) on create**, not a broken monthly calendar formula.
- Keep `expected_servings = service_days(meal_type, year, month) × periods_per_day(meal_period)` unchanged (dynamic month length / leap years; no hardcoded 28–62 tables).
- Fix admin meal create defaults and docs/OpenAPI examples so subscription packages default to / illustrate `monthly`, while real `daily` packages remain creatable and calculate as 1 or 2 servings.
- Improve cycle-plan summary contract/UX so clients show package `meal_type`, `meal_period`, and **service days used for expected servings** (not `cycle_days` alone), avoiding “both × 31 days” when the package is daily.
- Provide a **safe correction path** for mis-created draft packages: update `meal_type` (and re-check finalize) without deleting existing plan lines/serving matrix; do not rewrite published plans, pricing snapshots, subscriptions, or wallet history.
- Align backend docs and frontend admin panel with the same formula and validation rules.
- Add/adjust tests that lock monthly January/February leap behavior and prove daily packages stay at 1/2.

## Capabilities

### New Capabilities

- (none)

### Modified Capabilities

- `meal-cycle-planning`: Clarify that cycle `total_meals` is calendar capacity only; summary MUST expose the service-day basis used for `expected_servings`; correcting package duration on a draft-linked plan MUST recalculate expected servings/costing without deleting plan lines; published/finalized history MUST remain untouched by this fix.
- `package-meal-period`: Reinforce intentional `daily` vs `monthly` serving math; require meal create to have **no silent server default of `daily`**; require admin create clients/docs/OpenAPI examples for normal subscription packages to use `monthly` (or force an explicit choice) so future packages do not recreate this bug.

## Impact

- **Backend:** `meals/services/pricing.py` (formula unchanged; may expose `service_days` on summary), `meals/services/cycle_calculations.py` (summary payload), meal create OpenAPI examples in `meals/api/views.py`, docs under `meals/docs/`, tests for expected servings / finalize.
- **Frontend (separate repo `befood-frontend`):** `AdminMealForm.tsx` create/edit defaults (`meal_type: 'daily'` → `monthly` or empty+required), `AdminPlanSummaryPanel.tsx` expected-servings hint (stop using `cycle_days` as if it were package service days), related constants/docs.
- **Data:** Draft mis-typed packages may be patched to `monthly` and re-finalized; no mass rewrite of published cycles, `MealCategory.total_price` snapshots already published, customer subscriptions, or wallet transactions.
- **Non-goals:** Changing daily package semantics to month-length servings; hardcoding month→servings tables; deleting existing draft serving rows as part of the fix.
