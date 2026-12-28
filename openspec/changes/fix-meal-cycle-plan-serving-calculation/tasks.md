# Tasks

## 1. Backend summary transparency

- [x] 1.1 Add top-level `service_days` to `build_plan_summary` from `service_days_for_meal_type(package.meal_type, cycle.year, cycle.month)` without changing `expected_servings` math, and verify summary JSON includes the field for monthly and daily packages
- [x] 1.2 Update cycle-plan summary serializer/OpenAPI schema for `service_days` and verify schema generation or documented response includes the field
- [x] 1.3 Add API/unit tests that January monthly+both returns `service_days=31` / `expected_servings=62` and daily+both returns `service_days=1` / `expected_servings=2` while cycle `total_meals` stays `62`, and verify those tests pass

## 2. Backend create contract and docs

- [x] 2.1 Confirm `MealCreateUpdateSerializer` rejects omitted `meal_type` on create (set `extra_kwargs` required if needed) and verify a create-without-`meal_type` test fails validation
- [x] 2.2 Change the primary OpenAPI create-meal example from `meal_type: daily` to `monthly` and verify the example in `meals/api/views.py` (and regenerated schema if applicable) shows monthly
- [x] 2.3 Update `meals/docs/frontend` and related package-meal-period / meal-cycle docs so subscription create guidance uses `monthly`, documents intentional `daily` → 1/2 servings, and documents draft correction via PATCH `meal_type` without deleting plan lines; verify docs match the API behavior

## 3. Backend regression coverage for correction and calendar math

- [x] 3.1 Add/extend tests for January 2027 monthly both → 62, Feb 2027 monthly both → 56, Feb 2028 monthly lunch → 29, and verify `test_serving_counts` (or equivalent) passes
- [x] 3.2 Add a regression test: draft plan with wrong `daily` package, servings matrix summing to 62, PATCH package to `monthly`, assert lines unchanged and summary/finalize expected 62; verify the test passes
- [x] 3.3 Run the focused meals cycle/serving/package test modules and verify they pass without changing daily expected-servings semantics

## 4. Frontend admin create default (befood-frontend)

- [x] 4.1 Change `AdminMealForm` create `defaultValues.meal_type` from `'daily'` to `'monthly'` (and edit fallback when meal is missing) and verify the create form opens with Monthly selected while Daily remains an option
- [x] 4.2 Update any frontend meal create docs/constants comments that imply Daily is the default subscription package and verify they say Monthly

## 5. Frontend plan summary UX (befood-frontend)

- [x] 5.1 Update `AdminPlanSummaryPanel` expected-servings hint to use summary `service_days` (fallback: derive from nested `meal_type`) instead of always `cycle.cycle_days`, and verify daily packages show 1-day basis while monthly show calendar days
- [x] 5.2 Surface package `meal_type` (and period) near expected servings so operators can spot a mis-typed duration, and verify the UI shows both for a daily and a monthly draft plan

## 6. Draft data correction playbook

- [x] 6.1 Document ops steps for known bad draft plans (identify package `meal_type`, PATCH to `monthly` if subscription intent, re-check summary, finalize without deleting lines) in backend frontend docs, and verify the steps match the regression test in 3.2
- [ ] 6.2 Manually or via admin API correct the reported draft package/plan after deploy (do not touch published plans/subscriptions/wallet), and verify summary shows expected 62 for January both before finalize

## Workflow follow-up

- Frontend tasks (sections 4–5) land in `befood-frontend`; backend apply covers sections 1–3 and docs in 6.1.
- Archive this OpenSpec change after backend + frontend verification and any draft data correction are complete.

