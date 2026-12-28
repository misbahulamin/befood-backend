# Frontend: package meal period

## Summary

Meal packages include **`meal_type`** (duration) and **`meal_period`**: `lunch` | `dinner` | `both`. This changes create/update forms, list/detail display, plan-editor expected servings, and order delivery counts.

**Breaking:** create meal must send both `meal_type` and `meal_period`. Omitting either returns 400. The server does **not** default `meal_type` to `daily`.

For normal **subscription** packages, create UI and OpenAPI examples should use `meal_type=monthly`. Intentional `daily` packages remain valid and yield expected servings of **1** or **2** only.

> **Also breaking (identifiers):** public meal APIs use UUID `public_id` instead of integer `id`. Detail URL is `/meals/<uuid>/`. See [`meal-public-uuid.md`](meal-public-uuid.md).

## Integration steps

1. **Create / edit meal form** — require `meal_type` (default **Monthly** for subscription creates; keep Daily selectable) and `meal_period` (Lunch / Dinner / Both).
2. **Meal list & detail** — show `meal_type` / `meal_period` (and display labels) together.
3. **Plan editor** — use summary `expected_servings` / `main_servings_expected` and **`service_days`** as the main-servings target (do **not** treat `cycle.cycle_days` / `cycle.total_meals` as the package target).
4. **Orders / ops boards** — expect fewer slots when period is lunch-only or dinner-only; daily + both yields **2** slots on one day.

## Headers / auth

- Create/update: authenticated manager (`ADMIN` / `OUTLET_MANAGER`), typically `multipart/form-data`
- Public list/detail: no auth required

## Request / response examples

### Create

```http
POST /api/v1/meals/
Content-Type: multipart/form-data
Authorization: Token <token>
```

| Field | Required | Notes |
|-------|----------|--------|
| meal_name | yes | |
| meal_thumbnail | yes (create) | image |
| meal_type | yes | Prefer `monthly` for subscriptions; `daily` is intentional short duration |
| meal_period | yes | lunch, dinner, both |
| description | no | |
| is_active | no | default true |

Success `201` includes:

```json
{
  "public_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "meal_name": "Student Dinner",
  "meal_type": "monthly",
  "meal_type_display": "Monthly",
  "meal_period": "dinner",
  "meal_period_display": "Dinner",
  "total_price": null,
  "pricing_status": "unpriced",
  "per_meal_price": null
}
```

### Validation error

```json
{
  "meal_type": ["This field is required."]
}
```

or

```json
{
  "meal_period": ["This field is required."]
}
```

or

```json
{
  "meal_period": ["Invalid meal period. Allowed values: both, dinner, lunch."]
}
```

### Plan summary (admin)

After attaching a package to a cycle, read:

- `service_days` — package duration basis used for `expected_servings` (e.g. monthly January → 31, daily → 1)
- `expected_servings` — finalize target for main ingredients (`service_days × periods_per_day`)
- `main_servings_expected` — same value
- `meal_category.meal_type` / `meal_period` — show near expected servings so operators spot mis-typed duration
- `cycle.cycle_days` / `cycle.total_meals` — kitchen calendar capacity only (`days × 2`), may differ from package target

UI tip: show “Expected main servings: 30 (dinner × 30 service days)” using `service_days`, not always `cycle_days`.

### Draft correction (wrong `meal_type=daily` on a subscription package)

If a draft plan shows `expected_servings` of 1 or 2 but the serving matrix already sums to a full month (e.g. 62):

1. Confirm the linked package `meal_type` (often accidentally `daily`).
2. `PATCH /api/v1/meals/<public_id>/` with `meal_type=monthly` (keep `meal_period`).
3. Re-fetch plan summary — `service_days` / `expected_servings` update live; **do not delete** plan lines.
4. Finalize when main servings match the new expected target.

Do **not** rewrite published/finalized plans, subscriptions, or wallet history as part of this correction. Prefer packages whose linked plans are still draft (or reopen draft first).

## Edge cases / UI states

| Package | Expected servings (example) |
|---------|-----------------------------|
| Daily lunch | 1 |
| Daily both | 2 |
| Monthly dinner (30-day month) | 30 |
| Monthly both (31-day month) | 62 |

- Changing `meal_type` or `meal_period` on a package updates draft plan targets immediately without deleting lines; reopen finalized plans before re-finalizing.
- Order APIs expose `meal_period_snapshot` (purchase-time copy).

## Target clients

- **Web (admin):** meal CRUD + plan editor (required)
- **Mobile / public:** display period label; no create
