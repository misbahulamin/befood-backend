# Tasks

## 1. Backend period allowlist for menu schedule

- [x] 1.1 Update `expected_slot_keys` (and callers) in `meals/services/menu_schedule.py` to accept package `meal_period` via `periods_for_meal_period`, defaulting missing/legacy to `both`, and verify unit coverage that lunch-only yields day×lunch keys only while `both` still yields lunch+dinner
- [x] 1.2 Thread the allowlist through `find_incomplete_main_slots` / `publish_schedule` so publish completeness uses required slots and package expected main count (not `MealCycle.total_meals`), and verify lunch-only publish succeeds with dinner empty while `both` still rejects missing dinner
- [x] 1.3 Reject out-of-period slots in assignment matrix validation for lunch-/dinner-only packages, and verify a dinner key on a lunch-only save returns validation error while `both` accepts both periods
- [x] 1.4 Expose package `meal_period` on admin schedule detail serializer/response and verify API response includes `lunch`/`dinner`/`both` for a known plan
- [x] 1.5 Update `meals/docs/backend/monthly-meal-menu-schedule.md` to document period-aware required slots and verify the documented publish rules match the new scenarios

## 2. Backend cross-package sync period filtering

- [x] 2.1 Filter `menu_sync` suggestion and divergence builders to target (and mutual) package period allowlists, and verify lunch-only targets never require dinner mirrors and divergence skips unused periods
- [x] 2.2 Adjust balance/suggestion remaining-split for single-period packages to place only into that period, and verify lunch-only remaining mains stay on lunch while `both` keeps odd-remainder-prefers-lunch behavior

## 3. Frontend admin menu schedule period UI

- [x] 3.1 In `F:\befood\Software\befood-frontend`, add a shared `activePeriods` helper from plan/package `meal_period` and wire `menuScheduleProgress` / publish readiness so lunch-only counts days×1 and the incomplete modal never lists dinner; verify with unit or component tests / manual checklist for lunch-only vs both
- [x] 3.2 Update `AdminMenuScheduleCalendar` (and related copy) to render only active period editors and day-complete rules, and verify lunch-only UI has no dinner “Needs main” card while both still shows L+D
- [x] 3.3 Update `AdminMenuWeeklyTemplatePanel` + `applyWeeklyMenuPattern` / fill-month so templates and fills only include active periods, and verify fill-month on lunch-only does not create required empty dinner slots
- [x] 3.4 Confirm schedule or plan payload supplies `meal_period` to the page (use new schedule field and/or existing `meal_category_detail.meal_period`) and verify opening the Corporate lunch-only plan schedule loads without guessing periods

## 4. Integration regression

- [x] 4.1 Run backend menu-schedule and menu-sync related tests (including new lunch-only / dinner-only / both cases) and verify the suite passes
- [x] 4.2 Smoke-check admin flows: lunch-only package can publish after filling lunch only; `both` package still blocks when dinner mains are missing; subscription ensure for lunch-only remains lunch-only — verify via API or admin UI against a cycle month

## Workflow follow-up

- Archive the change after review and implementation are complete (`/opsx-archive`).
- Frontend work lands in `befood-frontend`; keep this OpenSpec change as the cross-repo contract until both sides ship.
