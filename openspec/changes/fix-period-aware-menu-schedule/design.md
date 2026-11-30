# Design

## Context

See `proposal.md` for motivation. Today package period is already the source of truth on `MealCategory.meal_period` (`lunch` | `dinner` | `both`) and is consumed by finalize (`plan_expected_servings` / `periods_for_meal_period`) and subscription delivery ensure. Monthly menu schedule still uses a hardcoded `(lunch, dinner)` key space in `meals/services/menu_schedule.py` (`expected_slot_keys`, `find_incomplete_main_slots`) and matching frontend helpers (`countSlotsWithMain`, calendar, weekly template). Cycle plan has no separate period field — inherit via `plan.meal_category.meal_period`.

Frontend lives in `F:\befood\Software\befood-frontend`; OpenSpec root remains this backend repo. Specs cover both sides; implementation touches both codebases.

## Goals / Non-Goals

**Goals:**

- Single shared period allowlist from package `meal_period` for expected slots, publish readiness, assignment validation, sync/divergence, and admin UI.
- Preserve identical behavior for `both` packages (default path = today’s lunch+dinner).
- Keep slot model as `lunch` | `dinner` only (no `both` on `MonthlyMenuSlot`).

**Non-Goals:**

- Changing package create/edit, cycle finalize math, or subscription/order delivery generation (already period-aware).
- Adding an override period field on `MealCyclePlan` / `MonthlyMenuSchedule`.
- Redesigning weekly-template UX beyond period filtering.
- Migrating historical out-of-period slot rows beyond what validation/publish needs (see Decisions).

## Decisions

### 1. Period allowlist helper at schedule boundary

- **Choice:** Thread package period into `expected_slot_keys(year, month, meal_period)` (or equivalent) using existing `periods_for_meal_period` from pricing helpers. All incomplete/publish/sync callers pass `plan.meal_category.meal_period` (treat missing/legacy as `both`).
- **Why:** Reuses the same formula as finalize and deliveries; `both` stays a two-element list identical to current `MEAL_PERIODS`.
- **Alternatives:** Duplicate period lists in menu_schedule only (drift risk); store denormalized period on schedule (extra migration, sync burden).

### 2. Reject out-of-period assignments on save

- **Choice:** Assignment matrix validation rejects slots whose period is outside the package allowlist for lunch-/dinner-only plans. `both` unchanged.
- **Why:** Prevents admins (or stale client state) from creating dinner rows that later confuse tooling; aligns FE hide with BE enforce.
- **Alternatives:** Silently strip out-of-period keys (harder to debug); allow store but ignore on publish (orphan data). Prefer explicit 422.

### 3. Main-count target = package expected servings

- **Choice:** Publish completeness uses required-slot set size / `plan_expected_servings`, not `MealCycle.total_meals` (always days × 2).
- **Why:** Matches finalize quotas for lunch-only (e.g. 31 mains in a 31-day month). Specs already diverged from code here.
- **Alternatives:** Change `MealCycle.total_meals` per package (wrong: one cycle serves many packages).

### 4. Expose `meal_period` on schedule detail

- **Choice:** Add package `meal_period` to admin schedule detail (and/or confirm FE always has it from plan query). Prefer including on schedule payload so publish page can work from schedule alone.
- **Why:** FE already loads plan detail with `meal_category_detail.meal_period` but schedule-only views should not guess.
- **Alternatives:** FE-only from plan query (works for current route; weaker for published-menus surfaces).

### 5. Frontend `activePeriods` derived once

- **Choice:** One helper maps package period → `['lunch']` | `['dinner']` | `['lunch','dinner']` and feeds progress, calendar, weekly template, fill-month, and publish modal.
- **Why:** Mirrors backend allowlist; `both` keeps current UI paths with minimal branching.
- **Alternatives:** Scatter conditionals per component (easy to miss one gate — today’s bug class).

### 6. Existing draft schedules with stray dinner/lunch rows

- **Choice:** On next assignment save, reject out-of-period keys; publish ignores non-required periods for completeness. Optional one-time cleanup task is not required for MVP if publish already ignores them and FE stops sending them.
- **Why:** Minimal migration; lunch-only drafts that never saved dinner are already fine.
- **Alternatives:** Data migration deleting out-of-period slots (safer long-term, more ops cost). Defer unless production data shows pollution.

## Risks / Trade-offs

- **[Risk] FE and BE allowlists diverge again** → Mitigation: shared semantics documented in specs; expose `meal_period` on schedule; tests for lunch-only, dinner-only, and both publish.
- **[Risk] Sync from `both` → lunch-only over-suggests** → Mitigation: filter suggestion keys by target allowlist (spec’d).
- **[Risk] Copy/docs still say “every lunch and dinner”** → Mitigation: update backend menu-schedule docs and admin UI strings in the same change.
- **[Trade-off] Reject vs strip out-of-period** → Explicit reject is clearer for API clients; FE must stop sending dinner for lunch-only after UI change.

## Migration Plan

1. Ship backend period-aware expected slots + publish + assignment validation + schedule `meal_period` field (additive).
2. Ship frontend `activePeriods` wiring; deploy FE after or with BE so client gate matches server.
3. No DB schema migration required for MVP.
4. Rollback: revert BE/FE; `both` packages unaffected either way; single-period packages return to current blocked-publish state.

## Open Questions

None material for planning — out-of-period historical cleanup deferred as optional follow-up if needed after rollout.
