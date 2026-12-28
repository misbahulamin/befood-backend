# Design

## Context

See `proposal.md` for motivation. Observed bug: new packages created from admin UI land as `meal_type=daily` (frontend default + OpenAPI example), so `plan_expected_servings` → `1 × periods_per_day` (e.g. January `both` → `2`) while cycle calendar capacity stays `cycle_days=31` / `total_meals=62`. Legacy seeded packages are `monthly` and finalize correctly.

Authoritative formula (already implemented in `meals/services/pricing.py`):

```text
expected_servings = service_days_for_meal_type(meal_type, year, month)
                  × periods_per_day(meal_period)
```

`MealCycle.total_meals` is always `cycle_days × 2` (full lunch+dinner calendar capacity) and is **not** the finalize target. Summary already nests `meal_category.meal_type` / `meal_period`, but the admin UI hint uses `cycle_days`, which misleads operators when the package is daily.

Frontend lives in `F:\befood\Software\befood-frontend` (sibling repo). Backend OpenSpec change may list frontend tasks; apply for backend happens in this repo, frontend land separately.

## Goals / Non-Goals

**Goals:**

- Make package create defaults/docs match subscription intent (`monthly`) without breaking intentional `daily` SKUs.
- Expose `service_days` on plan summary so UI and API consumers share one source of truth with backend costing.
- Document and test the safe draft correction path: PATCH package `meal_type` → live expected servings update → finalize without deleting plan lines.
- Prove monthly calendar math (incl. leap years) and daily `1`/`2` behavior with tests.

**Non-Goals:**

- Changing `service_days(daily)` to month length.
- Using `cycle.total_meals` as every plan’s finalize target.
- Auto-migrating published packages, snapshots, subscriptions, or wallet rows.
- Hardcoded month→servings lookup tables.
- Deleting draft serving matrices as part of the fix.

## Decisions

### 1. Root cause is package duration data, not costing math

**Decision:** Keep `expected_servings` / finalize / operational allocation / profit / `per_meal_rate` / `suggested_package_price` formulas as-is. Fix create UX + transparency + draft correction.

**Alternatives considered:**
- Treat `daily` as “full month” when attached to a monthly cycle → breaks true daily SKUs, order duration, and existing specs/tests.
- Always finalize against `cycle.total_meals` → breaks lunch/dinner-only monthly packages (`30` vs `60`).

### 2. Add `service_days` to plan summary payload

**Decision:** In `build_plan_summary`, add top-level `service_days` = `service_days_for_meal_type(package.meal_type, cycle.year, cycle.month)` alongside existing `expected_servings` / `main_servings_expected`. Do not remove `cycle.cycle_days` / `total_meals`.

**Rationale:** Frontend can render `period × service_days` instead of `period × cycle_days`. Additive, backward compatible.

**Alternatives considered:**
- Only fix frontend to read nested `meal_type` and recompute → duplicates formula risk across clients.
- Replace `cycle_days` meaning → breaking / confusing.

### 3. Frontend create default → `monthly`

**Decision:** Change `AdminMealForm` create (and edit fallback when meal missing) default from `meal_type: 'daily'` to `meal_type: 'monthly'`. Keep `daily` in the select options. Prefer explicit monthly default over empty required select so existing form UX stays one-click friendly for the common subscription case.

**Alternatives considered:**
- Empty + required select → also prevents accidents; slightly more friction; acceptable if product prefers force-choice later.
- Backend force all creates to monthly → blocks legitimate daily packages.

### 4. OpenAPI / docs examples → monthly

**Decision:** Update primary create-meal OpenAPI example in `meals/api/views.py` and frontend/backend meal docs to show `meal_type=monthly`. Document that `daily` is intentional short duration (`expected_servings` 1 or 2).

### 5. Draft correction = existing package PATCH (no new migration job)

**Decision:** Ops/admin corrects mis-typed draft packages via existing meal update (`meal_type=monthly`). Because expected servings are computed live from the package (not stored on the plan), summary/finalize pick up the new target without deleting `MealCyclePlanLine` rows. Document this path; add a regression test. Do **not** ship an automatic data rewrite of published plans.

**Guardrail:** If a package already has finalized plans / published price / active subscriptions, correcting `meal_type` may change future live calculations and order duration semantics — prefer only correcting packages whose linked plans are still draft (or reopen draft first). Document this; no silent bulk update.

### 6. Downstream costing impact

Once `meal_type` is correct, these recalculate automatically from `expected_servings`:

| Field | Dependency |
|-------|------------|
| Main servings validation | `Σ main == expected_servings` |
| `other_cost` | `expected_servings × per_meal_operational_cost` |
| `profit` | `product_cost × profit_percent` (unchanged base) |
| `total_cost` / suggested price | `product_cost + other_cost + profit` |
| `per_meal_rate` | `total_cost / expected_servings` |

No separate formula patches required if duration data is fixed.

### 7. Repo split for implementation

**Decision:** Backend tasks (summary field, OpenAPI, tests, docs) ship from `befood-backend`. Frontend tasks (form default, summary hint) ship from `befood-frontend`. Tasks.md lists both with clear ownership.

## Risks / Trade-offs

- **[Risk]** Admin still selects Daily by mistake → **Mitigation:** summary shows `meal_type` + `service_days`; hint no longer implies full month for daily; docs emphasize duration vs period.
- **[Risk]** Correcting `meal_type` on a package that already has finalized history → **Mitigation:** document draft-only correction; reopen+re-finalize only when intentionally repricing; never auto-touch wallet/subscriptions.
- **[Risk]** Frontend default `monthly` surprises teams that intentionally create many daily SKUs → **Mitigation:** Daily remains selectable; documented as intentional short package.
- **[Trade-off]** Adding `service_days` slightly widens summary contract vs fixing UI only → preferred for single source of truth with backend.

## Migration Plan

1. Deploy backend: additive `service_days` on summary + OpenAPI/docs/tests (no DB migration expected).
2. Deploy frontend: create default `monthly` + summary hint uses `service_days` (fallback: derive from `meal_type` if older API).
3. Ops: for known bad draft packages (e.g. plan `12d77fc6-…`), PATCH `meal_type=monthly`, re-open summary, finalize when main sum matches new expected — **do not delete lines**.
4. Rollback: revert frontend default and optional summary field; formula unchanged so rollback is low risk.

## Open Questions

- None blocking planning. Product may later prefer empty+required `meal_type` over defaulting to `monthly`; that is a UX preference that does not change the backend formula or specs’ “no silent server default” rule.
