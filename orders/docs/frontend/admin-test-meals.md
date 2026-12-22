# Admin Test Meals — Admin Panel Integration

Backend contracts for the React Admin Panel. No Admin Panel code ships in this change.

## Auth

- Verified admin (`IsVerifiedAdmin`)
- Base: `/api/v1/web/orders/test-meals/`

## Screens

1. **Order list** — filters, search, pagination
2. **Order detail** — fulfillment + payment fields + conversion flags
3. **Record / correct payment** — audit trail
4. **Cancel order** — admin cancel before meal-off deadline
5. **Analytics** — KPIs + chart series
6. **Daily summary** — sidebar Test/Guest badge counts (shared ops endpoint)

## List

`GET /api/v1/web/orders/test-meals/orders/`

Query params:

| Param | Notes |
|-------|-------|
| `service_date` | Exact `YYYY-MM-DD` |
| `date_from` / `from`, `date_to` / `to` | Range |
| `meal_period` | `lunch` \| `dinner` |
| `order_status` | `confirmed`, `preparing`, `out_for_delivery`, `delivered`, `cancelled`, `failed` |
| `payment_status` | `unpaid`, `paid`, `refunded` |
| `package_public_id` | UUID |
| `zone_public_id` | UUID |
| `converted` | `true`/`false` → historical subscribe-after-test |
| `search` / `q` | Name, phone, email, order public id |
| `page`, `page_size` | Default 20, max 100 |

Response: paginated `results` of admin order payloads (customer name/phone, package, slot, windows, address/zone, prices, statuses, conversion flags).

Address metadata (do **not** remap `order_status` from these):

| Field | Meaning |
|-------|---------|
| `address_added` | Boolean — address present vs not |
| `address_assigned_at` | When address was assigned (null if not added) |
| `cancelled_at` / `cancellation_reason` | Customer/admin cancel metadata |

Missing address is **not** a pending fulfillment status; kitchen prep still includes confirmed Test Meals without address.

Customers calling this endpoint receive `401`/`403`.

## Detail

`GET /api/v1/web/orders/test-meals/orders/{public_id}/`

## Record payment

`POST /api/v1/web/orders/test-meals/orders/{public_id}/record-payment/`

```json
{
  "amount": "69.84",
  "collected_at": "2026-11-17T12:00:00Z",
  "notes": "Cash collected by rider"
}
```

- Omit `amount` to collect full `total_price`.
- Already-paid orders are idempotent (no second revenue count).
- Recording payment **does not** change `order_status`.
- To correct/refund, send `payment_status` (`paid` \| `unpaid` \| `refunded`) with optional amount/notes — creates an audit `TestMealPaymentEvent`.

## Cancel

`POST /api/v1/web/orders/test-meals/orders/{public_id}/cancel/`

Optional body:

```json
{
  "reason": "Customer requested cancel via support"
}
```

- Empty body is allowed; backend stores a default reason (`Cancelled by admin`) when `reason` is omitted/blank.
- Cancellable statuses: `confirmed`, `preparing` (same as customer cancel).
- Cutoff: same Test/Guest order-window rule (`now >=` meal-off deadline → closed).
- Success `200` returns the admin Test Meal detail payload (`order_status=cancelled`, `cancelled_at`, `cancellation_reason`).
- Linked scheduled deliveries are skipped with admin skip source; cancelled orders do not consume lifetime Test Meal quota.

Error codes (`422` unless auth fails):

| `error_code` | When |
|--------------|------|
| `ORDER_NOT_FOUND` | Unknown `public_id` |
| `ORDER_NOT_CANCELLABLE` | Wrong status (already cancelled / delivered / failed / …) |
| `CUTOFF_PASSED` | At or after meal-off cancel deadline |

Customers must keep using `POST /api/v1/test-meals/orders/{public_id}/cancel/` (ownership-scoped). This admin path requires `IsVerifiedAdmin`.

## Meal orders daily summary (sidebar badges)

`GET /api/v1/web/orders/meal-orders-daily-summary/`

Verified-admin only. Independent of Kitchen Today. Always returns `200` with integer counts (including `0`).

Example:

```json
{
  "date": "2026-12-17",
  "current_meal_period": "lunch",
  "test_meal_count": 0,
  "guest_meal_count": 0,
  "meal_period_ends_at": "2026-12-17T16:00:00+06:00",
  "cancelled_orders_excluded": true
}
```

| Field | Meaning |
|-------|---------|
| `date` | Server business date (meal-off timezone) used for counts |
| `current_meal_period` | `lunch` \| `dinner` — never null. Pre-lunch empty delivery window maps to upcoming **lunch** |
| `test_meal_count` | Test Meal **order** rows for date+period excluding `cancelled` and `failed` |
| `guest_meal_count` | Guest Meal **order** rows for date+period excluding `cancelled` (not box quantity) |
| `meal_period_ends_at` | ISO timestamp when the returned period selection changes (refetch hint) |
| `cancelled_orders_excluded` | Always `true` |

Unauthenticated / non-admin → `401` / `403`.

## Analytics

`GET /api/v1/web/orders/test-meals/analytics/?date_from=2026-11-01&date_to=2026-11-30`

Key fields:

| Field | Meaning |
|-------|---------|
| `confirmed_order_value` | Sum of order totals |
| `collected_revenue` | Paid `amount_collected` sum |
| `outstanding_amount` | Unpaid totals |
| `unpaid_order_count` / `paid_order_count` | Counts |
| `delivered_unpaid_order_count` | Delivered but unpaid |
| `delivered_customer_count` | Denominator for primary conversion |
| `after_delivery_converted_customer_count` | Primary numerator |
| `pre_delivery_subscribed_customer_count` | Separate split |
| `primary_conversion_rate` | Percent; `0` when no delivered customers |
| `daily_series` | Chart rows (`date`, `orders`, `confirmed_value`, `deliveries`, …) |
| `package_popularity` | Package breakdown |
| `period_distribution` | Lunch/dinner counts |
| `revenue_notes` | Human definitions for UI footnotes |

## Display rules

- Keep payment badge independent of delivery badge (delivered + unpaid is valid).
- Distinguish `has_subscribed_after_test` (historical) vs `is_currently_active_subscriber`.
- Settings for box price / lifetime quota live on order-wallet-settings (`test_meal_box_price`, `test_meal_lifetime_quota`), not on this resource.
