# Package meal period (lunch / dinner / both)

## Quick summary

Admins choose whether a meal package covers **lunch**, **dinner**, or **both**. Expected serving counts for plan finalize, per-meal pricing, and order delivery slots use:

```text
expected_servings = service_days(meal_type, year, month) × periods_per_day(meal_period)
```

| meal_period | periods_per_day |
|-------------|-----------------|
| `lunch` | 1 |
| `dinner` | 1 |
| `both` | 2 |

| meal_type | service_days |
|-----------|--------------|
| `daily` | 1 |
| `weekly` | 7 |
| `half_monthly` | 15 |
| `monthly` | calendar days in month (28–31) |
| `six_months` / `yearly` | inclusive day count from month start (same rules as order duration) |

Examples:

- daily + lunch → **1**
- daily + both → **2**
- monthly + dinner in April → **30**
- monthly + both in January → **62**

## Permissions

| Action | Who |
|--------|-----|
| Create/update meal with `meal_period` | ADMIN / OUTLET_MANAGER |
| Public list/detail (includes `meal_period`) | AllowAny |
| Cycle plan summary / finalize | Verified admin (existing cycle permissions) |

## Key models / fields

- `MealCategory.meal_period` — required; choices `lunch` \| `dinner` \| `both`; DB default `both`
- `Order.meal_period_snapshot` — copied at purchase; drives delivery slot generation
- `MealCycle.total_meals` — remains **calendar capacity** `cycle_days × 2` (not the finalize target for every package)

## Business rules

1. Create meal APIs **require** explicit `meal_type` and `meal_period`. There is **no** silent server default of `daily` for `meal_type`.
2. Subscription create guidance / OpenAPI examples use `meal_type=monthly`. Intentional `daily` packages keep `service_days=1` and expected servings of 1 or 2.
3. Plan summary exposes `service_days`, `expected_servings`, and `main_servings_expected` from the linked package + cycle year/month. `service_days` is distinct from `cycle.cycle_days`.
4. Finalize requires sum of main-role `servings_count` == package `expected_servings`.
5. `per_meal_rate` = `total_cost / expected_servings`.
6. Public fallback `per_meal_price` = `total_price / expected_servings` for present month (when no finalized plan snapshot rate).
7. Delivery slots: one period per service day for lunch/dinner; both periods when `both`.
8. Correcting draft package `meal_type` (e.g. `daily` → `monthly`) recalculates live expected servings without deleting plan lines. Do not bulk-rewrite published plans, subscriptions, or wallet rows.
9. Existing packages migrated to `both`. Existing orders: backfill from package when possible, else daily → `lunch`, multi-day → `both`.

## API examples

### Create meal (multipart)

`POST /api/v1/meals/`

Fields: `meal_name`, `meal_thumbnail`, `meal_type`, **`meal_period`**, `description`, `is_active`

```json
{
  "meal_name": "Student Dinner",
  "meal_type": "monthly",
  "meal_period": "dinner",
  "is_active": true
}
```

### Plan summary (excerpt)

```json
{
  "service_days": 30,
  "expected_servings": 30,
  "main_servings_expected": 30,
  "main_servings_total": 30,
  "meal_category": {
    "meal_type": "monthly",
    "meal_period": "dinner"
  },
  "cycle": {
    "year": 2026,
    "month": 4,
    "cycle_days": 30,
    "total_meals": 60
  }
}
```

Note: cycle `total_meals` is still 60 (calendar); package `service_days` / `expected_servings` come from package duration × period.

### Draft correction (ops)

1. Identify package `meal_type` on the draft-linked plan.
2. If subscription intent was monthly but stored as `daily`, `PATCH` meal `meal_type=monthly`.
3. Re-check summary (`service_days`, `expected_servings`); keep existing plan lines.
4. Finalize when main sum matches. Do not touch published plans / subscriptions / wallet.

## Errors

| Case | Status |
|------|--------|
| Missing / invalid `meal_type` on create | 400 |
| Missing / invalid `meal_period` on create | 400 |
| Finalize main servings ≠ expected | 400 / validation |

## How to verify

```bash
python manage.py migrate
python manage.py test meals.tests.test_serving_counts meals.tests.test_cycle_calculations meals.tests.test_meals orders.tests.test_full_order_process
```

OpenSpec: `openspec/changes/package-meal-period/`
