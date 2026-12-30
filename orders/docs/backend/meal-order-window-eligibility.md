# Meal Order Window Eligibility (Test Meal + Guest Meal)

Shared backend contract for **when** Lunch/Dinner can be ordered (and cancelled) for Test Meal and Guest Meal. Driven by Admin Meal ON/OFF settings (`MealOffSettings`) in business timezone (production default `Asia/Dhaka`). Clients must not hardcode OFF clock times.

Subscription meal-off still uses `is_past_meal_cutoff` (`now > deadline`). Test/Guest order + cancel use `is_order_window_closed` (`now >= deadline`).

## Quick summary

| Concern | Behavior |
|---------|----------|
| Service | `orders.services.meal_order_window` |
| Closed rule | Period closed when business `now >= meal_off_deadline(service_date, period)` |
| Defaults | Prefer business-today while any published period is still open; else next future orderable date |
| Empty | `is_empty=true` when no orderable window in look-ahead |
| Exposed on | Test Meal `GET /eligibility/`, Guest Meal `GET /usage/` as nested `order_window` |

## Endpoints that return `order_window`

| Product | Method | Path | Notes |
|---------|--------|------|-------|
| Test Meal | `GET` | `/api/v1/test-meals/eligibility/` | Optional `package_public_id`, `service_date` query params |
| Guest Meal | `GET` | `/api/v1/guest-meals/usage/` | Optional `service_date` query param. Uses active subscription package + allowed periods |

## `order_window` shape

```json
{
  "timezone": "Asia/Dhaka",
  "business_date": "2026-12-17",
  "default_service_date": "2026-12-17",
  "default_meal_period": "dinner",
  "service_date": "2026-12-17",
  "periods": [
    {
      "period": "lunch",
      "is_open": false,
      "deadline_at": "2026-12-17T02:00:00+06:00",
      "reason_code": "DEADLINE_PASSED",
      "message_en": "Ordering deadline for this meal period has passed.",
      "message_bn": "এই মিল পিরিয়ডের অর্ডার ডেডলাইন শেষ হয়ে গেছে।"
    },
    {
      "period": "dinner",
      "is_open": true,
      "deadline_at": "2026-12-17T15:00:00+06:00",
      "reason_code": "OPEN",
      "message_en": "This meal period is open for ordering.",
      "message_bn": "এই মিল পিরিয়ডে অর্ডার করা যায়।"
    }
  ],
  "is_empty": false,
  "empty_reason_code": null,
  "empty_message_en": null,
  "empty_message_bn": null
}
```

`service_date` is the date that `periods` describe: the requested date, or the default date when none was requested. Never apply `periods` to another date.

### Period `reason_code` values

| Code | Meaning |
|------|---------|
| `OPEN` | Orderable |
| `DEADLINE_PASSED` | At or after Meal OFF deadline |
| `UNPUBLISHED` | No published priced menu slot for package |
| `PAST_DATE` | Service date before business today |
| `PERIOD_NOT_ALLOWED` | Outside subscription preference (Guest Meal) |

### Empty state

When both periods for today are closed and no future published orderable date exists:

- `is_empty`: `true`
- `default_service_date` / `default_meal_period`: `null`
- `empty_reason_code`: `NO_ORDERABLE_WINDOW`

## Client usage

1. Call eligibility/usage on screen open.
2. Preselect `default_service_date` + `default_meal_period` (do not hardcode “tomorrow”).
3. Disable Lunch/Dinner from `periods[].is_open` and show `message_bn` / `message_en`.
4. When the customer picks another date, re-fetch with `service_date=<picked date>`. Until it arrives, treat the periods as unknown (open); quote/create still validates.
5. Live-refresh or local-timer disable when `deadline_at` elapses; then re-fetch eligibility.
6. Create/confirm always re-validates on the server (`CUTOFF_PASSED` if closed).

## Related

- [test-meal-order.md](./test-meal-order.md) — confirm-without-address, assign, cancel
- [guest-meal-order.md](./guest-meal-order.md) — guest create + cancel
- [customer-meal-off.md](./customer-meal-off.md) — subscription meal-off (different inequality)
